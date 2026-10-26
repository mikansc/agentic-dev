# Research: Endpoint MCP remoto do Agentic Dev

**Feature**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md) | **Date**: 2026-10-25

A spec não tem NEEDS CLARIFICATION. Partimos de [notes-for-plan.md](notes-for-plan.md) e validamos os três
pontos em aberto com spikes descartáveis (fora do repositório) no SDK `mcp` 2.3.0 já travado no
`mcp-server/uv.lock`:

| Spike | Resultado |
|---|---|
| contextvar por requisição no modo stateless, montado num FastAPI | 60 chamadas simultâneas alternando dois tokens: **0 trocas de identidade** |
| `/mcp` e `/mcp/` como duas `Route` apontando para o mesmo app ASGI | ambos **200**, sem 307 |
| `streamable_http_app()` sem `transport_security` explícito, `Host: example.onrender.com` | **`Invalid Host header`** em todas as chamadas |
| backend dependendo de `agentic-mcp` (path, editable) com o ciclo de dev-dependency | `uv lock` dos dois projetos ok; `uv sync --no-dev` no backend importa `agentic_mcp` e `app.main` |

---

## R1. Onde o endpoint roda

- **Decision**: no próprio backend FastAPI, como rota `/mcp` do app criado em `create_app()`, no mesmo
  container e processo (deploy de serviço único da Render).
- **Rationale**: FR-015 (nenhum serviço novo). O endpoint ganha o mesmo domínio, HTTPS e `AuthMiddleware` da
  API sem infraestrutura nova.
- **Alternatives considered**: serviço separado rodando `agentic-mcp` em HTTP (rejeitado: um segundo serviço
  para hospedar, e chamadas de rede de volta à API); proxy no frontend (rejeitado: o frontend é estático).

## R2. Transporte e estado

- **Decision**: `MCPServer.streamable_http_app(streamable_http_path="/", stateless_http=True,
  json_response=True, …)`. Cada POST cria um transporte efêmero, e a resposta é um JSON único, sem stream SSE.
  `GET /mcp` (stream de notificações do servidor) não é oferecido.
- **Rationale**: FR-014 (sem estado de conexão; reinícios e hibernação não quebram clientes) e premissa da
  spec (operações de pergunta e resposta, sem progresso via SSE). O `session_manager` exige
  `async with server.session_manager.run()` no `lifespan` do app.
- **Alternatives considered**: modo com sessão (`Mcp-Session-Id`) (rejeitado: as sessões ficam em memória e
  morrem a cada reinício; o cliente teria que reinicializar); respostas SSE (rejeitado: nenhuma operação
  emite progresso e um proxy pode bufferizar SSE).

## R3. Como as operações chamam a API

- **Decision**: as 36 tools continuam idênticas e usam o mesmo `ApiClient`, agora com
  `transport=httpx.ASGITransport(app)` e `base_url` interna. Cada chamada vai **em processo** para
  `/api/v1/*` e passa de novo por toda a pilha de middlewares.
- **Rationale**: FR-002/FR-003 (paridade total: mesmo código de tool, mesma tradução de erros, mesmo
  `sanitize`). FR-009/FR-011: o `AuthMiddleware` aplica escopo e `last_used_at` na chamada interna, como hoje.
  É o mesmo mecanismo dos testes de integração do `mcp-server` (R11 da 010).
- **Alternatives considered**: chamar os services do backend direto, sem HTTP (rejeitado: duplicaria a
  camada de rotas e a tradução de erros, e quebraria a paridade); `httpx` pela rede para a URL pública
  (rejeitado: depende de saber a própria URL, adiciona latência e passa pelo proxy da Render).
- **Custo aceito**: o PAT é validado duas vezes por chamada (em `/mcp` e na chamada interna), ou seja, duas
  consultas por índice único. `last_used_at` já é gravado no máximo uma vez por minuto
  (`test_last_used_at_is_recorded_at_most_once_a_minute`), então não dobra escritas.

## R4. Token por requisição

- **Decision**: `ApiClient` recebe um `token_provider: Callable[[], str | None]` e monta o cabeçalho
  `Authorization` em cada `request()`, em vez de fixá-lo no construtor. `Settings.missing` passa a olhar o
  token resolvido. Há dois providers:
  - **stdio**: `lambda: settings.token` (comportamento atual; FR-004).
  - **HTTP**: `current_token.get`, um `ContextVar[str | None]` preenchido por um wrapper ASGI em volta do app
    MCP, a partir do Bearer já validado pelo `AuthMiddleware`, e restaurado com `reset()` no `finally`.
- **Rationale**: FR-008/FR-013. O spike provou que o contexto da requisição chega à tool: o
  `StreamableHTTPSessionManager` inicia o servidor stateless com `task_group.start()` a partir da task da
  requisição, e asyncio copia o contexto do chamador. Um teste de concorrência (≥ 50 chamadas, dois
  usuários) fica na suíte para pegar regressões do SDK (SC-004).
- **Alternatives considered** (plano B, se um upgrade do SDK quebrar a propagação): ler o cabeçalho em
  `ctx.request_context.request` dentro do decorator `tool` de `tools/_common.py`. Isso exige injetar
  `Context` na assinatura das 36 tools; foi rejeitado por ora pelo acoplamento. Um `MCPServer`/`ApiClient`
  por requisição foi rejeitado porque registrar 36 tools a cada chamada é desperdício.

## R5. Autenticação em `/mcp`

- **Decision**: `AuthMiddleware` ganha um ramo para `/mcp` e `/mcp/`:
  1. sem cabeçalho `Bearer` (inclusive com Basic ou no modo local sem login) → **401**
     `{"detail": "Invalid or expired access token", "code": "unauthenticated"}` com
     `WWW-Authenticate: Bearer realm="Agentic Dev MCP"`;
  2. Bearer desconhecido, expirado ou revogado → o mesmo 401;
  3. Bearer válido → marca `scope["state"]` (dono, `auth_method="token"`, escopo) e segue **sem** a regra
     `READ_METHODS`, porque todo JSON-RPC é POST. O escopo é aplicado na chamada interna (R3).
- **Rationale**: FR-005/006/007/009/010. O `realm` próprio e a ausência de `Basic` impedem a janela de login
  do navegador. É o ponto em que um futuro OAuth acrescenta `resource_metadata=` (RFC 9728).
- **Alternatives considered**: aplicar o escopo no `/mcp` pelas `ToolAnnotations` (rejeitado: duplicaria a
  regra e poderia divergir da API); aceitar Basic em `/mcp` (rejeitado pela spec, FR-007).

## R6. Proteção de Host/Origin do SDK

- **Decision**: passar `TransportSecuritySettings` explícito, construído a partir de uma nova setting
  `AGENTIC_MCP_ALLOWED_HOSTS` (lista; padrão vazio). Lista vazia significa
  `enable_dns_rebinding_protection=False`; preenchida, liga a proteção só com esses hosts (ex.:
  `["sua-instancia.onrender.com"]`).
- **Rationale**: FR-018. Sem configuração explícita, o SDK assume `host="127.0.0.1"` e só aceita localhost
  (spike: `Invalid Host header`). DNS rebinding ataca servidores **sem** autenticação em localhost; aqui todo
  acesso exige Bearer, que o navegador não envia sozinho. Por isso desligar por padrão não abre brecha, e o
  operador pode endurecer.
- **Alternatives considered**: derivar o host de `cors_origins` (rejeitado: semânticas diferentes, e
  `cors_origins` aponta para o dev server do Vite); manter o padrão (inviável).

## R7. Roteamento, flag e SPA

- **Decision**:
  - Duas `starlette.routing.Route` (`/mcp` e `/mcp/`, **só `POST`**) apontando para o mesmo app ASGI (uma
    instância de classe, para o Starlette não tratá-lo como endpoint request/response). O wrapper reescreve
    `path` para `/` antes do app MCP. As rotas entram **antes** do `mount("/")` do SPA. `GET` e `DELETE`
    recebem 405 do próprio Starlette: no spike, um `GET` repassado ao SDK em modo stateless **abre um stream
    SSE que nunca termina**, o que prenderia conexões no proxy da Render. Os outros status do contrato foram
    confirmados no spike: `DELETE` 405, corpo inválido 400 (`-32700`), notificação 202, Host fora da lista
    421, `ping` 200 sem `Mcp-Session-Id`.
  - `"mcp"` entra em `RESERVED_PREFIXES` de `app/core/spa.py`, para um GET em `/mcp/...` nunca virar
    `index.html`.
  - Setting `AGENTIC_MCP_HTTP_ENABLED` (`mcp_http_enabled: bool = True`). Desligada, as rotas não são
    registradas, o `lifespan` não inicia o session manager e o `AuthMiddleware` responde **404**
    `{"detail": "Not Found"}` em `/mcp*` antes de pedir credencial (FR-016).
- **Rationale**: FR-016/FR-017. O spike confirmou 200 nos dois caminhos sem redirect; `app.mount("/mcp", …)`
  geraria 307 de `/mcp` para `/mcp/`, que alguns clientes não seguem. Responder 404 antes da autenticação
  não vaza nada: só diz que o recurso não existe.
- **Alternatives considered**: `app.mount("/mcp", …)` (rejeitado: 307); `redirect_slashes=False` global
  (rejeitado: mudaria o comportamento de todas as rotas).

## R8. Empacotamento e deploy

- **Decision**: o backend passa a depender de `agentic-mcp` com
  `[tool.uv.sources] agentic-mcp = { path = "../mcp-server", editable = true }`. O ciclo com a
  dev-dependency `agentic-backend` do `mcp-server` é aceito pelo uv (spike). `deploy/Dockerfile` copia
  `mcp-server/` para `/mcp-server` (o `../mcp-server` relativo a `WORKDIR /app`) **antes** do primeiro
  `uv sync --frozen`. O README do backend e o `.env.example` documentam as settings novas.
- **Rationale**: FR-015. Reaproveita o código das tools sem copiar nem publicar pacote.
- **Alternatives considered**: uv workspace na raiz (plano B se o ciclo der problema numa versão futura do
  uv; hoje mudaria lockfiles e comandos de todo o repositório sem necessidade); publicar `agentic-mcp` no
  PyPI (rejeitado: processo de release só para uso interno).

## R9. Observabilidade e segredos

- **Decision**: os logs do `mcp-server` continuam no logger `agentic_mcp.*` (no backend, nível do uvicorn).
  O wrapper ASGI e o middleware nunca logam o cabeçalho `Authorization`. Erros de protocolo (corpo inválido)
  são respondidos pelo SDK como JSON-RPC error, sem stack trace.
- **Rationale**: FR-012 e edge case "requisição malformada".

## R10. Testes

- **Decision**:
  - `backend/tests/test_mcp_http.py`, com JSON-RPC direto via `httpx.ASGITransport` e o `lifespan` do app:
    initialize, `tools/list` = 36 com os mesmos nomes do stdio, `get_current_user` = dono, escrita com token
    `write`, `token_read_only` com token `read`, revogado/expirado/ausente/Basic → 401 com
    `WWW-Authenticate: Bearer`, `/mcp/` sem redirect, `GET`/`DELETE` → 405 sem travar, Host público aceito, flag desligada → 404,
    concorrência com 50 chamadas e dois usuários, paridade (mesma recusa de regra de negócio que o stdio).
  - `test_token_auth.py`: o caso parametrizado "bearer refused outside the api" deixa de incluir `/mcp`, se
    incluir.
  - `test_hosting.py`: GET `/mcp/x` com SPA montado não devolve `index.html`.
  - `mcp-server/tests/unit/test_client.py`: `token_provider` resolvido por chamada; stdio inalterado
    (SC-007).
- **Rationale**: Princípio V (todo endpoint REST novo tem suíte pytest) e SC-002/003/004/007.
