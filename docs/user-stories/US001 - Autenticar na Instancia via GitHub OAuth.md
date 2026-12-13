# US001 - Autenticar na Instância via GitHub OAuth

## 1. Identificação e Enquadramento
- **ID:** US001
- **Épico / Domínio:** Autenticação, Usuários, Tokens e Configurações da Instância
- **Prioridade:** P1
- **Superfícies:** Interface Web (`/login`), API REST (`GET /api/v1/auth/github/login`, `GET /api/v1/auth/github/callback`, `GET /api/v1/me`)
- **Casos de Uso Relacionados:** [UC001](../use-cases/UC001%20-%20Autenticar%20Usuario%20via%20GitHub%20OAuth.md)

## 2. História de Usuário
> **Como** pessoa desenvolvedora pré-cadastrada (administrador ou membro),
> **Quero** entrar no Agentic Dev usando minha conta do GitHub via OAuth com PKCE,
> **Para que** eu acesse meus projetos e recursos com sessão segura sem precisar criar ou gerenciar senhas locais.

## 3. Contexto e Motivação
- A plataforma adota autenticação fechada por lista de emails autorizados controlada por administradores (`specs/012-github-login`).
- Além de eliminar cadastro público e senhas locais, o fluxo OAuth armazena autorizações do GitHub cifradas com Fernet para permitir consulta de repositórios e importação de issues em nome do usuário autenticado.

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Primeiro acesso de administrador raiz ou usuário pendente
- **Dado** que o usuário possui cadastro com status `pending` em `users` e um email verificado (`verified == true`) no GitHub correspondente ao email cadastrado,
- **Quando** clica em **Entrar com GitHub** em `/login`, conclui a autorização no GitHub App e retorna ao callback,
- **Então** `github_id`, `github_login`, `name` e `avatar_url` são gravados, o status muda para `active`, os eventos `account_linked` e `login` são registrados em `audit_events`, uma sessão HTTP-only válida por 14 dias é criada e o navegador redireciona para `/`.

### CA02 - Login recorrente com preservação de destino e troca de email no GitHub
- **Dado** um usuário `active` já vinculado por `github_id` que tentou acessar diretamente `/projects/<id>/board`,
- **Quando** conclui o login via `/api/v1/auth/github/login?next=/projects/<id>/board`,
- **Então** o sistema identifica a conta prioritariamente pelo `github_id` (mesmo que o email no GitHub tenha mudado) e redireciona de volta à rota solicitada em `next`.

### CA03 - Recusa de email não autorizado ou usuário desativado
- **Dado** uma conta do GitHub cujos emails verificados não constam na instância (ou pertencem a usuário `disabled`),
- **Quando** o callback processa a autorização,
- **Então** nenhuma sessão é criada, o cookie temporário OAuth é limpo, `login_refused` é gravado com o motivo e a tela `/login` exibe erro claro (`email_not_authorized` ou `user_disabled`).

## 5. Regras e Restrições de Negócio
- **RN01:** Não existe cadastro público nem login com senha; somente usuários pré-cadastrados (ou o administrador raiz de `AGENTIC_ROOT_ADMIN_EMAIL`) podem entrar.
- **RN02:** Emails retornados pelo GitHub sem confirmação (`verified == false`) são ignorados na associação inicial de conta.
- **RN03:** O parâmetro `next` passa por sanitização para aceitar apenas caminhos relativos internos, bloqueando *open redirect* (`//`, `\\` ou esquema externo).
- **RN04:** A sessão tem expiração de 14 dias sem uso, renovada por janela deslizante a cada acesso autenticado.

## 6. Cenários de Borda e Segurança
- **CB01 - Conflito de conta GitHub (`github_account_mismatch`):** Se o email corresponder a usuário que já possui outro `github_id` vinculado, o acesso é recusado com evento de auditoria mantendo a identidade original protegida.
- **CB02 - Cookie OAuth ausente, adulterado ou `state` expirado (`state_invalid`):** A comparação de `state` em tempo constante e validação de PKCE abortam o login sem criar sessão.
- **CB03 - Usuário já autenticado acessando `/login`:** `LoginPage` detecta sessão válida em `/api/v1/me` e redireciona imediatamente para `next` ou `/`.
- **CB04 - Redação de logs HTTP:** Parâmetros sensíveis (`code`, `state`, PKCE) no callback são mascarados pelo filtro `RedactOAuthCallback`.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Login ponta a ponta com criação de sessão HTTP-only, persistência cifrada em `github_authorizations`, auditoria de `login`/`login_refused` e proteção contra `next` externo.
- **Referências no Código:** `backend/app/api/v1/auth.py`, `backend/app/services/auth_login.py`, `backend/app/services/github_auth.py`, `backend/app/services/sessions.py`, `backend/app/core/auth.py`, `frontend/src/pages/LoginPage.tsx`.
- **Specs e ADRs Associados:** `specs/012-github-login/spec.md`, `specs/012-github-login/adr-0009-github-login.md`.
