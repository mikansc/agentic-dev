# Data Model: Simulador Local do GitHub para Autenticação e Automação por IA

**Feature**: [spec.md](./spec.md) | **Research**: [research.md](./research.md) | **Date**: 2026-12-08

---

## 1. Visão Geral de Persistência (Zero Migrações Alembic)

Esta feature **não adiciona nem altera tabelas ou colunas no PostgreSQL**. Todo o fluxo reutiliza as tabelas existentes introduzidas pela feature `012-github-login`:

- `users`: cadastro de usuários (`id`, `email`, `github_id`, `github_login`, `name`, `avatar_url`, `role`, `status`, `is_root`, `last_login_at`).
- `user_sessions`: sessões autenticadas (`agd_session` com hash no banco, expiração deslizante de 14 dias).
- `github_authorizations`: tokens `access_token_enc` e `refresh_token_enc` cifrados com Fernet por `user_id`.
- `audit_events`: trilha de auditoria (`LOGIN`, `ACCOUNT_LINKED`, `LOGIN_REFUSED`, `LOGOUT`).
- `projects`: projetos cadastrados (`id`, `name`, `repo_url`, `default_branch`), lidos em modo somente leitura pelo simulador para derivar repositórios acessíveis.

---

## 2. Convenção de `users.github_id` e Transições de Estado

`users.github_id` é `BigInteger` (`nullable=True`, `unique=True`). IDs reais do GitHub são inteiros estritamente positivos (`> 0`).

### Regras de Derivação da Identidade Simulada

- **Usuário alvo**:
  - Se `AGENTIC_MOCK_GITHUB_EMAIL` estiver definido: busca `User` onde `email == AGENTIC_MOCK_GITHUB_EMAIL` (normalizado em minúsculas).
  - Caso contrário: busca `User` onde `is_root == True` (com fallback para `email == AGENTIC_ROOT_ADMIN_EMAIL`).
- **Caso 1 — Usuário já vinculado ao GitHub real (`user.github_id > 0`)**:
  - `id`: `user.github_id` (preservado integralmente)
  - `login`: `user.github_login or user.email.split("@", 1)[0]`
  - `name`: `user.name`
  - `avatar_url`: `user.avatar_url`
  - `email`: `user.email` (`verified=True`, `primary=True`)
- **Caso 2 — Usuário ainda sem vínculo real (`user.github_id is None` ou `user.github_id < 0`)**:
  - `id`: `user.github_id` se já negativo, ou `-(user.id.int % 2_000_000_000 + 1)` (inteiro negativo determinístico único por `user.id`, evitando colisões no índice `UNIQUE(github_id)` mesmo quando múltiplos usuários locais entrarem via mock)
  - `login`: `user.github_login or user.email.split("@", 1)[0]`
  - `name`: `user.name or "Local User"`
  - `avatar_url`: `user.avatar_url`
  - `email`: `user.email` (`verified=True`, `primary=True`)
- **Caso 3 — `AGENTIC_MOCK_GITHUB_EMAIL` não encontrado na tabela `users`**:
  - `id`: `-2_000_000_001` (estritamente fora do intervalo `[-2_000_000_000, -1]` do Caso 2, garantindo domínios disjuntos)
  - `login`: parte local do email configurado
  - `name`: `None`, `avatar_url`: `None`
  - `email`: email configurado (`verified=True`, `primary=True`)
  - *Efeito*: `auth_login._match()` não encontra usuário, recusa com `email_not_authorized` e grava `LOGIN_REFUSED`.

### Máquina de Estados de Vínculo (`Real ↔ Mock`)

```text
[Banco Novo: status=PENDING, github_id=NULL]
   │
   ├── (Login com Mock ativo) ──► [status=ACTIVE, github_id = -N, GitHubAuthorization(mock)]
   │                                  │
   │                                  ▼ (Boot com AGENTIC_MOCK_GITHUB=false: clear_mock_github_links)
   │                              [status=ACTIVE, github_id=NULL, sem GitHubAuthorization]
   │                                  │  (Runners e PATs criados localmente continuam válidos!)
   │                                  ▼ (Login com GitHub real)
   └────────────────────────────► [status=ACTIVE, github_id = +REAL_ID, GitHubAuthorization(real)]
                                      │
                                      ├── (Login com Mock ativo) ──► mantém github_id = +REAL_ID,
                                      │                              atualiza GitHubAuthorization(mock)
                                      ▼ (Desliga Mock e usa GitHub real)
                                  401 na 1ª chamada à API do GitHub real descarta GitHubAuthorization(mock)
                                  (FR-026 existente) e solicita reautorização mantendo a sessão aberta.
```

---

## 3. Estruturas em Memória e Schema de Fixture (`mock_github.py`)

### 3.1 `PendingAuthCode` (em memória no processo single-worker)

Armazenado em dicionário `_pending_codes: dict[str, PendingAuthCode]` com TTL de 600 segundos (`OAUTH_TTL_SECONDS`):

- `code: str` — código opaco de uso único (`gho_mock_code_<urlsafe>`)
- `code_challenge: str | None` — hash S256 enviado em `/login/oauth/authorize`
- `code_challenge_method: str` — `"S256"`
- `redirect_uri: str` — URI validada na emissão
- `expires_at: float` — `time.monotonic() + 600`

### 3.2 `MockGitHubFixture` (Pydantic v2 — arquivo JSON opcional em `AGENTIC_MOCK_GITHUB_FIXTURE`)

Permite injetar ou sobrescrever repositórios, labels e issues para testes automatizados e exploração por agentes de IA:

- **`MockRepoFixture`**:
  - `full_name: str` — formato `<owner>/<repo>` (validado com regex `^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$`)
  - `default_branch: str = "main"`
  - `private: bool = False`
  - `html_url: str | None = None` — padrão derivado `https://github.com/<full_name>`
- **`MockIssueFixture`**:
  - `number: int` (`>= 1`)
  - `title: str` (não vazio)
  - `labels: list[str] = []`
  - `created_at: str = "2026-01-01T00:00:00Z"` (ISO-8601)
  - `comments: int = 0` (`>= 0`)
  - `body: str | None = None`
  - `html_url: str | None = None` — padrão derivado `https://github.com/<owner>/<repo>/issues/<number>`
- **`MockInstallationFixture`**:
  - `id: int | None = None` (`>= 1`) — padrão: posição 1-based da entrada no fixture
  - `login: str` (não vazio)
  - `avatar_url: str | None = None`
  - `repository_selection: "all" | "selected" = "all"`
  - `target_type: "Organization" | "User" = "Organization"`
  - `permissions: dict[str, str] | None = None` — omitido deixa `can_create_repositories` nulo no endpoint de donos
- **`MockGitHubFixture`**:
  - `repositories: list[MockRepoFixture] = []`
  - `labels: dict[str, list[str]] = {}` — chave `"<owner>/<repo>"` (case-insensitive na consulta) → lista de nomes de labels
  - `issues: dict[str, list[MockIssueFixture]] = {}` — chave `"<owner>/<repo>"` (case-insensitive na consulta) → lista de issues abertas
  - `installations: list[MockInstallationFixture] = []` — vazio expõe a organização padrão `mock-org`

**Regras de Carregamento e Mesclagem**:
- O carregamento do fixture resolve `get_settings().mock_github_fixture` dinamicamente (com cache indexado pelo caminho do arquivo e limpo em `reset_mock_state()`), evitando estado obsoleto quando `Settings` muda entre testes.
- Em `GET /user/installations`, `fixture.installations` define as instalações retornadas (paginadas por `page`/`per_page`); quando vazio, o simulador retorna a instalação padrão da organização `mock-org` com `permissions` de `administration: write` e `contents: write`. O contrato JSON está em [contracts/mock-github-http.md](contracts/mock-github-http.md).
- Na listagem de repositórios (`/user/installations/1/repositories`), os repositórios derivados de `Project` no banco são combinados com `fixture.repositories`; se o mesmo `full_name.lower()` aparecer em ambos, a entrada de `fixture.repositories` prevalece.
- Em `GET /repos/{owner}/{repo}`, a precedência é: `fixture.repositories` → `Project` correspondente no banco → resposta sintética aprovada (`default_branch="main"`, `private=False`).
- Em `GET /repos/{owner}/{repo}/labels`, se houver entrada em `fixture.labels` (ou labels presentes nas `fixture.issues` daquele repositório quando `fixture.labels` não especificar o repositório), retorna a união deduplicada; caso contrário, `[]`.
