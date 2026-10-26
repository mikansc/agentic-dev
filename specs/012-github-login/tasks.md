---

description: "Lista de tarefas da feature 012 — Login via GitHub"
---

# Tasks: Login via GitHub

**Input**: Documentos de design em `/specs/012-github-login/`

**Prerequisites**: plan.md, spec.md, research.md (R1–R12), data-model.md, contracts/ (auth-api, users-api,
github-repos-api, ui), quickstart.md, adr-0009-github-login.md

**Tests**: INCLUÍDOS. O Princípio V da constituição exige suíte pytest para todo endpoint e protocolo novo.
Escreva cada teste antes da implementação e confirme que ele falha.

**Organization**: tarefas agrupadas por história de usuário da spec (US1–US6), em ordem de prioridade
(P1: US1, US2, US3; P2: US4, US6; P3: US5).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: pode rodar em paralelo (arquivos diferentes, sem dependência de tarefa incompleta)
- **[Story]**: história à qual a tarefa pertence
- Caminhos relativos à raiz do repositório: `backend/`, `frontend/`, `mcp-server/`, `deploy/`

### Convenções

- Erros de domínio: subclasses de `DomainError` em `backend/app/services/errors.py` (formato
  `{"detail", "code", ...extra}`); reaproveite `ConflictError`, `NotFoundError`, `PermissionDeniedError`.
- Datas: `utcnow()` de `backend/app/models/mixins.py`. Hash de segredos: `hash_token` de
  `backend/app/core/security.py`.
- GitHub simulado com `respx` (`respx.mock(base_url=...)`) para `https://github.com` e
  `https://api.github.com`. Nunca acessar a rede nos testes.
- Mensagens e textos de interface em português; código, identificadores e docstrings em inglês, como no resto
  do repo.

---

## Phase 1: Setup (infraestrutura compartilhada)

**Purpose**: dependências, settings e criptografia.

- [X] T001 Em `backend/pyproject.toml`: adicionar `cryptography>=43` e `httpx>=0.27` a `dependencies`, e `respx>=0.21` ao grupo `dev`; rodar `uv lock` e `uv sync` em `backend/` (atualiza `backend/uv.lock`)
- [X] T002 Em `backend/app/core/config.py`: remover `basic_auth_user`, `basic_auth_password`, `admin_users`, `local_username`; adicionar campos **obrigatórios** (sem default) `public_url: str`, `root_admin_email: str`, `github_client_id: str`, `github_client_secret: str`, `github_app_slug: str`, `token_encryption_key: str`; validators: `public_url` sem barra final e com esquema http/https, `root_admin_email` normalizado (`strip().lower()`), `token_encryption_key` aceito por `cryptography.fernet.Fernet(key)` (erro claro senão); propriedades derivadas `public_origin` (esquema+host+porta), `cookie_secure` (`public_url` começa com `https`), `allowed_origins` (`{public_origin} ∪ cors_origins`) e `github_redirect_uri` (`f"{public_url}/api/v1/auth/github/callback"`) (research R9)
- [X] T003 [P] Criar `backend/app/core/crypto.py` com `encrypt(text: str) -> str`, `decrypt(token: str, ttl: int | None = None) -> str` (levanta `InvalidToken` em adulteração/expiração) usando `Fernet(get_settings().token_encryption_key)` (research R3, R6)
- [X] T004 [P] Em `backend/app/core/security.py`: adicionar `generate_session_token() -> tuple[str, str]` (plaintext `secrets.token_urlsafe(32)`, hash SHA-256) e `generate_pkce_pair() -> tuple[str, str]` (verifier `secrets.token_urlsafe(64)`, challenge `base64url(sha256(verifier))` sem padding) (R1, R2)
- [X] T005 [P] Atualizar `backend/.env.example`: remover as linhas de basic auth; documentar `AGENTIC_PUBLIC_URL=http://localhost:5173`, `AGENTIC_ROOT_ADMIN_EMAIL`, `AGENTIC_GITHUB_CLIENT_ID`, `AGENTIC_GITHUB_CLIENT_SECRET`, `AGENTIC_GITHUB_APP_SLUG`, `AGENTIC_TOKEN_ENCRYPTION_KEY` (com o comando de geração do quickstart) e trocar `AGENTIC_CORS_ORIGINS` para `[]` com comentário de que o Vite faz proxy em dev
- [X] T006 [P] Em `frontend/vite.config.ts`: `server.proxy` para `/api` → `http://localhost:8000` e `/ws` → `ws://localhost:8000` (`ws: true`); em `frontend/src/services/api.ts`, `API_BASE_URL` passa a ser `import.meta.env.VITE_API_URL || window.location.origin` (sem o caso especial de `DEV`) (R10)

---

## Phase 2: Foundational (pré-requisitos bloqueantes)

**Purpose**: modelos e migração, sessão, identidade, permissões, auditoria, middleware novo e a suíte existente
de volta ao verde. Nenhuma história começa antes do fim desta fase.

### Testes (escrever primeiro)

- [X] T007 Reescrever `backend/tests/conftest.py`: no topo (antes de importar `app.main`) definir via `os.environ.setdefault` as settings obrigatórias de teste (`AGENTIC_PUBLIC_URL=http://testserver`, `AGENTIC_ROOT_ADMIN_EMAIL=root@example.com`, client id/secret/slug fictícios, chave Fernet fixa gerada uma vez e colada como constante); remover o save/restore de `admin_users`/`local_username`; adicionar helpers `make_user(email=…, role="admin", status="active", github_id=…, github_login=…, is_root=False) -> User` e `make_session(user_id) -> str` (plaintext) usando `run_db`; o fixture `client` cria um admin ativo (`github_login="admin"`), uma sessão, e configura `test_client.cookies.set("agd_session", …)` e `test_client.headers["Origin"] = "http://testserver"`; novos fixtures `anonymous_client` (mesmo app, sem cookie) e `login_as(role=…, status=…) -> TestClient` (cliente novo com outro usuário); mover `issue(owner_id, scope)` e `bearer(token)` de `test_token_auth.py` para cá; extrair as env vars de teste para `backend/tests/settings_env.py` (reaproveitado pelo `mcp-server`, T063a); o admin e a sessão são criados **antes** de abrir o `TestClient` (ver T051) (R12)
- [X] T008 [P] Criar `backend/tests/test_migration_0007_data.py` no padrão de `test_migration_0004_data.py`: com dados na revisão 0006 (um PAT com `owner_username="admin"`, uma entrega arquivada com `archived_by="admin"`, um `delivery_archive_events.actor` e uma `delivery_deletions.deleted_by`), `upgrade` para 0007 → tabela de PATs vazia e com coluna `owner_id`; textos de autoria preservados com `*_id` nulo; tabelas `users`, `sessions`, `github_authorizations`, `audit_events` existem; `downgrade` volta sem erro
- [X] T009 [P] Criar `backend/tests/test_sessions.py`: requisição com cookie válido → 200 e `request` autenticado como o dono; cookie inexistente/expirado (`expires_at` no passado via `run_db`) → 401 `unauthenticated` e `Set-Cookie` que apaga `agd_session`; usuário `disabled` com sessão → 401; `last_seen_at`/`expires_at` só regravados após 60 s (manipular `last_seen_at` no banco); com sessão, `POST` sem `Origin` → 403 `origin_not_allowed`; `Origin: https://evil.example` → 403; `Origin: http://testserver` → passa; `GET` sem `Origin` → passa; Bearer PAT sem `Origin` em `POST` → passa; `/ws/clients` sem cookie ou com `Origin` estranho → handshake recusado; `/ws/runners` e `/health` continuam livres; sem credencial em `/api/v1/projects` → 401 JSON **sem** `WWW-Authenticate: Basic`; com `last_seen_at` de 2 min atrás, um GET responde com `Set-Cookie` de `agd_session` e `Max-Age=1209600`, e com `last_seen_at` de 10 s atrás não há `Set-Cookie` (contracts/auth-api.md)
- [X] T010 [P] Atualizar `backend/tests/test_token_auth.py`: remover os casos de basic auth e modo local e o fixture `secured`; usar `issue(owner_id=…)`; adicionar: PAT de usuário `disabled` → 401; `/api/v1/tokens*` com Bearer continua 401; `GET /api/v1/me` com PAT → `auth_method == "token"` e `id` do dono
- [X] T011 [P] Atualizar `backend/tests/test_permissions.py`: admin tem `delivery.delete`, `settings.manage`, `users.manage`; membro não tem nenhuma; `/me` de membro → `permissions == []`, `is_admin` falso; rotas protegidas existentes (excluir entrega, configurações globais) → 403 para membro via `login_as(role="member")`
- [X] T012 [P] Atualizar `backend/tests/test_hosting.py`: o fixture `secured` deixa de usar basic auth; o SPA (`/`, `/projects/x/board`, `/login`, `/assets/app.js`) é servido **sem** credencial; `/api/v1/projects` sem credencial → 401 JSON; prefixos reservados continuam 404 sem virar `index.html`
- [X] T013 [P] Atualizar `backend/tests/test_mcp_http.py` e `backend/tests/test_personal_tokens.py` para `issue(owner_id=…)` e para comparar a identidade por `github_login`/`id` em vez de `owner`

### Implementação

- [X] T014 [P] Em `backend/app/models/enums.py`: `UserRole` (`admin`, `member`), `UserStatus` (`pending`, `active`, `disabled`), `AuditEventType` (`login`, `login_refused`, `logout`, `account_linked`, `user_created`, `email_changed`, `role_changed`, `user_disabled`, `user_reactivated`, `root_created`) como `StrEnum`, no padrão de `TokenScope`
- [X] T015 [P] Criar `backend/app/models/user.py` (`User`, tabela `users`) com os campos de data-model.md; índice único parcial em `is_root` (`postgresql_where=is_root.is_(True)`, `sqlite_where` idem); `invited_by_id` FK `users.id`
- [X] T016 [P] Criar `backend/app/models/session.py` (`UserSession`, tabela `sessions`): `user_id` FK `users.id` `ondelete="CASCADE"` indexado, `token_hash` único, `created_at`, `last_seen_at`, `expires_at`, `user_agent`
- [X] T017 [P] Criar `backend/app/models/github_authorization.py` (`GitHubAuthorization`, tabela `github_authorizations`): PK/FK `user_id` `ondelete="CASCADE"`, `access_token_enc`, `access_expires_at`, `refresh_token_enc`, `refresh_expires_at`, `updated_at`
- [X] T018 [P] Criar `backend/app/models/audit_event.py` (`AuditEvent`, tabela `audit_events`): `created_at` indexado, `type` (`str_enum(AuditEventType)`), `actor_id`/`target_id` FK `users.id` nulas, `github_login`, `reason`, `details` JSON (default `{}`)
- [X] T019 Alterar modelos existentes: `backend/app/models/personal_token.py` troca `owner_username` por `owner_id` (UUID FK `users.id`, não nulo, indexado; atualizar a docstring); `backend/app/models/delivery.py` ganha `archived_by_id`; `backend/app/models/delivery_archive.py` ganha `actor_id` (em `DeliveryArchiveEvent`) e `deleted_by_id` (em `DeliveryDeletion`), todos UUID nulos FK `users.id`; exportar os modelos novos em `backend/app/models/__init__.py` (depende de T014–T018)
- [X] T020 Criar `backend/alembic/versions/0007_users_and_github_login.py` (`down_revision` = 0006): criar as 4 tabelas e índices; `DELETE FROM personal_access_tokens`; trocar `owner_username` por `owner_id`; adicionar as 3 colunas `*_id`; `downgrade` reverte (PATs voltam vazios com `owner_username`). Usar `batch_alter_table` para compatibilidade com SQLite (depende de T019; faz T008 passar)
- [X] T021 [P] Criar `backend/app/services/audit.py`: `record(session, type, *, actor_id=None, target_id=None, github_login=None, reason=None, details=None) -> None` (só `session.add`, sem commit) e `list_events(session, *, limit, offset, user_id=None) -> tuple[list[AuditEvent], int | None]` ordenado por `created_at desc`
- [X] T022 [P] Criar `backend/app/services/sessions.py`: `create(session, user_id, user_agent) -> str` (grava hash, `expires_at = now + 14d`, apaga sessões expiradas do mesmo usuário), `authenticate(session, raw) -> tuple[UserSession, User] | None` (join com `users`; inválida se expirada ou `user.status != active`), `touch(session, row) -> bool` (regrava `last_seen_at`/`expires_at` só se passou ≥ 60 s; devolve `True` quando regravou), `delete(session, raw)`, `delete_all_for(session, user_id)`; constantes `SESSION_COOKIE = "agd_session"`, `SESSION_TTL = timedelta(days=14)` (R2)
- [X] T023 Reescrever `backend/app/core/current_user.py`: `AuthMethod = Literal["session", "token"]`; `CurrentUser(id: uuid.UUID, github_login: str, name: str | None, email: str, avatar_url: str | None, role: UserRole, is_root: bool, auth_method: AuthMethod, token_scope: TokenScopeName | None = None)` com propriedade `username` (= `github_login`); `current_user(request)` lê `request.state.user` (preenchido pelo middleware) e levanta `UnauthenticatedError` (nova em `services/errors.py`, 401 `unauthenticated`) se ausente (depende de T014)
- [X] T024 Reescrever `backend/app/core/permissions.py`: `Permission.USERS_MANAGE = "users.manage"`; `is_admin(user) = user.role == UserRole.ADMIN`; `permissions_for` mantém a regra "admin tem todas" (depende de T023)
- [X] T025 Reescrever `backend/app/core/auth.py` conforme a tabela de research R4 e contracts/auth-api.md: remover basic auth e modo local; `AuthMiddleware(app, *, mcp_enabled, allowed_origins)`; caminhos livres: `/health`, `/ws/runners`, `/api/v1/auth/*` e tudo fora de `/api/`, `/ws/` e `/mcp`; `/mcp*` inalterado (só Bearer); Bearer em `/api/v1/*` exceto `/api/v1/tokens*`: `personal_tokens.authenticate` + checagem de `user.status == active`; cookie `agd_session`: `sessions.authenticate` + `touch`; com sessão e método fora de `READ_METHODS`, exigir `Origin` em `allowed_origins` senão 403 `origin_not_allowed`; `/ws/clients` exige sessão e `Origin` permitido (senão `websocket.close` 1008); sessão inválida → 401 JSON com `Set-Cookie` apagando o cookie; preencher `scope["state"]["user"]` com o `CurrentUser`; quando `sessions.touch` devolver `True`, envolver `send` para anexar em `http.response.start` um `Set-Cookie` de `agd_session` com o mesmo valor, `Max-Age=1209600` e os mesmos atributos do login (FR-015); atualizar a docstring do módulo (depende de T022, T023)
- [X] T026 Atualizar `backend/app/services/personal_tokens.py` e `backend/app/api/v1/tokens.py` para `owner_id: uuid.UUID` (listar, emitir, revogar por `user.id`); adicionar `revoke_all_for(session, user_id)` (marca `revoked_at` nos ativos) e fazer `authenticate` devolver também o `User` dono (join) (depende de T019)
- [X] T027 Atualizar `backend/app/services/delivery_archive.py` para gravar `archived_by=user.github_login` + `archived_by_id=user.id`, `actor`+`actor_id`, `deleted_by`+`deleted_by_id`; nos schemas `backend/app/schemas/delivery.py` e `backend/app/schemas/delivery_report.py`, expor também `archived_by_legacy: bool` / `actor_legacy: bool` (`True` quando o `*_id` é nulo) (R11, FR-033a)
- [X] T028 Atualizar `backend/app/schemas/me.py` e `backend/app/api/v1/me.py` para o formato de contracts/auth-api.md (`id`, `username`, `github_login`, `name`, `email`, `avatar_url`, `role`, `is_root`, `is_admin`, `permissions`, `auth_method`, `token_scope`) (depende de T024)
- [X] T029 Em `backend/app/main.py`: instalar `AuthMiddleware(mcp_enabled=…, allowed_origins=settings.allowed_origins)`; remover parâmetros de basic auth; logar aviso no startup se `AGENTIC_BASIC_AUTH_USER`, `AGENTIC_BASIC_AUTH_PASSWORD`, `AGENTIC_ADMIN_USERS` ou `AGENTIC_LOCAL_USERNAME` estiverem em `os.environ` (R9) (depende de T025)
- [X] T030 Rodar `uv run pytest` e `uv run mypy app` em `backend/`; corrigir os testes existentes que ainda dependem de `username`/`local` (`test_delivery_archive.py`, `test_migrations.py` e outros apontados pelo grep `username` em `backend/tests`) até a suíte voltar ao verde

**Checkpoint**: autenticação por sessão/PAT funcionando com usuários criados no banco; suíte verde.

---

## Phase 3: User Story 1 — Entrar com a conta do GitHub (Priority: P1) 🎯 MVP

**Goal**: pessoa pré-cadastrada entra com o GitHub, fica 14 dias logada, sai; recusas com mensagens claras.

**Independent Test**: com um usuário pendente criado no banco e o GitHub simulado, completar login → sessão
criada, status `active`, auditoria `account_linked` + `login`; no navegador, cenários 3–5 e 8 do quickstart.

### Testes

- [X] T031 [P] [US1] Criar `backend/tests/test_auth_github.py` (respx), cobrindo contracts/auth-api.md: `GET /api/v1/auth/github/login?next=/projects/x` → 302 para `github.com/login/oauth/authorize` com `client_id`, `redirect_uri`, `state`, `code_challenge`, `code_challenge_method=S256` e cookie `agd_oauth`; `next` inválido (`//evil`, `https://evil`) vira `/`; callback feliz (token exchange recebe `code_verifier` correto; `/user` e `/user/emails` simulados) → 302 para `next`, `agd_session` definido, usuário `active` com `github_id`/`github_login`/`name`/`avatar_url`, auditoria `account_linked` e `login`; segundo login com email trocado no GitHub casa por `github_id`; email cadastrado só como não verificado → `email_not_authorized`; nenhum cadastro → `email_not_authorized` e nenhum usuário criado; usuário `disabled` → `user_disabled`; email de usuário já vinculado a outro `github_id` → `github_account_mismatch`; dois pendentes casando → `multiple_matches` e nenhum vínculo; `state` diferente, cookie ausente ou expirado → `state_invalid`; `error=access_denied` → `cancelled`; GitHub 500 no token exchange → `github_error`; toda recusa gera `login_refused` com `github_login` e `reason`; `agd_oauth` sempre apagado; `POST /api/v1/auth/logout` apaga a sessão (próxima chamada 401) e registra `logout`; comparação de email ignora maiúsculas e espaços

### Implementação

- [X] T032 [P] [US1] Criar `backend/app/services/github_client.py`: classe `GitHubClient` com `httpx.AsyncClient` (timeout 10 s, `Accept: application/vnd.github+json`, `X-GitHub-Api-Version: 2022-11-28`); métodos `exchange_code(code, code_verifier) -> GitHubTokens` e `get_user(token) -> GitHubUser` e `get_emails(token) -> list[GitHubEmail]`; dataclasses `GitHubTokens(access_token, access_expires_at, refresh_token, refresh_expires_at)`, `GitHubUser(id, login, name, avatar_url)`, `GitHubEmail(email, verified, primary)`; exceção `GitHubUnavailableError` para rede/5xx/429 e `GitHubAuthError` para `error` no corpo da troca de token; função de fábrica `get_github_client()` substituível nos testes; nunca logar tokens (R1)
- [X] T033 [P] [US1] Criar `backend/app/services/github_auth.py` (parte 1): `save(session, user_id, tokens)` (upsert cifrando com `crypto.encrypt`) e `delete(session, user_id)` (R6)
- [X] T034 [US1] Criar `backend/app/services/auth_login.py`: `start(next_path) -> tuple[str, str]` (URL de autorização e valor cifrado do cookie com `{state, verifier, next}`), `sanitize_next(value) -> str`, `async complete(session, *, code, state, cookie, user_agent) -> LoginResult` implementando o casamento de research R5 (vínculo com `UPDATE … WHERE status='pending' AND github_id IS NULL`), atualizando perfil e `last_login_at`, gravando a autorização (T033), criando a sessão (T022) e os eventos de auditoria (T021); recusas como `LoginRefused(reason, github_login)` (depende de T032, T033)
- [X] T035 [US1] Criar `backend/app/api/v1/auth.py` (`/auth/github/login`, `/auth/github/callback`, `/auth/logout`) conforme contracts/auth-api.md: cookies `agd_oauth` (`Path=/api/v1/auth/github`, `Max-Age=600`, `HttpOnly`, `SameSite=Lax`, `Secure=settings.cookie_secure`) e `agd_session` (`Path=/`, `Max-Age` 14 d); callback sempre apaga `agd_oauth` e redireciona para `next` ou `/login?error=<reason>`; logout idempotente (204) com auditoria `logout`; registrar o router em `backend/app/main.py` (depende de T034)
- [X] T036 [P] [US1] Em `frontend/src/types/api.ts`, atualizar `Me` para o formato novo; em `frontend/src/services/api.ts`, adicionar `api.logout()` e um interceptor de resposta: 401 fora de `/me` → `window.location.assign('/login?next=' + encodeURIComponent(location.pathname + location.search))` (sem loop quando já em `/login`)
- [X] T037 [P] [US1] Criar `frontend/src/pages/LoginPage.tsx` (+ `LoginPage.test.tsx`) conforme contracts/ui.md: nome da instância (`useAppSettings`), botão "Entrar com GitHub" que navega para `/api/v1/auth/github/login?next=<next>`, mensagem por `?error=` (tabela de ui.md); com `/me` ok, redireciona para `next` ou `/`; Styled Components
- [X] T038 [US1] Criar `frontend/src/components/auth/RequireAuth.tsx` (+ teste): consulta `/me`; carregando → nada; 401 → `<Navigate to={'/login?next=…'} replace />`; em `frontend/src/routes/AppRoutes.tsx`, rota `login` fora do `AppShell` e o `AppShell` envolvido por `RequireAuth`; adicionar `loginPath` em `frontend/src/routes/paths.ts`; ajustar `AppRoutes.test.tsx` (depende de T036, T037)
- [X] T039 [P] [US1] Criar `frontend/src/components/auth/UserMenu.tsx` (+ teste): avatar + `github_login`, itens "Tokens de acesso" (`/tokens`), "Usuários" (`/settings/users`, só com `users.manage`) e "Sair" (`api.logout()` → limpar cache do react-query → `/login`); usar no `frontend/src/components/layout/Navbar.tsx` e ajustar `Navbar.test.tsx`
- [X] T040 [US1] Atualizar `frontend/src/test/utils.tsx` (mock de `/me` no formato novo) e `frontend/src/hooks/useCurrentUsername.ts` (continua usando `username`); rodar `npm test` e `npm run typecheck` em `frontend/` até verde

**Checkpoint**: login, sessão, logout e mensagens de recusa funcionando ponta a ponta.

---

## Phase 4: User Story 2 — Administrador gerencia quem tem acesso (Priority: P1)

**Goal**: admin cadastra por email, corrige email de pendente, muda papel, desativa/reativa, vê auditoria.

**Independent Test**: cenários 6, 7, 9, 11 e 12 do quickstart; suíte `test_users.py`.

### Testes

- [X] T041 [P] [US2] Criar `backend/tests/test_users.py` cobrindo contracts/users-api.md: `POST /users` → 201 `pending` + `user_created` com `actor_id`; email duplicado (caixa diferente) → 409 `field: email`; `PATCH` de email em pendente → 200 + `email_changed` com `details.from/to`; em ativo → 409 `email_locked`; `PATCH role` → 200 + `role_changed`; `role` do root → 409 `root_protected`; `deactivate` → `disabled`, sessões apagadas (cliente do usuário passa a 401), PATs com `revoked_at`, `github_authorizations` apagada, evento `user_disabled`; desativar root → `root_protected`; desativar a si mesmo → `self_deactivation`; `reactivate` → `active` se vinculado, `pending` se não; PAT revogado continua revogado; membro em qualquer rota → 403 `permission: users.manage`; PAT `read` de admin pode `GET /users` e não pode `POST`; `GET /users` com `limit`/`offset`; `GET /audit-events` paginado, desc, filtro `user_id` (ator ou alvo)

### Implementação

- [X] T042 [P] [US2] Criar `backend/app/schemas/user.py` (`UserRead` com `invited_by` resumido, `UserCreate` com `EmailStr`-like validação simples + normalização, `UserUpdate` parcial com `extra="forbid"`) e `backend/app/schemas/audit.py` (`AuditEventRead` com `actor`/`target` resumidos, `AuditEventPage{items, next_offset}`)
- [X] T043 [US2] Criar `backend/app/services/users.py`: `list_users`, `create_user`, `update_user` (regras de email só em pendente e root protegido), `deactivate` (na mesma transação: `sessions.delete_all_for`, `personal_tokens.revoke_all_for`, `github_auth.delete`, auditoria), `reactivate`; novos erros em `backend/app/services/errors.py`: `email_locked`, `root_protected`, `self_deactivation` (409) (depende de T042)
- [X] T044 [US2] Criar `backend/app/api/v1/users.py` com as rotas de contracts/users-api.md, todas com `Depends(require(Permission.USERS_MANAGE))`, `GET /users` paginado por `limit`/`offset`, mais `GET /audit-events`; registrar em `backend/app/main.py` (depende de T043)
- [X] T045 [P] [US2] Em `frontend/src/types/api.ts` e `frontend/src/services/api.ts`: tipos `User`, `UserCreate`, `UserUpdate`, `AuditEvent`, `AuditEventPage` e funções `listUsers`, `createUser`, `updateUser`, `deactivateUser`, `reactivateUser`, `listAuditEvents`; hook `frontend/src/hooks/useUsers.ts` (react-query, invalidação após mutações)
- [X] T046 [P] [US2] Criar `frontend/src/components/users/UsersTable.tsx` e `frontend/src/components/users/UserForm.tsx` (+ testes) conforme contracts/ui.md: badges de status, marca "root", ações por linha com as regras de visibilidade (papel oculto no root, editar email só em pendente, desativar oculto no root e em si mesmo, confirmação ao desativar), erro inline de duplicidade, texto de ajuda "O sistema não envia email…"
- [X] T047 [P] [US2] Criar `frontend/src/components/users/AuditLog.tsx` (+ teste): lista paginada com rótulos em português por `type`, ator, alvo, `github_login` e motivo nas recusas
- [X] T048 [US2] Criar `frontend/src/pages/UsersPage.tsx` (abas "Usuários" e "Auditoria"; sem `users.manage` → mensagem de acesso negado) e a rota `settings/users` em `frontend/src/routes/AppRoutes.tsx` + `paths.ts`; link para ela em `frontend/src/pages/GlobalSettingsPage.tsx` quando o usuário tem `users.manage` (depende de T045–T047)

**Checkpoint**: gestão completa de usuários e auditoria pela interface e pela API.

---

## Phase 5: User Story 3 — Primeiro acesso numa instância nova ou migrada (Priority: P1)

**Goal**: root criado no boot, instância não sobe sem configuração, virada num único deploy.

**Independent Test**: suíte `test_root_admin.py`; cenários 1, 2 e 4 do quickstart.

### Testes

- [X] T049 [P] [US3] Criar `backend/tests/test_root_admin.py`: banco sem admin + `TestClient(create_app())` → root `admin`/`pending`/`is_root` com o email normalizado e evento `root_created`; reiniciar (novo `TestClient`) não cria nada; com outro email configurado e admin existente → nada muda; com um admin comum já existente → root não é criado; `Settings()` sem `AGENTIC_ROOT_ADMIN_EMAIL` ou sem `AGENTIC_GITHUB_CLIENT_ID` (via `monkeypatch.delenv` + `get_settings.cache_clear()`) → `ValidationError` citando o campo; chave Fernet inválida → erro claro

### Implementação

- [X] T050 [US3] Em `backend/app/services/users.py`, `ensure_root_admin(session_factory) -> bool` (R8): sem nenhum `role=admin`, cria o root com `invited_by_id=None` e audita `root_created`; tolera `IntegrityError` de corrida; chamar no início de `_control_plane()` em `backend/app/main.py` e logar quando criar (depende de T043)
- [X] T051 [US3] Em `backend/tests/conftest.py`, garantir que o fixture `client` cria o admin e a sessão **antes** de entrar em `with TestClient(create_app())`, para o `ensure_root_admin` encontrar um admin e não agir; em `backend/tests/test_root_admin.py`, usar um fixture próprio que só cria o schema (sem usuários) antes de abrir o `TestClient` (depende de T050)

**Checkpoint**: instância nova sobe com root; instância sem configuração não sobe.

---

## Phase 6: User Story 4 — Escolher o repositório do projeto a partir do GitHub (Priority: P2)

**Goal**: seletor de repos das instalações do App, verificação obrigatória na criação (e no `PATCH` de
`repo_url`), reautorização sem perder a sessão.

**Independent Test**: suíte `test_github_repos.py`; cenários 13–15 do quickstart.

### Testes

- [X] T052 [P] [US4] Criar `backend/tests/test_github_repos.py` (respx), cobrindo contracts/github-repos-api.md: `GET /github/repositories` agrega `GET /user/installations` + `GET /user/installations/{id}/repositories` com paginação (`Link: rel="next"`), ordena por `full_name`, devolve `install_url` com o slug, `truncated` acima de 1.000; access token expirando em < 5 min → refresh antes (corpo com `grant_type=refresh_token`) e novo par salvo cifrado; refresh falho → 409 `github_authorization_required`, linha apagada, e `GET /me` com a mesma sessão continua 200; sem autorização (usuário só com PAT e linha inexistente) → 409; GitHub 502/timeout → 503 `github_unavailable`; `POST /projects` com acesso → 201 e `repo_url` = `html_url` canônico; sem acesso (404 do GitHub) → 403 `repo_access_denied`; sem autorização → 409; GitHub fora → 503; `POST /projects` via Bearer PAT aplica a mesma verificação com a autorização do dono; `PATCH /projects/{id}` trocando `repo_url` aplica a verificação, e `PATCH` sem `repo_url` não chama o GitHub; dois refresh concorrentes do mesmo usuário fazem uma única chamada ao GitHub; token ainda válido mas GitHub responde 401 em `/user/installations` → 409 `github_authorization_required`, linha apagada, sessão intacta
- [X] T053 [P] [US4] Atualizar `backend/tests/test_projects.py` e o helper `make_project` em `backend/tests/conftest.py`: por padrão, simular (respx ou fixture `github_repo_access`) acesso concedido para o repo pedido e gravar uma autorização GitHub para o admin do fixture, para os testes existentes de projeto continuarem válidos

### Implementação

- [X] T054 [US4] Em `backend/app/services/github_client.py`, adicionar `refresh(refresh_token) -> GitHubTokens`, `list_installations(token)`, `list_installation_repos(token, installation_id)` (paginação por `Link`) e `get_repo(token, owner, repo) -> GitHubRepo | None` (404/403 → `None`; 401 → `GitHubTokenRevokedError`; 5xx/429/timeout → `GitHubUnavailableError`; o mesmo mapeamento de 401 e indisponibilidade vale para `list_installations` e `list_installation_repos`); dataclass `GitHubRepo(full_name, html_url, default_branch, private, owner)`
- [X] T055 [US4] Em `backend/app/services/github_auth.py` (parte 2): `get_access_token(session, user_id) -> str` com refresh antecipado (< 5 min), `asyncio.Lock` por usuário e releitura da linha antes de renovar; refresh falho → apaga a linha e levanta `GitHubAuthorizationRequiredError` (409 `github_authorization_required`, em `services/errors.py`); `GitHubTokenRevokedError` durante o uso (App revogado no GitHub) → mesmo tratamento; indisponibilidade → `GitHubUnavailableError` mapeado para 503 `github_unavailable` (depende de T054)
- [X] T056 [US4] Criar `backend/app/services/repo_access.py`: `parse_repo_url(url) -> tuple[owner, repo]` (reaproveitar `GITHUB_URL_RE` de `backend/app/schemas/project.py`), `require_access(session, user, repo_url) -> GitHubRepo` (levanta `RepoAccessDeniedError` 403 `repo_access_denied`) e `check_access(session, user, repo_url) -> Literal["granted","denied","unknown"]` com cache em memória de 5 min por (user_id, owner/repo) (depende de T055)
- [X] T057 [US4] Criar `backend/app/schemas/github.py` e `backend/app/api/v1/github.py` (`GET /github/repositories`, teto 1.000, `install_url = https://github.com/apps/{slug}/installations/new`); registrar em `backend/app/main.py` (depende de T055)
- [X] T058 [US4] Em `backend/app/api/v1/projects.py` e `backend/app/services/projects.py`: `create_project` e `update_project` recebem `CurrentUserDep` e chamam `repo_access.require_access` (no update, só se `repo_url` mudou); gravar `repo_url = repo.html_url` (depende de T056)
- [X] T059 [P] [US4] Em `frontend/src/types/api.ts` e `frontend/src/services/api.ts`: tipos `GitHubRepository`, `GitHubRepositoryList` e `api.listGitHubRepositories()`; helper `isGitHubAuthorizationRequired(error)` via `errorCode`
- [X] T060 [US4] Criar `frontend/src/components/projects/RepoPicker.tsx` (+ `RepoPicker.test.tsx`) conforme contracts/ui.md: busca por nome, badge "privado", botão "Atualizar" (refetch), link "Não encontrou? Instale ou configure o app no GitHub" (`install_url`, nova aba); estado 409 → "Reautorize o GitHub" com botão para `/api/v1/auth/github/login?next=<rota atual>`; 503 → erro com "Tentar de novo" (depende de T059)
- [X] T061 [US4] Em `frontend/src/components/projects/ProjectForm.tsx`, trocar o campo de URL pelo `RepoPicker`; ao escolher, preencher `repo_url` (`html_url`) e a branch padrão (editável); mostrar a mensagem de `repo_access_denied`/`github_unavailable` no envio; atualizar os testes do formulário (depende de T060)

**Checkpoint**: projetos só nascem com repositório verificado; reautorização não derruba a sessão.

---

## Phase 7: User Story 6 — PATs e MCP continuam funcionando, por usuário (Priority: P2)

**Goal**: PATs e `/mcp` atribuídos ao usuário; `get_current_user` com o `/me` novo; runner intacto.

**Independent Test**: cenário 10 e 18 do quickstart; `test_mcp_http.py` e testes do `mcp-server` verdes.

- [X] T062 [P] [US6] Em `backend/tests/test_mcp_http.py`, acrescentar: `tools/call get_current_user` com PAT de um usuário → texto contém `github_login` e `id` dele; usuário desativado → 401 em `/mcp`; criar card via MCP grava autoria do dono (quando aplicável)
- [X] T063 [P] [US6] Em `mcp-server/tests/contract/test_tools.py` e fixtures do `mcp-server/tests/`, atualizar o payload simulado de `/me` para o formato novo; ajustar a descrição de `get_current_user` em `mcp-server/agentic_mcp/tools/` se ela citar `username`/basic auth
- [X] T063a [US6] Atualizar `mcp-server/tests/integration/conftest.py` e `mcp-server/tests/integration/test_flows.py`: importar `backend/tests/settings_env.py` (ou definir as mesmas env vars via `os.environ.setdefault`) **antes** de `from app.main import create_app`; criar um usuário admin ativo e trocar o "REST como usuário local (sem token)" por um cliente com cookie `agd_session` e `Origin: http://testserver`; emitir PATs com `personal_tokens.issue(session, owner_id, …)`; simular acesso ao repo onde os fluxos criam projeto (mesmo fixture de T053); `uv run pytest` em `mcp-server/` verde
- [X] T064 [P] [US6] Em `backend/tests/test_websocket_protocol.py`, garantir que `/ws/runners` com `proj_tok_` continua funcionando sem sessão e que `/ws/clients` funciona com o cookie do fixture `client`
- [X] T065 [US6] Em `frontend/src/pages/TokensPage.tsx` e `frontend/src/components/tokens/*`, revisar textos que mencionem login compartilhado/basic auth e ajustar `TokensPage.test.tsx` ao `/me` novo

**Checkpoint**: integrações existentes funcionam após gerar um PAT novo.

---

## Phase 8: User Story 5 — Aviso ao abrir projeto sem acesso ao repositório (Priority: P3)

**Goal**: banner não bloqueante quando o usuário não acessa o repo do projeto.

**Independent Test**: cenário 16 do quickstart; testes abaixo.

- [X] T066 [P] [US5] Em `backend/tests/test_github_repos.py`, acrescentar `GET /projects/{id}/repository-access`: `granted` (200 do GitHub), `denied` (404), `unknown` (GitHub fora, sem autorização ou 401 do GitHub — nunca erro), cache de 5 min (segunda chamada não chega ao GitHub; após avançar o relógio, chega), projeto inexistente → 404, projeto criado antes da feature (inserido direto no banco) recebe o mesmo tratamento
- [X] T067 [US5] Em `backend/app/api/v1/projects.py`, rota `GET /projects/{project_id}/repository-access` → `{"access": …}` usando `repo_access.check_access` (depende de T056)
- [X] T068 [US5] Em `frontend/src/services/api.ts`, `api.getRepositoryAccess(projectId)`; em `frontend/src/components/layout/ProjectLayout.tsx`, banner "Você não tem acesso a este repositório no GitHub." só para `denied` (sem retry agressivo; `staleTime` 5 min); teste em `ProjectLayout.test.tsx` para os três valores

**Checkpoint**: aviso aparece só quando o acesso é negado de fato.

---

## Phase 9: Polish & Cross-Cutting Concerns

- [X] T069 [P] Exibir autoria legada: em `frontend/src/components/delivery/DeliveriesView.tsx` e `frontend/src/components/delivery/DeliveryReport.tsx`, mostrar `"<nome> (legado)"` quando `archived_by_legacy`/`actor_legacy`; tipos em `frontend/src/types/api.ts`; atualizar `DeliveriesView.test.tsx` e `DeliveryReport.test.tsx` (FR-033a)
- [X] T070 [P] Atualizar `render.yaml`: remover `AGENTIC_BASIC_AUTH_USER`, `AGENTIC_BASIC_AUTH_PASSWORD`, `AGENTIC_ADMIN_USERS`; adicionar `AGENTIC_PUBLIC_URL`, `AGENTIC_ROOT_ADMIN_EMAIL`, `AGENTIC_GITHUB_CLIENT_ID`, `AGENTIC_GITHUB_CLIENT_SECRET`, `AGENTIC_GITHUB_APP_SLUG` (`sync: false`) e `AGENTIC_TOKEN_ENCRYPTION_KEY` (`sync: false`, com comentário do comando de geração)
- [X] T071 [P] Atualizar `deploy/README.md` e `README.md`: criação dos GitHub Apps (prod e dev), variáveis, primeiro acesso do root, passo a passo da virada e aviso de que PATs antigos deixam de valer (quickstart "Virada em produção")
- [X] T072 [P] Revisar logs: garantir que nenhum token GitHub, valor de sessão, `code`, `code_verifier` ou `client_secret` é logado (grep em `backend/app` por `logger.` nos módulos novos) e que exceções do `httpx` não são repassadas cruas
- [X] T073 Marcar `specs/012-github-login/adr-0009-github-login.md` como `Accepted` e referenciá-la na docstring de `backend/app/core/auth.py`
- [ ] T074 Rodar `uv run pytest` e `uv run mypy app` em `backend/`, `uv run pytest` em `mcp-server/`, `npm test` e `npm run typecheck` em `frontend/`; validar os 19 cenários de `specs/012-github-login/quickstart.md` localmente com o App de dev

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: sem dependências.
- **Foundational (Phase 2)**: depende do Setup; **bloqueia todas as histórias**. T030 (suíte verde) é o portão.
- **US1 (Phase 3)**: depende da Phase 2.
- **US2 (Phase 4)**: depende da Phase 2; a interface usa o `UserMenu` (T039) para o link, mas a API e a página
  são independentes de US1.
- **US3 (Phase 5)**: depende de T043 (serviço de usuários, US2). Para validar manualmente no navegador depende
  também de US1.
- **US4 (Phase 6)**: depende da Phase 2 e de T032/T033 (cliente GitHub e autorização, US1).
- **US6 (Phase 7)**: depende só da Phase 2.
- **US5 (Phase 8)**: depende de T056 (US4).
- **Polish (Phase 9)**: depois das histórias desejadas.

### Within Each User Story

- Testes primeiro (devem falhar), depois modelos/schemas → serviços → rotas → frontend.

### Parallel Opportunities

- Phase 1: T003, T004, T005, T006 em paralelo após T001/T002.
- Phase 2: testes T008–T013 em paralelo; modelos T014–T018 em paralelo; T021 e T022 em paralelo.
- US1: T031, T032, T033, T036, T037, T039 em paralelo.
- US2: T041, T042, T045, T046, T047 em paralelo.
- US6 (T062–T065, T063a) pode correr em paralelo com US2/US4 depois da Phase 2.
- Polish: T069–T072 em paralelo.

## Parallel Example: User Story 1

```text
Task: "T031 [US1] test_auth_github.py (respx)"
Task: "T032 [US1] services/github_client.py"
Task: "T033 [US1] services/github_auth.py (save/delete)"
Task: "T036 [US1] Me + interceptor 401 no frontend"
Task: "T037 [US1] LoginPage"
Task: "T039 [US1] UserMenu"
```

## Implementation Strategy

### MVP (P1: US1 + US2 + US3)

O login compartilhado só pode ser removido quando há como entrar (US1), como cadastrar pessoas (US2) e como
nascer o primeiro admin (US3). Por isso o MVP implantável são as três histórias P1 juntas; a criação de
projeto continua aceitando `repo_url` digitado até a US4 (Phase 6) entrar — **não implantar em produção sem a
US4**, porque FR-027/FR-028 fazem parte da mesma virada.

1. Phases 1–2 → suíte verde com autenticação nova.
2. Phase 3 (US1) → validar login com o App de dev.
3. Phases 4–5 (US2, US3) → validar cenários 1–12 do quickstart.
4. Phase 6 (US4) e Phase 7 (US6) → cenários 13–15, 10, 18.
5. Phase 8 (US5) e Phase 9 → cenários 16, 19 e virada na Render.

### Notes

- [P] = arquivos diferentes, sem dependência.
- Commit ao fim de cada tarefa ou grupo lógico.
- Ao fim, rodar o graphify e incluir `graphify-out/` no PR (CLAUDE.md do projeto).
