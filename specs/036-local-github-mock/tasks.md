# Tasks: Simulador Local do GitHub para Autenticação e Automação por IA

**Input**: Design documents from `/specs/036-local-github-mock/`

**Prerequisites**: [plan.md](./plan.md), [spec.md](./spec.md), [research.md](./research.md), [data-model.md](./data-model.md), [contracts/mock-github-http.md](./contracts/mock-github-http.md), [contracts/configuration.md](./contracts/configuration.md), [quickstart.md](./quickstart.md)

**Tests**: Incluídos por história de usuário em conformidade com o Princípio V da Constituição (suítes `pytest` cobrindo contratos HTTP, OAuth+PKCE, transições de banco e travas de segurança, além de `mypy` estrito).

**Organization**: Tarefas agrupadas por História de Usuário (`US1`–`US3`, todas `P1`) para permitir implementação incremental e validação independente de cada incremento.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Pode executar em paralelo (arquivos distintos, sem dependência de tarefa incompleta)
- **[Story]**: História de usuário correspondente (`[US1]`, `[US2]`, `[US3]`)
- Todos os caminhos são relativos à raiz do repositório (`backend/`, `frontend/`, `README.md`)

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Preparar a documentação de variáveis de ambiente locais e o proxy de desenvolvimento do Vite para encaminhar `/_mock` ao backend.

- [X] T001 Add commented local development examples for `AGENTIC_MOCK_GITHUB`, `AGENTIC_MOCK_GITHUB_EMAIL`, and `AGENTIC_MOCK_GITHUB_FIXTURE` in `backend/.env.example`
- [X] T002 [P] Add `'/_mock': 'http://localhost:8000'` entry to `server.proxy` so browser OAuth redirects stay on the local origin in `frontend/vite.config.ts`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Configuração central (`Settings`), estruturas base do sub-app ASGI do simulador e roteamento condicional em `github_client.py` que sustentam todas as histórias de usuário.

**⚠️ CRITICAL**: Nenhuma história de usuário deve iniciar antes da conclusão desta fase.

- [X] T003 Create simulator module foundation with `MockRepoFixture`, `MockIssueFixture`, and `MockGitHubFixture` Pydantic schemas, `parse_mock_fixture_file(path)` / dynamic `load_mock_fixture()` (keyed by current settings path and cleared by `reset_mock_state()`), `PendingAuthCode` TTL store, and `get_mock_github_app()` (`FastAPI(openapi_url=None, docs_url=None, redoc_url=None)`) in `backend/app/services/mock_github.py`
- [X] T004 Add `mock_github: bool = False`, `mock_github_email: str | None = None`, and `mock_github_fixture: str | None = None` to `Settings`, with email normalization, strict loopback host check on `public_url` (`localhost`, `127.0.0.1`, `::1`), and eager fixture validation via lazy local import of `parse_mock_fixture_file` inside `@model_validator` (avoiding circular imports) when `mock_github=True` in `backend/app/core/config.py`
- [X] T005 Update `authorize_url()` to return `{settings.public_url}/_mock/github/login/oauth/authorize?{query}` when `settings.mock_github` is `True`, and update `GitHubClient._oauth()` and `GitHubClient._get()` to use `httpx.ASGITransport(app=get_mock_github_app())` with `base_url="http://mock-github.local"` when `settings.mock_github` is `True` in `backend/app/services/github_client.py`

**Checkpoint**: Fundação pronta — `Settings` validada, esqueleto ASGI do simulador criado e `GitHubClient` preparado para alternar entre o GitHub oficial e o transporte em memória.

---

## Phase 3: User Story 1 - Autenticar ferramentas de IA localmente em um clique sem depender do GitHub externo (Priority: P1) 🎯 MVP

**Goal**: Permitir que uma ferramenta de IA abra o aplicativo local, acione "Entrar com GitHub" em `/login` e conclua todo o fluxo OAuth + PKCE em 1 clique contra `/_mock/github`, entrando autenticada como o administrador raiz (ou `AGENTIC_MOCK_GITHUB_EMAIL`) com sessão real `agd_session` e preservação de `user.github_id > 0` existente.

**Independent Test**: Com `AGENTIC_MOCK_GITHUB=true` e `AGENTIC_PUBLIC_URL=http://localhost:5173`, iniciar `GET /api/v1/auth/github/login` seguindo redirecionamentos (`follow_redirects=True`) em sessão anônima, confirmar que `GET /api/v1/me` retorna `200` com o usuário esperado, confirmar preservação de `github_id` já vinculado e confirmar encerramento de sessão via `POST /api/v1/auth/logout`.

### Tests for User Story 1 ⚠️

> **NOTE: Escreva estes testes PRIMEIRO e confirme que falham antes da implementação de `T007`–`T008`.**

- [X] T006 [US1] Create test suite (using `TestClient(create_app(), base_url="http://localhost:5173")` and `AGENTIC_MOCK_GITHUB=true`) covering 1-click auto-redirect OAuth login as root admin, S256 PKCE verification and reused/invalid code refusal, login as custom `AGENTIC_MOCK_GITHUB_EMAIL` member, reuse of existing `user.github_id > 0` preserving owned Runners/tokens, refusals for `DISABLED` and unregistered emails, and normal logout in `backend/tests/test_mock_github.py`

### Implementation for User Story 1

- [X] T007 [US1] Implement `GET /login/oauth/authorize` (validating `redirect_uri` and `state`, issuing single-use `gho_mock_code_*` with PKCE challenge, and returning `302 Found`), `POST /login/oauth/access_token` (authorization code exchange with S256 PKCE validation), non-empty `Authorization: Bearer <token>` check (`401` only when missing/empty so pre-existing real `ghu_*` authorizations keep working), `GET /user`, and `GET /user/emails` (resolving root admin or `mock_github_email` from Postgres, reusing `github_id > 0`, deriving deterministic `github_id` in `[-2_000_000_000, -1]` for unlinked users, or returning disjoint `-2_000_000_001` for unknown email) in `backend/app/services/mock_github.py`
- [X] T008 [US1] Mount `get_mock_github_app()` at `/_mock/github` (before `SpaStaticFiles`) when `settings.mock_github` is `True` in `backend/app/main.py`

**Checkpoint**: User Story 1 funcional e testável de forma independente — MVP de login local em 1 clique para ferramentas de IA concluído.

---

## Phase 4: User Story 2 - Operar tarefas, projetos, repositórios e issues localmente pelo fluxo real da plataforma (Priority: P1)

**Goal**: Garantir que, após o login simulado, 100% das operações que consultam a API do GitHub (despacho de cards/Discover/Épicos via `repo_access`, `RepoPicker` na criação de projetos, refresh automático de autorização expirada e telas de labels/issues do GitHub) funcionem offline a partir dos `Project`s cadastrados no banco e do arquivo opcional `AGENTIC_MOCK_GITHUB_FIXTURE`.

**Independent Test**: Autenticar via simulador sem tráfego externo, validar `require_dispatch_access` e `POST /api/v1/projects` (URLs HTTPS e SSH), listar `GET /api/v1/github/repositories` vendo os repositórios derivados dos projetos locais, forçar expiração de `access_expires_at` confirmando refresh transparente, e consultar labels/issues de um projeto com e sem `AGENTIC_MOCK_GITHUB_FIXTURE`.

### Tests for User Story 2 ⚠️

- [X] T009 [US2] Add integration tests covering `repo_access` approval (`require_dispatch_access`, `GET /api/v1/projects/{id}/repository-access`, `POST /api/v1/projects`, including pre-existing `ghu_*`/`ghr_*` tokens in `GitHubAuthorization`), `GET /api/v1/github/repositories` derived from DB projects (HTTPS and SSH `.git` URLs), transparent `refresh_token` rotation on expired `GitHubAuthorization`, empty defaults for project labels/issues, and `AGENTIC_MOCK_GITHUB_FIXTURE` merging, search filtering (`in:title`, `label:`), ordering, and pagination in `backend/tests/test_mock_github.py`

### Implementation for User Story 2

- [X] T010 [US2] Implement `grant_type=refresh_token` handling (accepting any non-empty `refresh_token`) in `POST /login/oauth/access_token` and implement `GET /user/installations`, `GET /user/installations/{installation_id}/repositories`, `GET /repos/{owner}/{repo}`, `GET /repos/{owner}/{repo}/labels`, and `GET /search/issues` (deriving canonical repositories from `Project` rows via `parse_repo_url`, merging `MockGitHubFixture`, and filtering/sorting/paginating issues per `github_issues.build_query`) in `backend/app/services/mock_github.py`

**Checkpoint**: User Stories 1 e 2 funcionais — ferramentas de IA entram em 1 clique e operam todos os fluxos agênticos, projetos e telas de issues totalmente offline.

---

## Phase 5: User Story 3 - Bloquear ativação fora de ambiente local e preservar integridade de contas ao alternar modos (Priority: P1)

**Goal**: Garantir bloqueio imediato no startup caso `AGENTIC_MOCK_GITHUB=true` seja usado com `AGENTIC_PUBLIC_URL` não-loopback ou fixture inválido, inexistência de rotas `/_mock/github/*` quando desligado, redação de logs OAuth, e limpeza automática de vínculos temporários (`github_id < 0`) ao reiniciar com `AGENTIC_MOCK_GITHUB=false` para não bloquear login futuro com o GitHub oficial nem desconectar Runners locais.

**Independent Test**: Validar `ValidationError` ao instanciar `Settings` com `AGENTIC_MOCK_GITHUB=true` e `AGENTIC_PUBLIC_URL=https://app.onrender.com` (ou IP de rede / fixture ausente); confirmar que `/_mock/github/login/oauth/authorize` não está montado quando `mock_github=False`; executar login simulado em usuário `PENDING` (`github_id < 0`), reiniciar app com `mock_github=False` e concluir login via `respx` simulando o GitHub real sem erro `github_account_mismatch` mantendo tokens de Runner ativos.

### Tests for User Story 3 ⚠️

- [X] T011 [US3] Add tests verifying `Settings` startup rejection on non-loopback `AGENTIC_PUBLIC_URL` (`https://app.onrender.com`, `http://192.168.1.10:5173`, `http://0.0.0.0:8000`, `http://testserver`), invalid/missing `AGENTIC_MOCK_GITHUB_FIXTURE`, and missing mandatory settings (`FR-004`, e.g. `AGENTIC_GITHUB_CLIENT_ID` still required when `mock_github=True`), plus absence of `/_mock/github/*` routes when `mock_github=False`, startup `WARNING` log and `RedactOAuthCallback` redaction of `/_mock/github/login/oauth/authorize?`, and clean `Mock → Real GitHub` transition keeping `status=ACTIVE` and Runner tokens valid in `backend/tests/test_mock_github.py`

### Implementation for User Story 3

- [X] T012 [US3] Implement `clear_mock_github_links(session_factory)` deleting mock `GitHubAuthorization` rows and resetting `User.github_id = None` for users with `User.github_id < 0` (preserving `User.status == UserStatus.ACTIVE`) in `backend/app/services/mock_github.py`
- [X] T013 [US3] Call `clear_mock_github_links(db.session)` inside `_control_plane()` when `not get_settings().mock_github`, emit startup `logger.warning(...)` in `create_app()` when `settings.mock_github` is `True`, and extend `RedactOAuthCallback` to redact `/_mock/github/login/oauth/authorize?` query strings in `backend/app/main.py`

**Checkpoint**: Todas as histórias (`US1`–`US3`) completas e testadas — segurança de loopback e reversibilidade `Mock ↔ GitHub Real` garantidas.

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: Documentação de uso local para desenvolvedores/agentes de IA e validação completa de tipagem, testes e grafo de conhecimento do repositório.

- [X] T014 [P] Document `AGENTIC_MOCK_GITHUB` setup and usage for local AI/browser automation in the local development section of `README.md`
- [X] T015 Execute full backend and frontend verification (`uv run pytest`, `uv run mypy app tests` in `backend/`, `pnpm test -- --run` in `frontend/`, and `graphify update .`) against the scenarios in `specs/036-local-github-mock/quickstart.md`

---

## Dependencies & Execution Order

### Phase Dependencies

- **Phase 1 — Setup (`T001`–`T002`)**: Sem dependências; pode iniciar imediatamente.
- **Phase 2 — Foundational (`T003`–`T005`)**: Depende de entendimento da configuração; **BLOQUEIA** todas as histórias de usuário (`T004` depende de `T003`; `T005` depende de `T003` e `T004`).
- **Phase 3 — User Story 1 (`T006`–`T008`, P1 MVP)**: Depende da Phase 2 (`T003`–`T005`).
- **Phase 4 — User Story 2 (`T009`–`T010`, P1)**: Depende da Phase 2 e compartilha `backend/app/services/mock_github.py` e `backend/tests/test_mock_github.py` com `US1` (execução recomendada sequencial logo após `US1`).
- **Phase 5 — User Story 3 (`T011`–`T013`, P1)**: Depende de `US1` para o teste completo de transição `Mock → GitHub Real` (`T011`–`T013`).
- **Phase 6 — Polish (`T014`–`T015`)**: `T014` pode rodar em paralelo com as fases anteriores; `T015` depende de `T001`–`T014`.

### User Story Dependencies

```text
Phase 1 (T001, T002 [P])
   │
   ▼
Phase 2: Foundational (T003 → T004 → T005)
   │
   ├──► Phase 3: US1 - Login em 1 clique (T006 → T007 → T008) 🎯 MVP
   │       │
   │       ├──► Phase 4: US2 - Repos, Dispatch, Refresh & Issues (T009 → T010)
   │       │
   │       └──► Phase 5: US3 - Trava Loopback & Reversão Mock↔Real (T011 → T012 → T013)
   │
   └──► Phase 6: Polish & Validação (T014 [P], seguido de T015 ao final)
```

### Parallel Opportunities

- **Setup**: `T001` (`backend/.env.example`), `T002` (`frontend/vite.config.ts`) e `T014` (`README.md`) tocam arquivos independentes e podem rodar em paralelo.
- **Foundational**: `T003` (`mock_github.py` schemas/parser/app skeleton) precede `T004` (`config.py` com import tardio no validador, zero import circular); em seguida `T005` (`github_client.py`).
- **User Stories**: como a arquitetura concentra deliberadamente toda a lógica do simulador em `backend/app/services/mock_github.py` e os testes em `backend/tests/test_mock_github.py` para minimizar intervenção no restante do código, recomenda-se execução sequencial `US1 → US2 → US3` dentro do backend para evitar conflitos de edição no mesmo arquivo.

---

## Parallel Example: Setup & Documentation

```bash
# Tarefas em arquivos independentes que podem ser disparadas simultaneamente:
Task T001: "Add commented local development examples for AGENTIC_MOCK_GITHUB* in backend/.env.example"
Task T002: "Add '/_mock': 'http://localhost:8000' entry to server.proxy in frontend/vite.config.ts"
Task T014: "Document AGENTIC_MOCK_GITHUB setup and usage in README.md"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Concluir **Phase 1: Setup** (`T001`–`T002`).
2. Concluir **Phase 2: Foundational** (`T003`–`T005`).
3. Concluir **Phase 3: User Story 1** (`T006`–`T008`).
4. **PARAR e VALIDAR**: executar `pytest tests/test_mock_github.py` confirmando login OAuth+PKCE em 1 clique sem GitHub externo.

### Incremental Delivery

1. **Setup + Foundational** → configuração validada e transporte ASGI pronto.
2. **+ User Story 1 (`T006`–`T008`)** → ferramentas de IA já entram autenticadas no app em 1 clique (MVP).
3. **+ User Story 2 (`T009`–`T010`)** → despacho de agentes, `RepoPicker`, refresh de token e telas de issues funcionam 100% offline.
4. **+ User Story 3 (`T011`–`T013`)** → blindagem contra ativação fora de loopback, redação de logs e reversão limpa `Mock → GitHub Real`.
5. **+ Polish (`T014`–`T015`)** → documentação atualizada, suíte completa (`pytest`, `mypy`, `vitest`) e `graphify update .` limpos.
