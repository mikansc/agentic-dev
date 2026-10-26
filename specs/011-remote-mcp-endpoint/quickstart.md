# Quickstart: validar o endpoint MCP remoto

**Feature**: [spec.md](spec.md) | **Contrato**: [contracts/mcp-http.md](contracts/mcp-http.md)

## Pré-requisitos

- Backend local rodando em `http://localhost:8000` (seção "Desenvolvimento" do README), com Postgres do
  `docker-compose.yml`.
- Dois tokens gerados em `/tokens`: um **leitura e escrita** (`$PAT_RW`) e um **somente leitura** (`$PAT_RO`).
  Para o cenário de dois usuários, ligue basic auth com dois logins ou use um segundo banco.
- Opcional: `npx @modelcontextprotocol/inspector`.

## 1. Testes automatizados

```bash
cd backend && uv run pytest tests/test_mcp_http.py tests/test_token_auth.py tests/test_hosting.py
```

```bash
cd mcp-server && uv run pytest && uv run mypy agentic_mcp tests
```

Esperado: tudo verde, incluindo o teste de concorrência (SC-004) e a suíte inalterada do stdio (SC-007).

## 2. Handshake e lista de operações (US1, SC-002)

```bash
curl -s http://localhost:8000/mcp -H "Authorization: Bearer $PAT_RW" -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | jq '.result.tools | length'
```

Esperado: `36`. Repita com `/mcp/`: mesma resposta, sem 307.

## 3. Cliente real (US1, SC-001)

```bash
claude mcp add --transport http agentic-dev-remote http://localhost:8000/mcp --header "Authorization: Bearer $PAT_RW"
```

Peça ao assistente: "quem sou eu no Agentic Dev?" e "crie um card na entrega X". Confira o card na interface.

## 4. Segurança (US2, SC-003)

| Ação | Esperado |
|---|---|
| `curl` sem `Authorization` | 401 + `WWW-Authenticate: Bearer realm="Agentic Dev MCP"` |
| `curl -u admin:senha` (basic auth ligado) | 401, sem pedir login no navegador |
| `tools/call create_card` com `$PAT_RO` | 200 com `isError: true` e `sem_permissao` / `token_read_only` |
| revogar `$PAT_RW` em `/tokens` e repetir o passo 2 | 401 |

## 5. Operação (US3, US4)

- Reinicie o backend e repita o passo 3 no mesmo cliente: deve funcionar sem reconfigurar (SC-006).
- Suba com `AGENTIC_MCP_HTTP_ENABLED=false`: `POST /mcp` → 404; a interface e `/api/v1` seguem normais; o
  servidor stdio (`uvx … agentic-mcp`) continua funcionando.
- Na Render, com `AGENTIC_MCP_ALLOWED_HOSTS=["sua-instancia.onrender.com"]`: passo 2 contra a URL pública →
  `36`. A primeira chamada após a hibernação pode levar cerca de 1 minuto.

## Notas da validação (2026-10-25)

- **Automatizado**: backend com 249 testes passando e 1 skip (25 em `test_mcp_http.py`); `mcp-server` com
  127 passando. mypy strict limpo no `mcp-server`. No backend, nenhum erro novo em relação ao `main`, que já
  tinha 14 erros de mypy, e esta branch tem 13.
- **Servidor real** (uvicorn + SQLite migrado com Alembic, porta 8011):
  - §2: `tools/list` = 36 em `/mcp`; em `/mcp/`, 200 sem redirect.
  - §3: `get_current_user` = `local`.
  - §4: sem token → 401 com `WWW-Authenticate: Bearer realm="Agentic Dev MCP"`; token read em
    `create_project` → `sem_permissao: This access token is read-only`; token revogado → 401 na chamada
    seguinte.
  - `GET /mcp` → 405 imediato.
  - O token não aparece no log do servidor.
- **Cliente MCP real**: o cliente Streamable HTTP do SDK `mcp` (o mesmo transporte do
  `claude mcp add --transport http`) fez `initialize`, `list_tools` (36) e `get_current_user` sem erro.
- **Imagem Docker**: `docker build -f deploy/Dockerfile .` passa, e `agentic_mcp` e `app.main` importam
  dentro do container.
- **Não validado aqui**: o deploy na Render com `AGENTIC_MCP_ALLOWED_HOSTS` e o §5 manual (reinício e flag
  desligada). Os dois são cobertos por `test_works_across_restarts`, `test_allowed_hosts_restrict_the_host`
  e `test_disabled_endpoint_is_404`.
- **Achado fora do escopo**: dois `create_project` simultâneos com o banco vazio disputam a criação da linha
  única de `app_settings` (feature 009) e um deles falha com `IntegrityError`. Acontece pela API também, não
  só pelo MCP. O teste de concorrência cria o primeiro projeto antes das chamadas paralelas.
