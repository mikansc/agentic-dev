# Implementation Plan: Login via GitHub

**Branch**: `012-github-login` | **Date**: 2026-10-26 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/012-github-login/spec.md`

## Summary

Trocar o login compartilhado (HTTP basic) e o modo `local` por **contas individuais** autenticadas por um
**GitHub App**, pré-cadastradas por email por um administrador, com sessão por cookie no servidor, auditoria
persistida e uso do token do usuário para **listar e verificar repositórios** na criação de projetos.

**Abordagem técnica** (ver [research.md](research.md)):

- **Login**: `/api/v1/auth/github/login|callback` com `state` + PKCE guardados num cookie Fernet de 10 min;
  casamento por `github_id` ou por email verificado; sessão `agd_session` com hash no banco, deslizante de 14
  dias (R1–R3, R5).
- **AuthMiddleware reescrito**: sessão ou PAT em `/api/v1/*`, só sessão em `/api/v1/tokens*` e
  `/ws/clients`, `/mcp` inalterado, SPA público, `Origin` obrigatório em escrita por cookie, status do usuário
  checado a cada requisição (R4).
- **Usuários e auditoria**: tabelas `users` e `audit_events`, root criado no `lifespan`, API
  `/api/v1/users*` e `/api/v1/audit-events` sob `users.manage` (R8, [contracts/users-api.md](contracts/users-api.md)).
- **GitHub**: `github_authorizations` cifrada (Fernet) com refresh automático; `GET /github/repositories`,
  verificação em `POST`/`PATCH /projects`, `GET /projects/{id}/repository-access` com cache de 5 min (R6, R7).
- **Migração 0007**: tabelas novas, PATs com `owner_id` (antigos apagados), colunas `*_id` de autoria ao lado
  do texto legado (R11).
- **Frontend**: `/login`, guarda de rota + interceptor 401, menu do usuário, `/settings/users` com auditoria,
  `RepoPicker`, banner de acesso, "(legado)"; proxy do Vite em dev (R10).
- **Docs**: [ADR-0009](adr-0009-github-login.md), `render.yaml`, `.env.example`, `deploy/README.md`, README.

## Technical Context

**Language/Version**: Python 3.12 (backend); TypeScript strict + React 19 (frontend).

**Primary Dependencies**: backend ganha `cryptography` (Fernet) e declara `httpx` como dependência direta
(já vem pelo `agentic-mcp`); dev ganha `respx`. Frontend sem dependência nova.

**Storage**: PostgreSQL; migração Alembic `0007_users_and_github_login` (4 tabelas novas, 4 alteradas — ver
[data-model.md](data-model.md)). Testes continuam aceitando SQLite (índice único parcial com
`sqlite_where`/`postgresql_where`).

**Testing**: pytest + mypy strict; `respx` para o GitHub; vitest no frontend. Fixture `client` autenticado
como admin por padrão (R12).

**Target Platform**: container Docker na Render (single worker, HTTPS da plataforma); dev local com Vite
proxy.

**Project Type**: aplicação web (SPA + API FastAPI) + `mcp-server` reutilizado e runner inalterado.

**Performance Goals**: autenticação por requisição = 1 consulta por índice (sessão ⨝ usuário) e no máximo uma
escrita por minuto; login completo < 1 min (SC-001), dominado pelo GitHub.

**Constraints**:
- Nenhum segredo (tokens GitHub, valor de sessão, `client_secret`) em resposta ou log.
- Sem bypass por env (FR-035); app não sobe sem as settings obrigatórias (FR-007).
- Protocolo do runner e `/mcp` inalterados (FR-033, constituição I).
- Falha do GitHub nunca derruba sessão nem bloqueia abrir projeto (FR-026, FR-029).

**Scale/Scope**: dezenas de usuários, dezenas de projetos, até 1.000 repositórios por usuário no seletor.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Avaliação | Status |
|---|---|---|
| **I. Cloud Control Plane & Local Runner Security** | Toda a mudança é no control plane. O runner continua conectando para fora com `proj_tok_` e criando PRs com o `gh` local; o servidor não recebe credenciais de escrita no GitHub nem abre conexões para a máquina do desenvolvedor. | ✅ |
| **II. Event-Driven Reactive Kanban** | Sem mudança no Kanban, colunas, `auto_advance` ou disparo de agentes. | ✅ |
| **III. Delivery Phasing & Spec-Driven Workflow** | Sem mudança nas fases. Autoria de arquivamento/exclusão passa a referenciar usuário, preservando o histórico. | ✅ |
| **IV. Strict Technology Stack** | FastAPI/AsyncIO, SQLAlchemy 2 async, Alembic, Pydantic v2; React 19 + Styled Components (sem Tailwind). `cryptography` e `respx` são bibliotecas de apoio, não mudam o stack. | ✅ |
| **V. Test-First & Real-Time Observability** | Suítes pytest novas para auth, usuários, auditoria, repositórios e migração; contratos em [contracts/](contracts/). mypy strict e TS strict. `/ws/clients` continua em tempo real, agora autenticado por sessão. | ✅ |
| **Governance (ADR)** | Mudança de schema e de autenticação registrada no [ADR-0009](adr-0009-github-login.md). | ✅ |

**Pós-design (Phase 1)**: reavaliado após data-model, contratos e quickstart. Sem violações. Pontos de atenção:
(a) o cache de acesso a repositório e o lock de refresh são por processo — corretos no single worker atual,
registrados no ADR; (b) a suíte existente depende do modo `local` e precisa do fixture autenticado antes de
qualquer outra mudança (ordem 2 abaixo).

## Project Structure

### Documentation (this feature)

```text
specs/012-github-login/
├── plan.md                     # este arquivo
├── spec.md
├── research.md                 # R1–R12
├── data-model.md
├── quickstart.md
├── adr-0009-github-login.md
├── contracts/
│   ├── auth-api.md             # login, callback, logout, middleware, /me
│   ├── users-api.md            # /users, /audit-events
│   ├── github-repos-api.md     # /github/repositories, verificação em /projects, repository-access
│   └── ui.md                   # /login, /settings/users, RepoPicker, banner, (legado)
├── checklists/requirements.md
└── tasks.md                    # /speckit-tasks (ainda não criado)
```

### Source Code (repository root)

```text
backend/
├── pyproject.toml / uv.lock            # + cryptography, httpx (direto); dev: + respx
├── .env.example                        # settings novas; remove basic auth/admin/local
├── alembic/versions/0007_users_and_github_login.py   # NOVO
├── app/
│   ├── main.py                         # routers novos; ensure_root_admin no lifespan; middleware sem basic
│   ├── core/
│   │   ├── auth.py                     # REESCRITO: sessão, PAT, Origin, status do usuário
│   │   ├── config.py                   # settings novas obrigatórias; remove as antigas
│   │   ├── current_user.py             # CurrentUser com id/role/is_root; auth_method session|token
│   │   ├── permissions.py              # USERS_MANAGE; regra por role
│   │   ├── crypto.py                   # NOVO: Fernet (encrypt/decrypt, cookie OAuth)
│   │   └── security.py                 # + generate_session_token
│   ├── models/
│   │   ├── user.py                     # NOVO: User
│   │   ├── session.py                  # NOVO: UserSession
│   │   ├── github_authorization.py     # NOVO
│   │   ├── audit_event.py              # NOVO
│   │   ├── enums.py                    # UserRole, UserStatus, AuditEventType
│   │   ├── personal_token.py           # owner_id
│   │   ├── delivery.py / delivery_archive.py   # *_id de autoria
│   ├── schemas/                        # user.py, audit.py, github.py, me.py, auth.py (NOVOS/alterados)
│   ├── services/
│   │   ├── github_client.py            # NOVO: httpx; token exchange, refresh, /user, /user/emails, installations, repos
│   │   ├── github_auth.py              # NOVO: autorização cifrada + refresh com lock
│   │   ├── auth_login.py               # NOVO: fluxo OAuth e casamento de usuário (R5)
│   │   ├── sessions.py                 # NOVO
│   │   ├── users.py                    # NOVO: CRUD, desativação, root
│   │   ├── audit.py                    # NOVO
│   │   ├── repo_access.py              # NOVO: verificação + cache 5 min
│   │   ├── personal_tokens.py          # owner_id
│   │   ├── projects.py                 # verificação no create/update
│   │   └── delivery_archive.py         # grava *_id
│   └── api/v1/
│       ├── auth.py                     # NOVO: login, callback, logout
│       ├── users.py                    # NOVO: users + audit-events
│       ├── github.py                   # NOVO: repositories
│       ├── projects.py                 # repository-access; user no create/update
│       ├── me.py, tokens.py            # novo CurrentUser
└── tests/
    ├── conftest.py                     # settings de teste; client autenticado; login_as; anonymous_client
    ├── test_auth_github.py             # NOVO (respx)
    ├── test_sessions.py                # NOVO
    ├── test_users.py                   # NOVO (inclui auditoria)
    ├── test_github_repos.py            # NOVO (respx)
    ├── test_root_admin.py              # NOVO
    ├── test_migration_0007_data.py     # NOVO
    ├── test_token_auth.py / test_permissions.py / test_hosting.py / test_personal_tokens.py   # ajustados
    └── test_delivery_archive.py / test_projects.py   # autoria e verificação de repo

frontend/
├── vite.config.ts                      # proxy /api e /ws
├── src/services/api.ts                 # baseURL relativa em dev; interceptor 401; APIs novas
├── src/types/api.ts                    # Me, User, AuditEvent, Repository...
├── src/routes/AppRoutes.tsx, paths.ts  # /login, /settings/users, guarda
├── src/pages/LoginPage.tsx, UsersPage.tsx           # NOVOS
├── src/components/auth/                # RequireAuth, UserMenu (NOVOS)
├── src/components/users/               # UsersTable, UserForm, AuditLog (NOVOS)
├── src/components/projects/RepoPicker.tsx           # NOVO; ProjectForm e ProjectSettingsForm usam
├── src/components/layout/ProjectLayout.tsx          # banner de acesso
└── src/components/delivery/...         # "(legado)"

mcp-server/agentic_mcp/                  # sem código novo; testes de get_current_user ajustados ao /me novo
render.yaml, deploy/README.md, README.md # variáveis novas, passo a passo do GitHub App
```

**Structure Decision**: o código segue a divisão atual do backend (`core` para autenticação transversal,
`services` para regras, `api/v1` fino). O cliente GitHub é um serviço isolado para ser simulado com `respx`
nos testes e reaproveitado por login, seletor e verificação.

## Ordem sugerida (para o `/speckit-tasks`)

1. Dependências, settings novas e `crypto.py`; ADR-0009.
2. Modelos + migração 0007 + `test_migration_0007_data.py`; **fixture autenticado no `conftest`** (a suíte
   existente volta a passar só com isso + middleware novo).
3. `sessions`, `CurrentUser`, `permissions`, `AuthMiddleware` reescrito; ajustes de `test_token_auth`,
   `test_permissions`, `test_hosting`, PATs com `owner_id`.
4. `github_client` + `auth_login` + rotas `/auth/*` + `ensure_root_admin` + auditoria (US1, US3).
5. Usuários e auditoria: serviço, API, testes (US2).
6. Frontend: proxy, interceptor, `/login`, guarda, menu (US1); `/settings/users` (US2).
7. `github_auth` (refresh), `/github/repositories`, verificação em projetos, `RepoPicker` (US4).
8. `repository-access` + banner (US5); autoria `(legado)` (FR-033a); `/me` novo no MCP (US6).
9. `render.yaml`, `.env.example`, `deploy/README.md`, README; ADR → `Accepted`; validar o
   [quickstart](quickstart.md) local e na Render.

## Complexity Tracking

Sem violações da constituição a justificar.
