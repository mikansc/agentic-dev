# Implementation Plan: Endpoint MCP remoto do Agentic Dev

**Branch**: `011-remote-mcp-endpoint` | **Date**: 2026-10-25 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/011-remote-mcp-endpoint/spec.md`

## Summary

Publicar as 36 operações do `agentic-mcp` (feature 010) num endereço `/mcp` da própria instância, pelo
transporte MCP Streamable HTTP, autenticado só por token de acesso pessoal. O servidor stdio continua igual.

**Abordagem técnica** (ver [research.md](research.md), validada por spikes no SDK `mcp` 2.3.0):

- **Backend**: rotas `POST /mcp` e `POST /mcp/` (sem redirect, antes do SPA) servem
  `MCPServer.streamable_http_app(stateless_http=True, json_response=True)`. O `session_manager` roda no
  `lifespan`. Settings novas: `AGENTIC_MCP_HTTP_ENABLED` (padrão `true`) e `AGENTIC_MCP_ALLOWED_HOSTS`
  (proteção de Host do SDK; vazio = desligada) (R1, R2, R6, R7).
- **Reuso total das tools**: o backend depende de `agentic-mcp` (path source). As tools chamam `/api/v1` **em
  processo** via `httpx.ASGITransport(app)`, e o `AuthMiddleware` aplica escopo e `last_used_at` como hoje
  (R3, R8).
- **Token por requisição**: o `ApiClient` ganha `token_provider`. No HTTP, ele lê um `ContextVar` preenchido
  por um wrapper ASGI; no stdio, devolve a env var. O spike não trocou nenhuma identidade em 60 chamadas
  concorrentes (R4).
- **`AuthMiddleware`**: `/mcp*` exige Bearer (Basic e modo local não valem), responde 401 com
  `WWW-Authenticate: Bearer realm="Agentic Dev MCP"` e não aplica `READ_METHODS` (todo JSON-RPC é POST; o
  escopo é checado na chamada interna). Com a flag desligada, `/mcp*` → 404 (R5, R7).
- **Docs**: seção remota no README, settings no `.env.example`,
  [ADR-0008](adr-0008-remote-mcp-endpoint.md).

## Technical Context

**Language/Version**: Python 3.12 (backend e `mcp-server`).

**Primary Dependencies**: backend ganha `agentic-mcp` (path `../mcp-server`, editable), que traz `mcp`
2.3.0 e `httpx` como dependências de runtime. Nenhuma outra dependência nova. Frontend inalterado.

**Storage**: PostgreSQL, **sem mudança de schema** (reusa `personal_access_tokens`).

**Testing**: pytest + mypy strict. Novo `backend/tests/test_mcp_http.py` (JSON-RPC via
`httpx.ASGITransport` com `lifespan`); ajustes em `test_token_auth.py` e `test_hosting.py`; `mcp-server` ganha
testes unitários do `token_provider`, e a suíte atual fica intacta.

**Target Platform**: container Docker existente na Render (single worker, HTTPS da plataforma).

**Project Type**: aplicação web (SPA + API) + pacote `mcp-server` reutilizado como biblioteca pelo backend.

**Performance Goals**: SC-005: no máximo 1 s a mais que a mesma consulta pela API em p95. O custo extra é uma
volta em processo (sem rede) e uma validação de token a mais (consulta por índice único).

**Constraints**:
- Sem sessão em memória: tudo stateless (FR-014).
- O token nunca em respostas nem em logs (FR-012).
- `GET`/`DELETE` não chegam ao SDK (o GET abre um SSE infinito no modo stateless; spike R7).
- Proteção de Host do SDK configurada explicitamente (o padrão bloqueia o domínio da Render; spike R6).
- O servidor stdio e sua configuração ficam inalterados (FR-004, SC-007).

**Scale/Scope**: `mcp-server`: `client.py`/`config.py` (provider), novo `http.py` (≈ 60 linhas: contextvar,
wrapper ASGI, `build_http_app`). Backend: `main.py` (rotas + lifespan), `core/auth.py` (ramo `/mcp`),
`core/config.py` (2 settings), `core/spa.py` (prefixo reservado), `pyproject.toml`/`uv.lock`. Deploy: 1 linha
no `Dockerfile`. Docs: README, `.env.example`, ADR-0008.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Avaliação | Status |
|---|---|---|
| **I. Cloud Control Plane & Local Runner Security** | O endpoint roda **na nuvem**, no control plane, e recebe conexões de clientes MCP, como a API já recebe. Nada muda na máquina do desenvolvedor: nenhuma porta aberta, túnel ou conexão de entrada; o runner e seu protocolo ficam inalterados. As operações não executam código nem git; o que dispara agentes continua indo ao Local Runner pela conexão reversa existente. | ✅ |
| **II. Event-Driven Reactive Kanban** | Mesmas tools e mesmas rotas REST (`move_card` → `POST /cards/{id}/move`), então `auto_advance` e o disparo de agentes ficam idênticos. | ✅ |
| **III. Delivery Phasing & Spec-Driven Workflow** | Regras de fase garantidas pela API e só repassadas (paridade, FR-003). | ✅ |
| **IV. Strict Technology Stack** | Python 3.12 + FastAPI + AsyncIO no backend; o SDK `mcp` e o `httpx` já foram aceitos na 010. Sem frontend novo. | ✅ |
| **V. Test-First & Real-Time Observability** | O endpoint novo tem suíte pytest própria (contrato em [contracts/mcp-http.md](contracts/mcp-http.md)), incluindo autenticação, escopo, concorrência e flag. mypy strict nos dois pacotes. Tempo real inalterado. | ✅ |
| **Governance (ADR)** | Mudança estrutural de autenticação (novo caminho aceitando PAT) registrada no [ADR-0008](adr-0008-remote-mcp-endpoint.md). Sem mudança de schema nem do protocolo do runner. | ✅ |

**Pós-design (Phase 1)**: reavaliado após data-model, contrato e quickstart. Sem violações. Ponto de atenção
(não violação): o isolamento entre usuários depende da propagação de `contextvars` pelo SDK. Fica coberto por
um teste de concorrência na suíte, com plano B documentado (R4).

## Project Structure

### Documentation (this feature)

```text
specs/011-remote-mcp-endpoint/
├── plan.md                         # este arquivo
├── spec.md
├── notes-for-plan.md               # insumo levantado antes do plano
├── research.md                     # R1–R10 + resultados dos spikes
├── data-model.md                   # sem schema novo; contextvar e settings
├── quickstart.md
├── adr-0008-remote-mcp-endpoint.md
├── contracts/
│   └── mcp-http.md                 # transporte, status, autenticação
├── checklists/requirements.md
└── tasks.md                        # /speckit-tasks (ainda não criado)
```

### Source Code (repository root)

```text
mcp-server/
├── agentic_mcp/
│   ├── client.py        # token_provider resolvido por request()
│   ├── config.py        # Settings.missing considera o token resolvido
│   ├── server.py        # inalterado (build_server(client))
│   └── http.py          # NOVO: current_token, wrapper ASGI, build_http_app(api_app, settings)
└── tests/unit/test_client.py   # + casos do token_provider

backend/
├── pyproject.toml / uv.lock    # + agentic-mcp (path ../mcp-server)
├── .env.example                # + AGENTIC_MCP_HTTP_ENABLED, AGENTIC_MCP_ALLOWED_HOSTS
├── app/
│   ├── main.py                 # rotas POST /mcp e /mcp/ antes do SPA; session_manager no lifespan
│   └── core/
│       ├── auth.py             # ramo /mcp: só Bearer, 401 Bearer, 404 com a flag desligada
│       ├── config.py           # mcp_http_enabled, mcp_allowed_hosts
│       └── spa.py              # "mcp" em RESERVED_PREFIXES
└── tests/
    ├── test_mcp_http.py        # NOVO
    ├── test_token_auth.py      # ajuste do caso "bearer fora da API"
    └── test_hosting.py         # /mcp* não vira index.html

deploy/Dockerfile               # COPY mcp-server/ /mcp-server antes do uv sync
README.md                       # "Servidor MCP" → conexão remota
```

**Structure Decision**: o código do transporte HTTP fica no pacote `mcp-server` (`agentic_mcp/http.py`), ao
lado das tools e do `ApiClient` que ele configura. O backend só monta o app e cuida de autenticação e
settings. Assim o `mcp-server` continua independente do backend em runtime, e o backend não conhece os
detalhes internos das tools.

## Ordem sugerida (para o `/speckit-tasks`)

1. Empacotamento: dependência e lockfile no backend, mais o `Dockerfile`; validar `uv sync --frozen` no build.
2. `ApiClient.token_provider` + testes; a suíte stdio continua verde.
3. `agentic_mcp/http.py` com o teste de concorrência (falhar cedo, se o SDK mudar).
4. Settings, `AuthMiddleware`, `spa.py`, rotas e lifespan em `main.py`, e `test_mcp_http.py`.
5. README, `.env.example`, ADR-0008 → `Accepted`; validar com o [quickstart](quickstart.md) local e na Render.

## Complexity Tracking

Sem violações da constituição a justificar.
