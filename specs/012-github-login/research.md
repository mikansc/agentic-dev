# Research: Login via GitHub

**Feature**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md) | **Date**: 2026-10-26

Decisões de produto já fechadas no grilling (Q1–Q29) e no `/speckit-clarify` (4 respostas) não são
reabertas aqui. Este documento resolve o **como**.

---

## R1 — Fluxo de autorização do GitHub App

**Decision**: fluxo "user-to-server" do GitHub App (web application flow):

1. `GET /api/v1/auth/github/login?next=<caminho>` gera `state` (32 bytes aleatórios) e `code_verifier`
   (PKCE, S256), guarda os dois + `next` num cookie de curta duração cifrado (R3), e redireciona para
   `https://github.com/login/oauth/authorize?client_id=…&redirect_uri=…&state=…&code_challenge=…&code_challenge_method=S256`.
2. O GitHub volta em `GET /api/v1/auth/github/callback?code=…&state=…`. O backend confere `state` contra o
   cookie (e o apaga — uso único), troca o `code` em `POST https://github.com/login/oauth/access_token`
   (`client_id`, `client_secret`, `code`, `redirect_uri`, `code_verifier`) e recebe `access_token`
   (`ghu_…`, `expires_in` = 8 h) e `refresh_token` (`ghr_…`, ~6 meses).
3. Com o token: `GET /user` (id, login, name, avatar) e `GET /user/emails` (lista com `verified`).
4. Casa o usuário (R5), cria a sessão (R2), grava a autorização (R6), registra auditoria e redireciona para
   `next` (só caminhos relativos começando com `/` e sem `//`, contra open redirect) ou para
   `/login?error=<código>`.

**Rationale**: é o fluxo oficial de "Sign in with GitHub" para GitHub Apps; dá token expirável e com refresh
(Q19), com as permissões finas do App (Q29). O GitHub aceita PKCE no fluxo web de GitHub Apps; o
`client_secret` continua obrigatório (app confidencial), o PKCE soma proteção contra interceptação do `code`.

**Alternatives considered**: OAuth App (descartado em Q4: escopos amplos, token sem expiração); device flow
(feito para CLI); token de instalação (exige private key e age como o App, não como o usuário — fora do escopo).

**Configuração do App** (documentada no quickstart): Callback URL = `<AGENTIC_PUBLIC_URL>/api/v1/auth/github/callback`;
"Expire user authorization tokens" **ligado**; "Request user authorization (OAuth) during installation"
**desligado**; webhook **desligado**; permissões: Account → Email addresses: read; Repository → Metadata:
read. **Nenhuma private key é usada** pelo backend.

---

## R2 — Sessão

**Decision**: tabela `sessions` com o **hash SHA-256** de um valor aleatório (`secrets.token_urlsafe(32)`),
como já é feito com PATs e tokens de runner. Cookie `agd_session`: `HttpOnly`, `SameSite=Lax`, `Path=/`,
`Secure` quando `AGENTIC_PUBLIC_URL` é `https` (em `http://localhost` o navegador recusaria). Validade
deslizante de 14 dias: `expires_at` é empurrado a cada uso, gravando no máximo uma vez por minuto (mesmo
padrão de `touch_last_used` dos PATs). Logout e desativação apagam as linhas.

**Rationale**: revogação imediata (Q10, FR-021), nada sensível no cliente, reaproveita o padrão de hash do
projeto. Vazamento do banco não entrega sessões utilizáveis.

**Alternatives considered**: JWT (descartado em Q10: não revoga); sessão em memória (perde tudo a cada deploy
na Render e não escala para mais de um worker).

---

## R3 — Estado do fluxo OAuth sem tabela

**Decision**: cookie `agd_oauth` (`HttpOnly`, `SameSite=Lax`, `Path=/api/v1/auth/github`, `Max-Age=600`)
com `{state, code_verifier, next}` cifrado e autenticado por Fernet (mesma chave de R6) com TTL de 10 min.
O callback apaga o cookie sempre (sucesso ou erro).

**Rationale**: sem tabela nem limpeza; o cookie só é enviado na volta do GitHub (navegação top-level GET,
permitida por `Lax`). Replay do callback sem o cookie, ou com outro `state`, falha (FR-009).

**Alternatives considered**: tabela `oauth_states` (mais uma tabela com expurgo); `state` assinado sem
cookie (não amarra o fluxo ao navegador que o iniciou — permite login CSRF).

---

## R4 — Onde a autenticação acontece

**Decision**: o `AuthMiddleware` existente é reescrito com estas regras, em ordem:

| Caminho | Aceita | Sem credencial |
|---|---|---|
| `/health`, `/ws/runners` | livre (runner usa `proj_tok_` no protocolo) | — |
| `/api/v1/auth/*` | livre (é o próprio login/logout) | — |
| `/mcp*` | só Bearer PAT (inalterado) | 401 Bearer |
| `/api/v1/tokens*` | só sessão | 401 JSON |
| `/api/v1/*` | Bearer PAT **ou** sessão | 401 JSON `unauthenticated` |
| `/ws/clients` | só sessão + `Origin` permitido | fecha com 1008 |
| demais (SPA, assets) | livre | — |

Com sessão, métodos que alteram dados (`POST/PUT/PATCH/DELETE`) exigem `Origin` igual a uma origem permitida
(`AGENTIC_PUBLIC_URL` + `AGENTIC_CORS_ORIGINS`); ausente ou diferente → 403 `origin_not_allowed` (FR-017).
Bearer fica isento. A cada requisição o status do usuário é conferido (FR-018): a sessão é buscada com join
em `users` e só vale se `status = active`; o PAT também.

**Rationale**: um único ponto de autenticação, como hoje. O SPA passa a ser público (o login é uma rota do
próprio SPA); os dados continuam todos atrás de `/api` e `/ws`. A checagem de `Origin` cobre o que o `Lax` não
cobre (subdomínios do mesmo site, como outros apps em `*.onrender.com`) e protege o WebSocket do navegador
contra cross-site WebSocket hijacking.

**Alternatives considered**: token CSRF por formulário (mais código no frontend, sem ganho sobre `Origin` em
navegadores atuais); dependência FastAPI por rota (espalharia a regra e não cobre WebSocket nem `/mcp`).

---

## R5 — Casamento de usuário no login

**Decision** (ordem):

1. Existe usuário com `github_id` = id da conta → é ele. Se `disabled` → recusa `user_disabled`.
2. Senão, emails **verificados** da conta, normalizados (`strip().lower()`), contra `users.email`:
   - nenhum → `email_not_authorized`;
   - algum casa com usuário **já vinculado** (a outra conta) → `github_account_mismatch`;
   - algum casa com usuário `disabled` → `user_disabled`;
   - mais de um `pending` → `multiple_matches`;
   - exatamente um `pending` → grava `github_id`, status `active`.
3. Atualiza `github_login`, `name`, `avatar_url`, `last_login_at`.

Toda recusa gera evento `login_refused` com `github_login` e o código; sucesso gera `login`; o primeiro vínculo
gera também `account_linked`. O vínculo usa `UPDATE … WHERE status='pending' AND github_id IS NULL`, e o
índice único em `github_id` impede vincular a mesma conta a dois usuários em logins simultâneos.

**Rationale**: implementa Q6, FR-010–FR-013 e a Clarification 2 sem ambiguidade de ordem.

---

## R6 — Guardar e renovar a autorização do GitHub

**Decision**: tabela `github_authorizations` (1:1 com `users`) com `access_token` e `refresh_token`
cifrados por **Fernet** (`cryptography`), chave em `AGENTIC_TOKEN_ENCRYPTION_KEY` (gerada com
`Fernet.generate_key()`). Antes de cada uso: se o access token expira em menos de 5 min, renova com
`grant_type=refresh_token` e grava o novo par (o GitHub rotaciona o refresh token). Renovações concorrentes do
mesmo usuário são serializadas com um `asyncio.Lock` por usuário (single worker) e, por segurança, relendo a
linha antes de renovar. Refresh falho (`bad_refresh_token`, expirado, App desautorizado) → apaga a linha e as
rotas de repositório respondem 409 `github_authorization_required`; a sessão **não** é afetada (FR-026, SC-008).
Um novo login pelo GitHub regrava a autorização ("reautorizar GitHub" = refazer o login com `next` na página atual).

**Rationale**: Fernet é simétrico, autenticado e padrão em Python; trocar a chave invalida só as
autorizações (os usuários refazem o login), não as sessões.

**Alternatives considered**: guardar em claro (inaceitável); KMS (não há na Render free); guardar só o access
token (expira em 8 h, obrigaria login a cada dia).

---

## R7 — Seletor e verificação de repositório

**Decision**:

- **Seletor**: `GET /user/installations` (instalações do App visíveis ao usuário) e, para cada uma,
  `GET /user/installations/{id}/repositories` paginado (`per_page=100`). O backend devolve a lista consolidada
  (`full_name`, `html_url`, `default_branch`, `private`, `owner`) e a URL de instalação
  `https://github.com/apps/<AGENTIC_GITHUB_APP_SLUG>/installations/new`. O filtro por nome é feito no
  frontend. Teto de 1.000 repositórios por chamada (com aviso `truncated: true`); acima disso fica para depois.
- **Verificação** (criação e alteração de `repo_url`, e o aviso): `GET /repos/{owner}/{repo}` com o token do
  usuário. 200 = acesso; 404/403 = sem acesso (o token de App só vê repos de instalações acessíveis ao usuário).
  Erro de rede/5xx/rate limit = **desconhecido**.
- **Criação** (`POST /projects`, inclusive via MCP): resultado diferente de "acesso" → recusa
  (`repo_access_denied` 403, ou `github_unavailable` 503, ou `github_authorization_required` 409). Em sucesso, o
  `repo_url` gravado é o `html_url` canônico devolvido pelo GitHub.
- **Aviso ao abrir**: `GET /api/v1/projects/{id}/repository-access` → `granted | denied | unknown`, com cache em
  memória de 5 min por (usuário, repo); o frontend só mostra o banner para `denied` (FR-029).

**Rationale**: as chamadas de lista de instalações já aplicam a interseção "App instalado ∩ usuário tem
acesso", que é exatamente a regra de Q20.

**Alternatives considered**: `GET /user/repos` (lista repos fora das instalações, que o App não enxerga);
verificar pela lista do seletor (caro para um repo só).

**Decisão derivada (não estava na spec)**: alterar o `repo_url` de um projeto existente nas configurações do
projeto (`PATCH /projects/{id}`) segue a **mesma verificação da criação** no servidor. Na interface o campo já
é somente leitura; a regra protege a API e o MCP, que aceitam `repo_url` no `PATCH` e seriam uma porta para
burlar FR-028.

---

## R8 — Administrador root

**Decision**: no `lifespan`, antes do resto do control plane, `ensure_root_admin`: se não houver nenhum
usuário com `role = admin`, cria `{email: AGENTIC_ROOT_ADMIN_EMAIL normalizado, role: admin, status: pending,
is_root: true}` e registra `root_created`. Um índice único parcial garante no máximo um `is_root = true`.
Proteções do root (FR-006) e "não desativar a si mesmo" (FR-023) ficam no serviço de usuários.

**Rationale**: idempotente e sem script manual (Q9). Corrida entre dois processos subindo juntos é barrada
pelo índice único de `email`.

---

## R9 — Configuração e falha no startup

**Decision**: settings novas, obrigatórias (sem padrão), validadas pelo Pydantic ao criar o app — o processo
não sobe e a mensagem lista o que falta (FR-007):

| Setting | Uso |
|---|---|
| `AGENTIC_PUBLIC_URL` | origem pública (`https://x.onrender.com`, `http://localhost:5173` em dev); monta o `redirect_uri`, o `Secure` do cookie e a checagem de `Origin` |
| `AGENTIC_ROOT_ADMIN_EMAIL` | R8 |
| `AGENTIC_GITHUB_CLIENT_ID` / `AGENTIC_GITHUB_CLIENT_SECRET` | R1 |
| `AGENTIC_GITHUB_APP_SLUG` | link de instalação (R7) |
| `AGENTIC_TOKEN_ENCRYPTION_KEY` | Fernet (R3, R6); validada como chave Fernet |

Removidas: `AGENTIC_BASIC_AUTH_USER`, `AGENTIC_BASIC_AUTH_PASSWORD`, `AGENTIC_ADMIN_USERS`,
`AGENTIC_LOCAL_USERNAME`. Se ainda estiverem no ambiente são ignoradas (`extra="ignore"`), mas o startup loga
um aviso pedindo a remoção.

---

## R10 — Desenvolvimento local

**Decision**: o Vite passa a fazer proxy de `/api` e `/ws` para `http://localhost:8000` (`server.proxy`), e o
frontend em dev usa a mesma origem (`http://localhost:5173`). `AGENTIC_PUBLIC_URL=http://localhost:5173`; a
callback do App de dev é `http://localhost:5173/api/v1/auth/github/callback`.

**Rationale**: o cookie de sessão fica numa origem só, igual à produção (SPA servido pelo backend); sem CORS
com credenciais e sem diferença de comportamento entre dev e prod.

**Alternatives considered**: manter `VITE_API_URL=http://localhost:8000` com `withCredentials` (funciona por
serem o mesmo "site", mas cria um caminho só de dev para cookie e CORS).

---

## R11 — Autoria e dados legados

**Decision**: `deliveries.archived_by`, `delivery_archive_events.actor` e `delivery_deletions.deleted_by`
continuam como texto e ganham colunas irmãs `*_user_id` (FK `users`, nulas). Registros novos preenchem as duas
(texto = `github_login` no momento da ação, como retrato). Na leitura, o schema devolve `{name, user_id,
legacy}`: `legacy = user_id is null`; o frontend mostra `"<nome> (legado)"` quando `legacy` (FR-033a).

**PATs**: a migração **apaga** os tokens existentes e troca `owner_username` por `owner_id` (FK `users`, não
nula). Apagar tem o mesmo efeito prático de revogar (FR-034) — nenhum usuário pode listá-los, porque não
pertencem a ninguém — e evita uma coluna de dono nula para sempre.

---

## R12 — Testes

**Decision**:

- `conftest.py` define as settings obrigatórias de teste (chave Fernet fixa, `public_url=http://testserver`) e o
  fixture `client` passa a vir **autenticado como admin** por padrão (usuário + sessão criados por `run_db`,
  cookie e `Origin: http://testserver` no cliente). Fixtures auxiliares: `login_as(role=…, status=…)` e
  `anonymous_client`. Assim a suíte existente continua válida com mudança mínima.
- GitHub simulado com **`respx`** (nova dev-dependency) nas suítes `test_auth_github.py`,
  `test_github_repos.py`.
- `test_token_auth.py`, `test_permissions.py` e `test_hosting.py` perdem os casos de basic/local e ganham os de
  sessão, `Origin` e usuário desativado.
- Frontend (vitest): `LoginPage`, guarda de rota, `UsersPage`, `RepoPicker`, banner de acesso.

**Rationale**: FR-035 proíbe atalho por env; o fixture cria estado no banco, que é o mesmo caminho da produção.
