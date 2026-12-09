# Research: Simulador Local do GitHub para Autenticação e Automação por IA

**Feature**: [spec.md](./spec.md) | **Date**: 2026-12-08

Todas as decisões de produto e escopo foram fechadas previamente na sessão de `/grill-me` (registradas em `## Clarifications` da `spec.md`). Este documento consolida as decisões técnicas de engenharia para implementar o simulador com intervenção mínima na base existente.

---

## R1. Sub-app ASGI isolado montado em `/_mock/github` + `httpx.ASGITransport` em memória

- **Decision**: Implementar o simulador em um módulo isolado `backend/app/services/mock_github.py` que constrói uma instância `FastAPI(openapi_url=None, docs_url=None, redoc_url=None)` contendo exatamente os 9 endpoints consumidos por `backend/app/services/github_client.py`. Quando `settings.mock_github` for `True`:
  1. `create_app()` em `backend/app/main.py` monta o sub-app em `/_mock/github` (antes do fallback `SpaStaticFiles` em `/`).
  2. `authorize_url()` em `github_client.py` gera `{settings.public_url}/_mock/github/login/oauth/authorize?...` para o redirecionamento do navegador, e `frontend/vite.config.ts` adiciona `'/_mock': 'http://localhost:8000'` ao proxy de desenvolvimento.
  3. `GitHubClient` utiliza `httpx.ASGITransport(app=get_mock_github_app())` com `base_url="http://mock-github.local"` para chamadas servidor-para-servidor (`POST /login/oauth/access_token` e `GET /user`, `/user/emails`, `/user/installations`, `/repos/...`, `/search/issues`).
- **Rationale**:
  - **Zero acoplamento de porta**: chamadas internas do backend ao simulador ocorrem em memória via ASGI, funcionando independentemente da porta do `uvicorn` (`8000`, `8001`, etc.) e dentro do `TestClient` do FastAPI sem socket TCP externo.
  - **Simetria de rotas**: como `app.mount("/_mock/github", mock_app)` remove o prefixo `/_mock/github` ao despachar para `mock_app`, tanto o navegador (`/_mock/github/login/oauth/authorize`) quanto o `ASGITransport` (`/login/oauth/access_token`, `/user`, `/repos/...`) enxergam exatamente os mesmos paths nativos do GitHub dentro de `mock_app`.
  - **Zero poluição de OpenAPI e zero mudança em `AuthMiddleware`**: o sub-app com `openapi_url=None` não aparece em `/openapi.json`, e `AuthMiddleware._protected()` protege apenas `/api/v1/*` (exceto `/api/v1/auth/*`) e `/ws/clients`, deixando `/_mock/github/*` passar naturalmente sem tocar em `backend/app/core/auth.py`.
- **Alternatives considered**:
  - *Bypass direto no `AuthMiddleware`*: descartado porque exigiria ramificações condicionais em `AuthMiddleware`, `repo_access.py` e no comportamento de CSRF/sessão, além de contrariar a diretriz do ADR-0009 (sem atalho de autenticação no middleware) e deixar `RepoPicker` / `IssuesSourceScreen` quebrados sem token GitHub.
  - *Container/processo separado no `docker-compose.yml`*: descartado por escolha explícita de simplicidade operacional (não exigir subir outro processo além do backend local, e permitir que o simulador leia diretamente os usuários e projetos do banco via `db.session()`).

---

## R2. Trava estrita de loopback na inicialização (`Settings`)

- **Decision**: Adicionar em `backend/app/core/config.py`:
  - `mock_github: bool = False` (`AGENTIC_MOCK_GITHUB`)
  - `mock_github_email: str | None = None` (`AGENTIC_MOCK_GITHUB_EMAIL`)
  - `mock_github_fixture: str | None = None` (`AGENTIC_MOCK_GITHUB_FIXTURE`)
  Validar em `@model_validator(mode="after")` que, se `mock_github=True`, `urlsplit(self.public_url).hostname` pertence estritamente a `{"localhost", "127.0.0.1", "::1"}`; caso contrário, lançar `ValueError` abortando o boot antes de aceitar conexões. Quando `mock_github=True`, registrar `logger.warning(...)` explícito em `create_app()`.
- **Rationale**: Na Render e em qualquer deploy remoto, `AGENTIC_PUBLIC_URL` precisa ser o domínio público HTTPS da instância (caso contrário cookies `Origin` e callbacks falham). Vincular a trava diretamente ao `hostname` de `public_url` garante proteção fail-fast sem depender de flags de ambiente fáceis de esquecer (como `ENV=production`).
- **Alternatives considered**:
  - *Ativar automaticamente quando `public_url` for `localhost`*: rejeitado porque impediria testar o fluxo real de GitHub App localmente por padrão.
  - *Checar variável `RENDER=true` ou similar*: frágil caso a aplicação seja hospedada em outro provedor cloud.

---

## R3. Fluxo OAuth2 + PKCE completo em memória no simulador

- **Decision**: O simulador implementa o contrato real de OAuth do GitHub App:
  1. `GET /login/oauth/authorize`: valida que `state` não está vazio e que `redirect_uri == get_settings().github_redirect_uri` (prevenindo open redirect local). Gera um código efêmero de uso único (`gho_mock_code_<random>`), guarda `{code_challenge, code_challenge_method, expires_at}` em memória (TTL de 10 minutos, limpeza preguiçosa) e responde `302 Found` para `{redirect_uri}?code=...&state=...`.
  2. `POST /login/oauth/access_token`:
     - No grant de código (`code` presente): consome o código de uso único, valida `S256` PKCE (`BASE64URL(SHA256(code_verifier)) == code_challenge`) quando `code_challenge` foi registrado e devolve `access_token` (`ghu_mock_*`, `expires_in=28800`) e `refresh_token` (`ghr_mock_*`, `refresh_token_expires_in=15897600`). Códigos inválidos/expirados ou PKCE incorreto retornam `200 {"error": "bad_verification_code"}` (idêntico ao GitHub real).
     - No grant de renovação (`grant_type=refresh_token`): aceita qualquer `refresh_token` não vazio (incluindo um `ghr_*` real já persistido em `github_authorizations` antes de ligar o simulador, evitando descartar a autorização existente) e emite novo par `ghu_mock_*` / `ghr_mock_*`. Nos endpoints REST do simulador, aceita qualquer `Authorization: Bearer <token>` não vazio (retornando `401` apenas quando ausente ou vazio).
- **Rationale**: Exercita 100% do código real de `auth_login.py` e `github_auth.py` (cookie `agd_oauth` cifrado com Fernet, validação de `state`, verificação PKCE, gravação cifrada em `github_authorizations`, refresh automático sob lock e criação de `agd_session`).
- **Alternatives considered**:
  - *Ignorar PKCE e aceitar qualquer `code` estático*: descartado; validar PKCE custa ~6 linhas usando `hashlib.sha256` + `base64.urlsafe_b64encode` e mantém paridade total com os testes de segurança existentes (`test_auth_github.py`).

---

## R4. Identidade do usuário simulado e compatibilidade bidirecional de `github_id`

- **Decision**:
  1. **Seleção do usuário**: se `AGENTIC_MOCK_GITHUB_EMAIL` estiver definido, buscar `User` com `User.email == mock_github_email`; caso contrário, buscar o administrador raiz (`User.is_root.is_(True)`, com fallback para `User.email == settings.root_admin_email`).
  2. **Usuário já vinculado ao GitHub real (`user.github_id is not None` e `user.github_id > 0`)**: `GET /user` retorna o próprio `user.github_id`, `user.github_login` (ou parte local do email), `user.name` e `user.avatar_url`, e `GET /user/emails` retorna `[{"email": user.email, "verified": True, "primary": True}]`. Assim `auth_login._match()` casa diretamente por `github_id` sem erro `github_account_mismatch`, preservando Runners (`Runner.owner_id`) e PATs do usuário.
  3. **Usuário ainda não vinculado (`user.github_id is None`, ex.: banco local novo com `root` recém-criado como `PENDING`)**: `GET /user` retorna um identificador inteiro **negativo determinístico** derivado de `user.id` (`-(user.id.int % 2_000_000_000 + 1)`). IDs reais do GitHub são sempre inteiros positivos (`> 0`). Durante o modo simulado, `auth_login.complete()` grava esse `github_id < 0` e ativa o usuário (`status = ACTIVE`).
  4. **Reversão limpa ao desligar o simulador**: no boot da aplicação (`_control_plane()` em `main.py`), quando `not settings.mock_github`, uma rotina idempotente `clear_mock_github_links(db.session)` remove `GitHubAuthorization` e limpa `user.github_id = None` para qualquer usuário com `User.github_id < 0` (mantendo `user.status = ACTIVE`). Como `auth_login._match()` aceita candidatos com `github_id is None` e `status != DISABLED`, o próximo login com o GitHub oficial vincula o `github_id` real sem erro `github_account_mismatch` e sem invalidar Runners ou PATs criados durante o uso local!
  5. **Usuário inexistente ou desativado**: se `AGENTIC_MOCK_GITHUB_EMAIL` apontar para um email não cadastrado, o simulador retorna um perfil sintético com esse email verificado (`id = -2_000_000_001`, fora do intervalo `[-2_000_000_000, -1]` dos usuários simulados para impossibilitar colisão), fazendo `auth_login._match()` recusar com `email_not_authorized` e registrar auditoria `LOGIN_REFUSED` sem criar conta. Se o usuário existir como `DISABLED`, retorna seus dados e `auth_login._match()` recusa com `user_disabled`.
- **Rationale**: Resolve todos os cenários de transição (`Real → Mock → Real` e `Banco Novo Mock → Real`) sem alterar uma única linha de `auth_login.py`, `users.py` ou `personal_tokens.py`, e sem migração Alembic (`users.github_id` já é `BigInteger` com suporte a inteiros negativos).
- **Alternatives considered**:
  - *Adicionar coluna booleana `is_mock_linked` em `users`*: exigiria migração Alembic no schema de produção apenas para suporte de desenvolvimento local. O sentinela `github_id < 0` usa o domínio natural de `BigInteger` sem alterar schema.

---

## R5. Catálogo simulado de repositórios, labels e busca de issues

- **Decision**:
  - **Derivação automática do banco**: `GET /user/installations` retorna uma instalação fixa `[{"id": 1}]`; `GET /user/installations/1/repositories` consulta `Project` no banco, extrai `(owner, repo)` via `parse_repo_url(project.repo_url)` (que já suporta URLs HTTPS e SSH `git@github.com:...`, com ou sem `.git`), e monta objetos canônicos do GitHub (`full_name`, `html_url`, `default_branch`, `private=False`, `owner={"login": owner}`), deduplicados por `full_name.lower()`.
  - **Aprovação permissiva de acesso**: `GET /repos/{owner}/{repo}` responde `200` para qualquer `owner`/`repo` válido, usando metadados de fixture (se houver), ou `default_branch` do `Project` correspondente no banco (se houver), ou `"main"` como fallback. Isso satisfaz `repo_access.require_dispatch_access()`, `check_access()` e `require_access()` sem tocar em `repo_access.py`.
  - **Labels e Issues**: `GET /repos/{owner}/{repo}/labels` retorna `[]` por padrão; `GET /search/issues` interpreta `q` gerado por `github_issues.build_query()` (`repo:owner/repo`, `"termo" in:title`, `label:"a","b"`), retornando `{"total_count": 0, "incomplete_results": false, "items": []}` por padrão ou filtrando/ordenando/paginando os itens declarados no arquivo opcional `AGENTIC_MOCK_GITHUB_FIXTURE`.
  - **Validação antecipada de fixture**: quando `AGENTIC_MOCK_GITHUB_FIXTURE` é definido, o JSON é validado com Pydantic já na criação/validação das settings (usando import tardio dentro do `@model_validator` de `config.py` para evitar import circular com `mock_github.py`, e leitura dinâmica por caminho de arquivo para não reter estado obsoleto entre testes), falhando cedo com mensagem clara se o caminho não existir ou o schema estiver incorreto.
- **Rationale**: Permite operar tanto fluxos de agentes em projetos existentes quanto o modal `Novo projeto` (`RepoPicker`) e a tela de importação de issues (`IssuesSourceScreen`), inclusive 100% offline, mantendo possibilidade de injetar cenários ricos de issues/repositórios para testes automatizados via JSON.
- **Alternatives considered**:
  - *Retornar erro ou lista fixa hardcoded de repositórios*: deixaria projetos reais do banco ausentes no seletor ou exigiria configuração manual obrigatória.

---

## R6. Redação de parâmetros OAuth nos logs de acesso

- **Decision**: Estender `RedactOAuthCallback` em `backend/app/main.py` para redigir também query strings de `/_mock/github/login/oauth/authorize?` no `uvicorn.access`, além do `/api/v1/auth/github/callback?` já redigido.
- **Rationale**: Preserva a invariante de segurança do ADR-0009 (nenhum `state`, `code` ou token em logs de acesso), mesmo em ambiente local.
- **Alternatives considered**:
  - *Redigir apenas no callback*: deixaria `state` e `code_challenge` visíveis na linha de log do `/authorize` local.
