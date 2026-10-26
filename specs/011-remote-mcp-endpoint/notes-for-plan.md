# Notas técnicas para o `/speckit-plan` (011-remote-mcp-endpoint)

Levantadas antes da spec, ao inspecionar o código e o SDK `mcp` 2.3.0. Não fazem parte da spec; servem de ponto
de partida para `research.md` e `plan.md`.

- **Transporte**: `MCPServer.streamable_http_app(stateless_http=True, json_response=True)`. Sem sessão em
  memória (FR-014) e sem SSE (fora do escopo).
- **Chamadas internas em processo**: as tools chamam `/api/v1` via `httpx.ASGITransport(app)`, o mesmo mecanismo
  dos testes de integração do `mcp-server`. Cada chamada passa de novo pelo `AuthMiddleware`, que aplica o
  escopo read/write (FR-009) e atualiza o `last_used` (FR-011). O PAT é validado duas vezes por chamada (aceito).
- **Token por requisição**: o `ApiClient` (`mcp-server/agentic_mcp/client.py`) hoje fixa o header no
  construtor. A ideia é aceitar um `token_provider` e resolver o header em cada `request()`. No stdio, o provider
  devolve `AGENTIC_MCP_TOKEN`; no HTTP, um contextvar preenchido por um wrapper ASGI. No modo stateless o
  `StreamableHTTPSessionManager` roda o handler via `self._task_group.start(...)`, e o contextvar deve ser
  herdado da task da requisição. **Provar com teste de concorrência (FR-013/SC-004)**. Plano B: ler o header em
  `ctx.request_context.request` dentro do decorator `tool` de `tools/_common.py`.
- **`AuthMiddleware`** (`backend/app/core/auth.py`): `/mcp` aceita Bearer sem a regra `READ_METHODS`, porque toda
  chamada MCP é POST e o escopo é aplicado na chamada interna. Basic auth e o modo local não valem em `/mcp`
  (FR-007). O 401 em `/mcp` responde com `WWW-Authenticate: Bearer`, que mais tarde recebe o `resource_metadata`
  do OAuth.
- **`transport_security`**: passar de forma explícita. Com o `host` padrão `127.0.0.1`, o SDK liga a proteção
  contra DNS rebinding só para localhost e bloquearia o domínio do Render (FR-018). Opções: hosts permitidos
  vindos das settings, ou desligar a proteção, já que o endpoint exige Bearer.
- **Montagem** (`backend/app/main.py`): rota antes do `SpaStaticFiles` montado em `/`. Evitar o 307 de
  `/mcp` → `/mcp/` (FR-017). Entrar em `session_manager.run()` no `lifespan`. Flag
  `AGENTIC_MCP_HTTP_ENABLED` nas settings e em `.env.example` (FR-016).
- **Empacotamento**: o backend passa a depender de `agentic-mcp` (path source `../mcp-server`), mas o
  `mcp-server` já tem `agentic-backend` como dependência de desenvolvimento (ciclo). Validar `uv lock` primeiro;
  plano B: uv workspace na raiz. `deploy/Dockerfile` precisa copiar `mcp-server/` antes do `uv sync`.
- **Testes**: `backend/tests/test_mcp_http.py` com JSON-RPC direto (initialize, tools/list = 36, get_current_user,
  401 sem token, com token inválido e com basic auth, read → `token_read_only`, token revogado, `/mcp/` sem
  redirect, flag desligada → 404, concorrência). Testes do middleware atualizados. Os testes do `mcp-server`
  continuam sem mudança (SC-007).
- **Documentação**: README ("Servidor MCP" → opção remota com `claude mcp add --transport http … --header
  "Authorization: Bearer …"` e JSON `{"type":"http","url":…,"headers":…}`), ADR-0008.
- **Depois (fora do escopo)**: OAuth 2.1 via `token_verifier`/`auth` do `MCPServer`, sem mexer nas tools.
