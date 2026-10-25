# Implementation Plan: Servidor MCP do Agentic Dev

**Branch**: `010-agentic-dev-mcp-server` | **Date**: 2026-10-25 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/010-agentic-dev-mcp-server/spec.md`

## Summary

Criar um servidor MCP local (`agentic-mcp`) que o cliente MCP (ex.: Claude Code) inicia por stdio na máquina
do desenvolvedor. Ele expõe 36 operações para consultar e gerenciar o Agentic Dev (leitura, condução de
entregas, Kanban e configuração), sempre em nome do usuário dono de um **token de acesso pessoal (PAT)**.

**Abordagem técnica** (ver [research.md](research.md)):

- **MCP** (`mcp-server/`, novo pacote Python): é um cliente fino da API REST `/api/v1`, feito com o SDK
  oficial `mcp` (FastMCP) e `httpx` (R1–R3). Não reimplementa regras. As únicas lógicas próprias são a
  confirmação para excluir agente e arquivar entrega, a paginação e o truncamento no cliente, a remoção de segredos e a tradução
  de erros em categorias estáveis (R9, R10). O tempo real e o disparo de agentes já acontecem nas rotas REST.
- **Backend**: tabela `personal_access_tokens` (migração `0006`, [ADR-0007](adr-0007-personal-access-tokens.md)).
  `AuthMiddleware` substitui o `BasicAuthMiddleware` e aceita `Bearer agd_pat_…` só em `/api/v1/*`, com o
  escopo `read` aplicado pelo método HTTP (R4, R5). Endpoints `GET/POST /tokens` e `DELETE /tokens/{id}`
  (R6). `GET /me` ganha `auth_method` e `token_scope`.
- **Frontend**: página `/tokens` ("Tokens de acesso"), aberta por um ícone de chave na navbar, para gerar
  (valor exibido uma vez), listar e revogar tokens (R6).
- **Desarquivar entrega**: **não** é oferecido, porque o arquivamento é permanente desde a feature 007
  (FR-016). Como a ação não tem volta, `archive_delivery` exige `confirm=true`, como `delete_agent` (spec
  FR-004 e FR-010 corrigidos na clarificação; R8).

## Technical Context

**Language/Version**: Python 3.12 (backend e `mcp-server`); TypeScript 5.9 strict + React 19 (frontend).

**Primary Dependencies**: **novas** no `mcp-server`: `mcp` (SDK oficial, FastMCP) e `httpx`. Backend e
frontend sem dependências novas (FastAPI, Pydantic v2, SQLAlchemy 2.0 async, Alembic; react-router,
styled-components, @tanstack/react-query, lucide-react, axios).

**Storage**: PostgreSQL. Nova tabela `personal_access_tokens` (migração `0006`). Tabelas existentes não mudam.

**Testing**: pytest (backend: `test_personal_tokens.py`, `test_token_auth.py`, `test_migrations.py`;
`mcp-server/tests/{contract,unit,integration}` com `httpx.MockTransport`, sessão MCP em memória e
`httpx.ASGITransport` para o app real); Vitest + Testing Library (frontend).

**Target Platform**: `agentic-mcp` em macOS/Linux/Windows com Python 3.12 e `uv`, iniciado por clientes MCP
via stdio. Backend no container Docker existente (Render).

**Project Type**: aplicação web (SPA + API) + novo pacote CLI/servidor MCP local.

**Performance Goals**: leituras ≤ 2 s em p95 para projetos com 50 entregas e 500 cards (SC-005): uma chamada
REST por operação, com paginação em memória. Alterações visíveis na interface em ≤ 2 s (SC-004), pelo
broadcast existente. O custo da autenticação por PAT é uma consulta por índice único por requisição.

**Constraints**:
- Sem portas abertas nem conexões de entrada na máquina do desenvolvedor (FR-015, Princípio I).
- O PAT não autentica na SPA, em `/ws/clients` nem em `/api/v1/tokens` (FR-017).
- A revogação vale na requisição seguinte, sem cache (FR-016).
- O token `read` nunca altera dados (FR-018). O token nunca concede mais do que o dono tem.
- Nenhum segredo nas respostas do MCP (FR-013). O stdout é reservado ao protocolo; os logs vão para o stderr.
- Timeout de 15 s por chamada à API (edge case "indisponível").
- Sem Tailwind (constituição IV).

**Scale/Scope**: backend: 1 tabela + migração, 1 modelo, 3 schemas, 1 service, 1 router (3 endpoints), o
middleware de autenticação reescrito, ajustes em `CurrentUser`/`MeRead`/`main.py`. MCP: 1 pacote com cerca
de 6 módulos e 36 operações. Frontend: 1 rota, 1 página, 4 componentes, 1 hook e ajustes em
`Navbar`/`paths`/`AppRoutes`/`api`/`types`. Documentação: seção "Servidor MCP" no README.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Avaliação | Status |
|---|---|---|
| **I. Cloud Control Plane & Local Runner Security** | O MCP roda localmente, iniciado pelo cliente via stdio, e só faz conexões **de saída** para a API na nuvem. Não abre portas, não usa túnel e a nuvem nunca chama a máquina. O MCP não executa código nem git; as execuções continuam no Local Runner. Protocolo e token do runner inalterados. | ✅ |
| **II. Event-Driven Reactive Kanban** | `move_card` usa `POST /cards/{id}/move`, que dispara os agentes da coluna e respeita `auto_advance`, exatamente como a interface. Nenhuma regra nova no Kanban. | ✅ |
| **III. Delivery Phasing & Spec-Driven Workflow** | Aprovar antes de avançar, Lista de Tarefas/Execução fixas e fases congeladas com entregas ativas continuam garantidos pela API (o MCP só repassa os erros). Pipelines configuráveis via `set_pipeline`. | ✅ |
| **IV. Strict Technology Stack** | O `mcp-server` é Python 3.12 com Pydantic (via FastMCP) e `httpx`. O backend segue FastAPI + Pydantic v2 estrito + SQLAlchemy async + Alembic; o frontend, React 19 + styled-components. O MCP não é coberto pela lista da constituição; como é CLI local, segue o padrão Python do runner, trocando Typer/websockets pelo SDK MCP, porque o transporte stdio já é o CLI. A mudança de schema e de autenticação está no [ADR-0007](adr-0007-personal-access-tokens.md). | ✅ |
| **V. Test-First & Real-Time Observability** | Os 3 endpoints REST novos e o middleware têm suítes pytest ([tokens-api.md](contracts/tokens-api.md)). As operações MCP têm testes de contrato, unidade e integração. Migração testada. mypy strict no backend e no `mcp-server`; TypeScript strict. O streaming em tempo real de logs continua na interface; o MCP consulta sob demanda (premissa da spec). | ✅ |

**Pós-design (Phase 1)**: reavaliado após data-model e contratos. Sem violações. A mudança estrutural
(tabela `personal_access_tokens` + nova credencial na API) tem ADR. A tensão com a spec (desarquivar) foi
resolvida a favor da regra vigente e corrigida na spec (R8), sem violar a constituição.

## Project Structure

### Documentation (this feature)

```text
specs/010-agentic-dev-mcp-server/
├── spec.md
├── plan.md                              # Este arquivo
├── research.md                          # Phase 0
├── data-model.md                        # Phase 1
├── quickstart.md                        # Phase 1
├── adr-0007-personal-access-tokens.md   # Governança (mudança de schema)
├── contracts/
│   ├── mcp-tools.md                     # Catálogo das 36 operações MCP
│   ├── tokens-api.md                    # /api/v1/tokens + autenticação Bearer
│   └── ui-tokens.md                     # Página /tokens
├── checklists/requirements.md
└── tasks.md                             # Phase 2 (/speckit-tasks — não criado aqui)
```

### Source Code (repository root)

```text
backend/
├── alembic/versions/0006_personal_access_tokens.py     # novo
├── app/
│   ├── core/
│   │   ├── auth.py                 # novo: AuthMiddleware (Basic + Bearer PAT); substitui basic_auth.py
│   │   ├── basic_auth.py           # removido (lógica Basic migra para auth.py)
│   │   ├── current_user.py         # + auth_method, token_scope
│   │   └── security.py             # + generate_personal_token, PAT_PREFIX
│   ├── models/personal_token.py    # novo: PersonalAccessToken
│   ├── schemas/personal_token.py   # novo: Create / Read / Issued
│   ├── schemas/me.py               # + auth_method, token_scope
│   ├── services/personal_tokens.py # novo: issue, list_for, revoke, authenticate, touch_last_used
│   ├── api/v1/tokens.py            # novo router
│   ├── api/v1/me.py                # expõe os novos campos
│   └── main.py                     # instala AuthMiddleware sempre; inclui tokens.router
└── tests/
    ├── test_personal_tokens.py     # novo
    ├── test_token_auth.py          # novo
    ├── test_hosting.py             # ajustado (import do middleware)
    └── test_migrations.py          # + 0006

mcp-server/                          # novo pacote
├── pyproject.toml                   # agentic-mcp; deps: mcp, httpx; dev: pytest, pytest-asyncio, mypy, agentic-backend (path)
├── agentic_mcp/
│   ├── __init__.py
│   ├── __main__.py / cli.py         # entrypoint `agentic-mcp` → FastMCP.run("stdio")
│   ├── config.py                    # AGENTIC_MCP_URL / TOKEN / TIMEOUT
│   ├── client.py                    # ApiClient (httpx) + tradução de erros (R9)
│   ├── results.py                   # paginação, truncamento, sanitizador (R10)
│   ├── server.py                    # FastMCP("agentic-dev", instructions=...)
│   └── tools/
│       ├── read.py                  # 17 operações de leitura
│       ├── deliveries.py            # 7 operações da entrega
│       ├── kanban.py                # 4 operações do Kanban
│       └── config.py                # 8 operações de configuração
└── tests/
    ├── contract/test_tools.py
    ├── unit/test_client.py, test_results.py
    └── integration/test_flows.py    # US1–US4 contra o app FastAPI real (ASGITransport + SQLite)

frontend/src/
├── pages/TokensPage.tsx                                  # novo
├── components/tokens/{TokenList,CreateTokenDialog,TokenRevealDialog,RevokeTokenDialog}.tsx  # novos
├── hooks/useTokens.ts                                    # novo
├── services/api.ts, types/api.ts                         # tokens
├── routes/paths.ts, routes/AppRoutes.tsx                 # /tokens
└── components/layout/Navbar.tsx                          # botão de chave

README.md                            # nova seção "Servidor MCP" (FR-014)
```

**Structure Decision**: aplicação web existente (`backend/` + `frontend/`) mais um terceiro pacote Python
independente, `mcp-server/`, no mesmo molde do `runner/`. O backend recebe só a camada de PAT; o MCP não
importa código do backend em runtime (apenas nos testes de integração, como dependência de desenvolvimento).

## Complexity Tracking

Sem violações da constituição a justificar.
