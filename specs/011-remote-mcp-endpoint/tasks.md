---

description: "Lista de tarefas da feature 011 — Endpoint MCP remoto do Agentic Dev"
---

# Tasks: Endpoint MCP remoto do Agentic Dev

**Input**: Documentos de design em `/specs/011-remote-mcp-endpoint/`

**Prerequisites**: plan.md, spec.md, research.md (R1–R10), data-model.md, contracts/mcp-http.md, quickstart.md,
adr-0008-remote-mcp-endpoint.md

**Tests**: INCLUÍDOS. O Princípio V da constituição exige uma suíte pytest para todo endpoint novo, e o plano
(R10) lista os casos. Escreva cada teste antes da implementação e confirme que ele falha.

**Organization**: tarefas agrupadas por história de usuário (US1–US4 da spec), para que cada uma seja
implementada e testada de forma independente.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: pode rodar em paralelo (arquivos diferentes, sem dependência de tarefa incompleta)
- **[Story]**: história à qual a tarefa pertence (US1, US2, US3, US4)
- Caminhos relativos à raiz do repositório: `backend/`, `mcp-server/`, `deploy/`

### Convenções para os testes do endpoint

- Cabeçalhos de toda chamada JSON-RPC: `Content-Type: application/json`,
  `Accept: application/json, text/event-stream` e `Authorization: Bearer <token>`.
- Os tokens são emitidos com o helper `issue(owner=…, scope=…)` e montados com `bearer(token)`, já usados em
  `backend/tests/test_token_auth.py`. Mova esses helpers para `backend/tests/conftest.py` se precisar
  compartilhá-los.
- Use o fixture `client` de `backend/tests/conftest.py`: o `TestClient` usado como context manager roda o
  `lifespan` e, com ele, o session manager do MCP.
- Para trocar settings, siga o padrão do fixture `secured` de `backend/tests/test_hosting.py`
  (`monkeypatch.setenv` + `get_settings.cache_clear()` + `create_app()`).

---

## Phase 1: Setup (infraestrutura compartilhada)

**Purpose**: o backend passa a importar `agentic_mcp` (local e no container) e ganha as settings novas.

- [X] T001 Adicionar `"agentic-mcp"` às `dependencies` de `backend/pyproject.toml` e a seção `[tool.uv.sources]` com `agentic-mcp = { path = "../mcp-server", editable = true }`; rodar `uv lock` em `backend/` e conferir com `uv sync` e `uv run python -c "import agentic_mcp.server"` (research R8; o ciclo com a dev-dependency `agentic-backend` do `mcp-server` é aceito pelo uv). Atualiza `backend/uv.lock`
- [X] T002 [P] Em `deploy/Dockerfile`, no estágio Python, copiar o pacote antes do primeiro `uv sync`: `COPY mcp-server/pyproject.toml mcp-server/README.md /mcp-server/` e `COPY mcp-server/agentic_mcp /mcp-server/agentic_mcp` (o `../mcp-server` relativo a `WORKDIR /app` resolve para `/mcp-server`); conferir com `docker build -f deploy/Dockerfile .` que o `uv sync --frozen --no-dev` passa (depende de T001)
- [X] T003 [P] Adicionar a `Settings` em `backend/app/core/config.py`: `mcp_http_enabled: bool = True` (comentário: serve o MCP remoto em /mcp, FR-016) e `mcp_allowed_hosts: list[str] = []` (comentário: valores aceitos no Host de /mcp; vazio desliga a proteção de DNS rebinding do SDK, R6); documentar `AGENTIC_MCP_HTTP_ENABLED` e `AGENTIC_MCP_ALLOWED_HOSTS` como opcionais, comentados, em `backend/.env.example`

---

## Phase 2: Foundational (pré-requisitos bloqueantes)

**Purpose**: token resolvido por requisição no `ApiClient`, app HTTP do MCP, montagem no FastAPI e
`AuthMiddleware` deixando um Bearer válido passar em `/mcp`. Sem isso nenhuma história funciona.

**⚠️ CRITICAL**: nenhuma história começa antes do fim desta fase.

### Testes (escrever primeiro e confirmar que falham)

- [X] T004 [P] Em `mcp-server/tests/unit/test_client.py`, acrescentar: (a) um `ApiClient(settings, token_provider=…)` cujo provider muda de valor entre duas chamadas envia, em cada requisição, o `Authorization: Bearer` do valor daquele momento; (b) provider que devolve `None` → `ToolError` `nao_autenticado` sem fazer requisição; (c) sem `token_provider`, o comportamento atual não muda (os testes existentes continuam passando sem edição, SC-007)
- [X] T005 [P] Criar `mcp-server/tests/unit/test_http.py` com um app ASGI falso no lugar da API (registra o `Authorization` recebido e devolve `{"username": …}`): `build_http_app(api_app, allowed_hosts=[])` atende `initialize` e `tools/list` por POST; um `tools/call get_current_user` com `Bearer tok-a` faz a chamada interna com `Bearer tok-a`; depois da requisição, `current_token.get()` volta a `None`; com `allowed_hosts=["example.onrender.com"]`, `Host: evil.com` → 421 e `Host: example.onrender.com` → 200. Rodar o app MCP com `async with app.session_manager.run()` (ou o lifespan exposto pela fábrica) e `httpx.ASGITransport`
- [X] T006 [P] Criar `backend/tests/test_mcp_http.py` com o helper `rpc(client, method, params=None, *, token, path="/mcp")` e o caso fundacional: com um token `write`, `POST /mcp` `initialize` → 200 com `result.serverInfo.name == "agentic-dev"`, e `tools/call get_current_user` → `result.isError` falso e o texto contém o `owner` do token

### Implementação

- [X] T007 Em `mcp-server/agentic_mcp/client.py`, `ApiClient.__init__` aceita `token_provider: Callable[[], str | None] | None = None` (padrão: `lambda: settings.token`) e deixa de fixar `Authorization` nos `headers` do `httpx.AsyncClient`; `request()` resolve o token a cada chamada, devolve `nao_autenticado` quando faltar (mensagem atual, que cita as variáveis de ambiente, só no caso stdio; no HTTP use `"token de acesso ausente"`) e envia `headers={"Authorization": f"Bearer {token}"}`. Ajustar `Settings.missing` em `mcp-server/agentic_mcp/config.py` ou a checagem em `request()` para considerar o token resolvido, sem mudar o que `test_missing_configuration_is_unauthenticated` espera (depende de T004)
- [X] T008 Criar `mcp-server/agentic_mcp/http.py` (docstring citando a feature 011 e research R2/R4/R6): `current_token: ContextVar[str | None]`; `INTERNAL_URL = "http://agentic.internal"`; `build_http_app(api_app: ASGIApp, *, allowed_hosts: list[str]) -> McpHttpApp`, que cria `ApiClient(Settings(url=INTERNAL_URL, token=None), transport=httpx.ASGITransport(app=api_app), token_provider=current_token.get)`, chama `build_server(client)` e `server.streamable_http_app(streamable_http_path="/", stateless_http=True, json_response=True, transport_security=…)` (`TransportSecuritySettings(enable_dns_rebinding_protection=False)` com lista vazia; senão `enable_dns_rebinding_protection=True`, `allowed_hosts` igual à lista e `allowed_origins` igual a `https://<host>` de cada item); `McpHttpApp` é uma classe ASGI com `__call__(scope, receive, send)` que lê o Bearer de `scope["headers"]`, faz `current_token.set(...)`, reescreve `path`/`raw_path` para `/`, chama o app do SDK e faz `current_token.reset(...)` no `finally`; expõe `lifespan()` como `server.session_manager.run()`. Nunca logar o token (depende de T005, T007)
- [X] T009 Em `backend/app/core/auth.py`, adicionar `MCP_PATHS = frozenset({"/mcp", "/mcp/"})` e, no `_bearer`, aceitar esses caminhos: token válido grava o `state` como hoje e segue **sem** a regra `READ_METHODS` (todo JSON-RPC é POST; o escopo é aplicado na chamada interna, R5); token inválido continua 401. Atualizar a docstring do módulo (depende de T006)
- [X] T010 Em `backend/app/main.py`, quando `settings.mcp_http_enabled`: criar `mcp_app = build_http_app(app, allowed_hosts=settings.mcp_allowed_hosts)` depois de `app = FastAPI(...)`; registrar `starlette.routing.Route("/mcp", endpoint=mcp_app, methods=["POST"])` e o mesmo para `"/mcp/"`, **antes** do `app.mount("/", SpaStaticFiles…)` (só POST: um GET repassado ao SDK abre um SSE que nunca termina, R7); no `lifespan`, entrar em `mcp_app.lifespan()` com `contextlib.AsyncExitStack` só quando habilitado (o `lifespan` precisa acessar o `mcp_app`, por exemplo via `app.state`) (depende de T003, T008, T009)
- [X] T011 [P] Em `backend/app/core/spa.py`, incluir `"mcp"` em `RESERVED_PREFIXES` (um GET em `/mcp…` nunca vira `index.html`)

**Checkpoint**: T004–T006 passam; `uv run pytest` no backend e no `mcp-server` continua verde.

---

## Phase 3: User Story 1 - Conectar um assistente ao Agentic Dev só com URL e token (Priority: P1) 🎯 MVP

**Goal**: um cliente MCP aponta para `/mcp` com um token e usa as mesmas 36 operações do stdio, com o mesmo
resultado.

**Independent Test**: [quickstart.md](quickstart.md) §2 e §3: `tools/list` devolve 36 e um card criado pelo
assistente aparece na interface como feito pelo dono do token.

### Testes da User Story 1 (escrever primeiro e confirmar que falham)

- [X] T012 [P] [US1] Em `backend/tests/test_mcp_http.py`, testar a paridade: `tools/list` devolve 36 tools e o conjunto de nomes, as descrições e as `annotations` são iguais aos de `build_server(ApiClient(Settings(url="http://x", token="t")))` listados em memória; `initialize` traz as mesmas `instructions` (`agentic_mcp.server.INSTRUCTIONS`) (FR-002, SC-002)
- [X] T013 [P] [US1] Em `backend/tests/test_mcp_http.py`, testar escrita e recusa de regra com token `write`: `create_project` (ou o fluxo mínimo usado em `mcp-server/tests/integration/test_flows.py`) cria o recurso e `GET /api/v1/projects` o mostra; `advance_delivery` numa entrega com fase não aprovada devolve `isError: true` com o mesmo texto `conflito: …` que o servidor stdio devolve (comparar com a chamada direta à tool via `build_server` + `ApiClient(transport=ASGITransport(app))`) (FR-003)
- [X] T014 [P] [US1] Em `backend/tests/test_mcp_http.py`, testar o transporte (contracts/mcp-http.md): `POST /mcp/` → 200 igual a `/mcp`, sem 307; `GET /mcp` e `DELETE /mcp` com token válido → 405, sem travar (use um timeout curto no cliente); corpo `"not json"` → 400 com `error.code == -32700`; notificação sem `id` → 202; nenhuma resposta traz `Mcp-Session-Id` (FR-017, edge case "requisição malformada")
- [X] T015 [P] [US1] Em `backend/tests/test_mcp_http.py`, testar o Host: por padrão (`mcp_allowed_hosts=[]`), `Host: sua-instancia.onrender.com` → 200; com `AGENTIC_MCP_ALLOWED_HOSTS='["sua-instancia.onrender.com"]'`, esse Host → 200 e `Host: evil.com` → 421 (FR-018)
- [X] T016 [P] [US1] Em `backend/tests/test_hosting.py`, com o SPA montado (fixture `secured`), `GET /mcp/x` não devolve `index.html` (404 ou 401), e `POST /mcp` com token válido chega ao MCP e não ao SPA (FR-017)

### Implementação da User Story 1

- [X] T017 [US1] Corrigir o que T012–T016 apontarem em `mcp-server/agentic_mcp/http.py`, `backend/app/main.py` ou `backend/app/core/spa.py` (por exemplo, a ordem das rotas em relação ao mount do SPA ou a montagem do `TransportSecuritySettings`), sem alterar `mcp-server/agentic_mcp/tools/*` nem `server.py`: a paridade vem de reaproveitá-los sem mudança (depende de T012–T016)

**Checkpoint**: US1 pronta. Um cliente com token `write` usa todas as operações por `/mcp`.

---

## Phase 4: User Story 2 - Acesso protegido pelo token e pelo seu escopo (Priority: P1)

**Goal**: só um PAT válido abre `/mcp`; o escopo e as permissões do dono valem; revogar corta o acesso na
chamada seguinte.

**Independent Test**: [quickstart.md](quickstart.md) §4.

### Testes da User Story 2 (escrever primeiro e confirmar que falham)

- [X] T018 [P] [US2] Em `backend/tests/test_mcp_http.py`, testar as recusas de autenticação (FR-005/006/007/010): sem `Authorization`; `Bearer` vazio; token desconhecido; token expirado (mesma técnica de `test_expired_bearer_is_401`); token revogado com `DELETE /api/v1/tokens/{id}` entre duas chamadas (a primeira 200, a segunda 401); `Authorization: Basic …` com basic auth ligado (fixture `secured`); modo local sem basic auth e sem cabeçalho. Todos → 401 com corpo `{"detail": "Invalid or expired access token", "code": "unauthenticated"}`, `WWW-Authenticate` igual a `Bearer realm="Agentic Dev MCP"` e **sem** `Basic`
- [X] T019 [P] [US2] Em `backend/tests/test_mcp_http.py`, testar o escopo e as permissões (FR-008/009): token `read` → `list_projects` ok; `create_project` → `isError: true`, texto começando com `sem_permissao:` e JSON com `"code": "token_read_only"` e `"status": 403`, e nenhum projeto criado; token `write` de não-admin em `update_phases` ou outra tool restrita a admin → `sem_permissao` com o código da API; o mesmo com token de admin (listado em `AGENTIC_ADMIN_USERS`) → ok. *Implementado como: `get_current_user` mostra `is_admin`/`permissions` do dono, porque nenhuma das 36 tools chama rota exclusiva de admin (excluir entrega e editar configurações ficaram fora da v1).*
- [X] T020 [P] [US2] Em `backend/tests/test_mcp_http.py`, testar que uma chamada por `/mcp` preenche `last_used_at` do token (`GET /api/v1/tokens` com o login da interface) (FR-011), e, com `caplog` em nível DEBUG, que o valor do token não aparece em nenhum registro de log nem em nenhuma resposta, inclusive nas de erro (FR-012)
- [X] T021 [P] [US2] Em `backend/tests/test_token_auth.py`, manter `"/api/v1/tokens"`, `"/"`, `"/projects/abc/board"` e `"/openapi.json"` em `test_bearer_is_refused_outside_the_api` e acrescentar um caso confirmando que o Bearer continua recusado em `/api/v1/tokens` mesmo com o MCP habilitado

### Implementação da User Story 2

- [X] T022 [US2] Em `backend/app/core/auth.py`, no `__call__`, tratar `MCP_PATHS` antes da lógica Basic/local: sem esquema `Bearer` → `_refuse` 401 com `UNAUTHENTICATED` e o cabeçalho `WWW-Authenticate: Bearer realm="Agentic Dev MCP"`; o mesmo cabeçalho nos 401 do `_bearer` quando o caminho for MCP (os 401 de `/api/v1` seguem sem o cabeçalho, como hoje). Estender `_refuse` com um parâmetro opcional `headers` (depende de T018)
- [X] T023 [US2] Conferir em `mcp-server/agentic_mcp/http.py` e `mcp-server/agentic_mcp/client.py` que o token não é logado (os logs atuais registram método, caminho e status) e corrigir o que T020 apontar (depende de T020)

**Checkpoint**: US1 + US2 prontas. O endpoint pode ir para a internet.

---

## Phase 5: User Story 3 - Vários usuários e agentes ao mesmo tempo (Priority: P2)

**Goal**: chamadas simultâneas de usuários diferentes nunca se misturam, e reinícios não exigem reconfigurar
o cliente.

**Independent Test**: teste de concorrência com 50 chamadas e dois donos; quickstart §5 (reiniciar o backend).

### Testes da User Story 3 (escrever primeiro e confirmar que falham)

- [X] T024 [P] [US3] Em `backend/tests/test_mcp_http.py`, criar `test_concurrent_calls_never_mix_owners`: emitir um token para `alice` e outro para `bob`; disparar 50 chamadas `tools/call get_current_user` alternando os tokens, em paralelo, com `concurrent.futures.ThreadPoolExecutor(max_workers=16)` sobre o `TestClient`; afirmar que cada resposta contém o dono do token usado naquela chamada (0 trocas, SC-004). Repetir com uma tool de escrita (`create_project` com nomes `p-<dono>-<i>`) e conferir em `GET /api/v1/projects` que nenhum projeto foi criado para o dono errado (FR-013). Comentar que o teste protege a propagação de `contextvars` pelo SDK (research R4) e indicar o plano B
- [X] T025 [P] [US3] Em `backend/tests/test_mcp_http.py`, criar `test_works_across_restarts`: com o mesmo banco (`database_url`), fazer uma chamada num `TestClient(create_app())`, sair do contexto e fazer a mesma chamada, com o mesmo token e sem `initialize`, num novo `TestClient(create_app())` → 200 (FR-014, SC-006)

### Implementação da User Story 3

- [X] T026 [US3] Se T024 falhar, aplicar o plano B do research R4: no decorator `tool` de `mcp-server/agentic_mcp/tools/_common.py`, obter o `Authorization` de `ctx.request_context.request.headers` (injetando o `Context` do `MCPServer` no wrapper) e repassá-lo ao `ApiClient` por chamada; registrar a mudança no research. Se T024 e T025 passarem sem mudança, marcar esta tarefa como concluída sem alteração de código (depende de T024, T025). *Resultado: T024/T025 passaram; plano B não foi necessário.*

**Checkpoint**: US3 pronta. Isolamento e ausência de estado comprovados na suíte.

---

## Phase 6: User Story 4 - O operador decide se o endpoint fica ligado (Priority: P3)

**Goal**: `AGENTIC_MCP_HTTP_ENABLED=false` desliga `/mcp` (404) sem afetar o resto.

**Independent Test**: quickstart §5 (subir com a flag desligada).

### Testes da User Story 4 (escrever primeiro e confirmar que falham)

- [X] T027 [P] [US4] Em `backend/tests/test_mcp_http.py`, com `AGENTIC_MCP_HTTP_ENABLED=false`: `POST /mcp` e `POST /mcp/` → 404 `{"detail": "Not Found"}`, com token válido, inválido ou sem token; `GET /api/v1/projects` com o mesmo token → 200; `GET /health` → 200; com a flag no padrão, `POST /mcp` com token válido → 200 (FR-016)

### Implementação da User Story 4

- [X] T028 [US4] Em `backend/app/core/auth.py`, o `AuthMiddleware` recebe `mcp_enabled: bool` (passado em `backend/app/main.py` a partir de `settings.mcp_http_enabled`); desligado, `MCP_PATHS` → `JSONResponse({"detail": "Not Found"}, 404)` antes de qualquer autenticação. Confirmar que `main.py` não registra as rotas nem entra no lifespan do MCP com a flag desligada (T010) (depende de T027)

**Checkpoint**: todas as histórias prontas.

---

## Phase 7: Polish & Cross-Cutting Concerns

- [X] T029 [P] Em `README.md`, seção "Servidor MCP": acrescentar "Conexão remota" antes de "Operações", com o endereço `https://<instância>/mcp`, o comando `claude mcp add --transport http agentic-dev https://sua-instancia.onrender.com/mcp --header "Authorization: Bearer agd_pat_..."`, o JSON `{"type":"http","url":…,"headers":…}` (Cursor sem `type`), quando usar remoto ou local (Claude Desktop pelo arquivo JSON só aceita local), a tabela com `AGENTIC_MCP_HTTP_ENABLED` e `AGENTIC_MCP_ALLOWED_HOSTS`, o aviso de cerca de 1 minuto na primeira chamada após a hibernação da Render e "fora da v1: OAuth (conectores claude.ai/ChatGPT)" (FR-019)
- [X] T030 [P] Em `deploy/README.md`, documentar as duas settings novas para a Render (sugerir `AGENTIC_MCP_ALLOWED_HOSTS=["<nome>.onrender.com"]`) e, em `render.yaml`, acrescentar `AGENTIC_MCP_ALLOWED_HOSTS` com `sync: false`
- [X] T031 [P] Em `mcp-server/README.md`, trocar "Servidor MCP (stdio)" por "stdio e HTTP", acrescentar `http.py` à tabela "Estrutura" e citar que o backend importa o pacote; em `mcp-server/pyproject.toml`, atualizar a `description` para incluir HTTP
- [X] T032 [P] Mudar o status de `specs/011-remote-mcp-endpoint/adr-0008-remote-mcp-endpoint.md` para `Accepted` e registrar, se T026 tiver usado o plano B, a decisão final
- [X] T033 Rodar `uv run pytest` e `uv run mypy app tests` em `backend/`, e `uv run pytest` e `uv run mypy agentic_mcp tests` em `mcp-server/`; tudo verde (SC-007)
- [X] T034 Executar [quickstart.md](quickstart.md) §2–§5 localmente e registrar o resultado numa seção "Notas da validação" no fim de `specs/011-remote-mcp-endpoint/quickstart.md` (como na 010)
- [X] T035 Atualizar o graphify (`graphify-out/`) e incluí-lo no PR, com o commit `chore: update graphify` (regra do `CLAUDE.md` do repositório)

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: T001 primeiro; T002 depende de T001; T003 é independente.
- **Foundational (Phase 2)**: depende do Setup e **bloqueia todas as histórias**. A trilha do `mcp-server`
  (T004 → T007, T005 → T008) e a do backend (T006, T009, T011) andam em paralelo; T010 junta as duas.
- **US1 (Phase 3)**: depende só da Phase 2. É o MVP, mas **não deve ir para produção sem a US2**.
- **US2 (Phase 4)**: depende só da Phase 2. Pode ser feita ao mesmo tempo que a US1, mas ambas editam
  `backend/tests/test_mcp_http.py` (casos em funções separadas, fácil de mesclar).
- **US3 (Phase 5)**: depende da Phase 2; não depende de US1/US2.
- **US4 (Phase 6)**: depende da Phase 2; edita `auth.py` depois da US2 (T022 antes de T028, para evitar
  conflito).
- **Polish (Phase 7)**: depende das histórias desejadas; T033–T035 por último.

### User Story Dependencies

- **US1 (P1)**: nenhuma.
- **US2 (P1)**: nenhuma no código; é pré-requisito para publicar (endpoint na internet).
- **US3 (P2)**: nenhuma; T026 só existe se o teste de concorrência falhar.
- **US4 (P3)**: nenhuma no comportamento; ordem de edição em `auth.py` depois de T022.

### Within Each User Story

- Testes primeiro, confirmando que falham (Princípio V).
- `mcp-server`: `client.py` → `http.py`.
- Backend: `config.py` → `auth.py` → `main.py`.

### Parallel Opportunities

- Phase 1: T002 e T003.
- Phase 2: T004, T005 e T006 (testes); T011 em qualquer momento; a trilha do `mcp-server` em paralelo com
  T009.
- US1: T012–T016 juntos.
- US2: T018–T021 juntos.
- US3: T024 e T025 juntos.
- Polish: T029–T032 juntos.

---

## Parallel Example: Phase 2 (Foundational)

```bash
# Testes primeiro, todos ao mesmo tempo:
Task: "T004 token_provider em mcp-server/tests/unit/test_client.py"
Task: "T005 build_http_app em mcp-server/tests/unit/test_http.py"
Task: "T006 caso fundacional em backend/tests/test_mcp_http.py"

# Implementações sem dependência entre si:
Task: "T007 ApiClient.token_provider em mcp-server/agentic_mcp/client.py"
Task: "T009 ramo /mcp no AuthMiddleware em backend/app/core/auth.py"
Task: "T011 'mcp' em RESERVED_PREFIXES em backend/app/core/spa.py"
```

## Parallel Example: User Story 2

```bash
Task: "T018 recusas de autenticação em backend/tests/test_mcp_http.py"
Task: "T019 escopo e permissões em backend/tests/test_mcp_http.py"
Task: "T020 last_used_at e token fora dos logs em backend/tests/test_mcp_http.py"
Task: "T021 Bearer fora da API em backend/tests/test_token_auth.py"
```

---

## Implementation Strategy

### MVP First (US1 + US2)

1. Phase 1 (Setup) → Phase 2 (Foundational).
2. Phase 3 (US1): **validar** com o quickstart §2–§3 localmente.
3. Phase 4 (US2): obrigatória antes de qualquer deploy público, porque o endpoint fica na internet.
4. **Parar e validar**: deploy na Render com `AGENTIC_MCP_ALLOWED_HOSTS` e conectar um cliente real.

### Incremental Delivery

1. Setup + Foundational → o endpoint responde a um token válido.
2. US1 → paridade das 36 operações (demo local).
3. US2 → segurança completa (pode ir para produção).
4. US3 → garantias de concorrência e reinício na suíte.
5. US4 → flag para desligar.
6. Polish → documentação, ADR aceito, validação do quickstart, graphify.

### Notes

- Não alterar `mcp-server/agentic_mcp/tools/*` nem `server.py`: a paridade (FR-002/003) vem de
  reaproveitá-los. A única exceção é o plano B da T026.
- Commit por tarefa ou por grupo lógico; o PR vai para `main`.
