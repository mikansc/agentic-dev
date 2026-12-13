# UC001 - Autenticar Usuário via GitHub OAuth

## 1. Visão Geral
- **ID:** UC001
- **Domínio:** Autenticação, Usuários e Auditoria
- **Objetivo:** Autenticar pessoas pré-autorizadas na instância usando sua conta do GitHub via GitHub App (OAuth com PKCE) e estabelecer sessão persistente no navegador, mantendo também suporte opcional a simulador local para desenvolvimento e automação por IA.
- **Superfícies de Acesso:** Interface Web (`/login`), API REST (`GET /api/v1/auth/github/login`, `GET /api/v1/auth/github/callback`, `GET /api/v1/me`), Simulador Local (`/_mock/github`, quando habilitado em loopback).

## 2. Atores e Permissões
- **Ator Principal:** Usuário (administrador ou membro pré-cadastrado na instância).
- **Atores Secundários:** GitHub App / GitHub OAuth API (ou Simulador Local do GitHub), Sistema de Sessões e Auditoria.
- **Pré-condições de Permissão:** Rotas `/api/v1/auth/github/*` são públicas (isentas de autenticação no `AuthMiddleware`); o acesso efetivo exige usuário previamente cadastrado com email verificado no GitHub (sem cadastro público).

## 3. Pré-condições
- A instância está configurada com `AGENTIC_PUBLIC_URL`, `AGENTIC_ROOT_ADMIN_EMAIL`, `AGENTIC_GITHUB_CLIENT_ID`, `AGENTIC_GITHUB_CLIENT_SECRET`, `AGENTIC_GITHUB_APP_SLUG` e `AGENTIC_TOKEN_ENCRYPTION_KEY`.
- No primeiro boot sem administradores, o sistema garantiu a criação automática do administrador raiz (`AGENTIC_ROOT_ADMIN_EMAIL`).
- O usuário possui cadastro em `users` com status `pending` ou `active` (ou já possui `github_id` vinculado).

## 4. Pós-condições
- **Em caso de sucesso:**
  - Cookie HTTP-only de sessão criado (`sessions`), válido por 14 dias sem uso e renovável a cada acesso.
  - No primeiro login de usuário `pending`, `github_id`, `github_login`, `name` e `avatar_url` são gravados, o status passa a `active` e o evento `account_linked` é registrado.
  - Tokens OAuth do GitHub (`access_token`, `refresh_token`) são armazenados cifrados com Fernet em `github_authorizations`.
  - Evento `login` registrado em `audit_events` e navegador redirecionado para `next` (sanitizado) ou `/`.
- **Em caso de falha:**
  - Nenhuma sessão é criada; cookie temporário OAuth é limpo.
  - Evento `login_refused` é gravado em `audit_events` com `reason` e `github_login` (quando disponível).
  - Navegador é redirecionado para `/login?error=<reason>`.

## 5. Fluxo Principal
1. O usuário não autenticado acessa qualquer rota protegida e é redirecionado para `/login` (com query `next` opcional) ou abre `/login` diretamente.
2. O usuário clica em **Entrar com GitHub**, disparando `GET /api/v1/auth/github/login?next=<caminho>`.
3. O backend gera `state` aleatório (32 bytes URL-safe) e par PKCE (`verifier`, `challenge`), cifra `{state, verifier, next}` no cookie temporário de fluxo (`OAUTH_COOKIE`) e redireciona (`302`) para a URL de autorização do GitHub App.
4. O usuário autoriza o aplicativo no GitHub, que redireciona para `GET /api/v1/auth/github/callback?code=...&state=...`.
5. O backend valida `code`, `state` e decifra `OAUTH_COOKIE` respeitando o TTL do fluxo e comparando `state` em tempo constante.
6. O backend troca `code` + `verifier` por tokens OAuth no GitHub e consulta o perfil (`get_user`) e os emails (`get_emails`) da conta GitHub.
7. O backend localiza o usuário por `github_id` (caso já vinculado) ou busca usuário único pelo conjunto de emails **verificados** (`verified == true`) do GitHub.
8. O backend atualiza `github_id`, `github_login`, `name`, `avatar_url`, `status = active` e `last_login_at`, salva tokens cifrados em `github_authorizations`, cria registro de sessão em `sessions`, registra `account_linked` (se primeiro vínculo) e `login` em `audit_events` e efetua commit.
9. O callback limpa o cookie temporário OAuth, grava o cookie de sessão e redireciona (`302`) para `next` (ou `/`).
10. A SPA consulta `GET /api/v1/me` para carregar identidade, papel e permissões (`epic.delete`, `settings.manage`, `users.manage`).

## 6. Fluxos Alternativos
- **FA01 - Login via Simulador Local do GitHub (`AGENTIC_MOCK_GITHUB=true`):**
  1. Em ambiente estritamente local (`AGENTIC_PUBLIC_URL` apontando para `localhost`, `127.0.0.1` ou `::1`), o backend monta `/_mock/github`.
  2. Ao clicar em **Entrar com GitHub** em `/login`, o navegador é redirecionado para `/_mock/github/login/oauth/authorize`, que aprova imediatamente sem acessar `github.com` e redireciona ao callback padrão preservando `state` e PKCE.
  3. O simulador representa o administrador raiz por padrão (ou o usuário de `AGENTIC_MOCK_GITHUB_EMAIL`), reutilizando seu `github_id` real caso já vinculado; caso tenha usado vínculo temporário de simulação, esse vínculo é limpo automaticamente se a instância reiniciar depois com `AGENTIC_MOCK_GITHUB=false`.
- **FA02 - Usuário já autenticado acessa `/login`:**
  1. A `LoginPage` consulta `GET /api/v1/me`; havendo usuário válido, redireciona imediatamente via `<Navigate replace to={next} />`.
- **FA03 - Sanitização de redirecionamento (`next`):**
  1. Caminhos ausentes, com esquema externo, `//` ou `\\` são descartados e substituídos por `/` para evitar *open redirect*.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `302 -> /login?error=cancelled` | Usuário cancela autorização no GitHub (`error=access_denied`) | Limpa cookie OAuth e exibe `"Login cancelado."`. |
| `302 -> /login?error=github_error` | Erro do GitHub ou falha de comunicação ao trocar código/ler perfil | Registra `login_refused` e exibe erro de comunicação com o GitHub. |
| `302 -> /login?error=state_invalid` | Cookie OAuth ausente, expirado, adulterado ou `state`/`code` inválido | Registra `login_refused` e solicita tentar novamente. |
| `302 -> /login?error=email_not_authorized` | Nenhum email verificado no GitHub corresponde a usuário cadastrado | Registra `login_refused` e informa que o email não está autorizado. |
| `302 -> /login?error=user_disabled` | Usuário encontrado está com status `disabled` | Registra `login_refused` e bloqueia entrada informando conta desativada. |
| `302 -> /login?error=github_account_mismatch` | Email corresponde a usuário já vinculado a outra conta GitHub (ou colisão concorrente) | Registra `login_refused` e orienta entrar com a conta original. |
| `302 -> /login?error=multiple_matches` | Mais de um cadastro local corresponde aos emails verificados da conta | Registra `login_refused` e orienta procurar administrador. |
| Falha no boot da aplicação | `AGENTIC_MOCK_GITHUB=true` com `AGENTIC_PUBLIC_URL` fora de loopback | Aplicação recusa iniciar na inicialização por segurança. |

## 8. Regras de Negócio
- **RN01:** Não existe cadastro público nem autenticação por senha; somente administradores pré-cadastram emails autorizados.
- **RN02:** O vínculo inicial considera exclusivamente emails marcados como verificados (`verified`) no GitHub; após o primeiro login, o usuário passa a ser reconhecido por `github_id` mesmo que mude de email no GitHub.
- **RN03:** Parâmetros sensíveis (`code`, `state`, PKCE) do callback OAuth e `/_mock/github` são mascarados nos logs de acesso do Uvicorn pelo filtro `RedactOAuthCallback`.
- **RN04:** A sessão expira após 14 dias de inatividade e é renovada por janela deslizante a cada acesso autenticado.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET /api/v1/auth/github/login`, `GET /api/v1/auth/github/callback`, `GET /api/v1/me`, `GET /_mock/github/login/oauth/authorize`.
- **Modelos / Tabelas Principais:** `users`, `sessions`, `github_authorizations`, `audit_events`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/auth.py`, `backend/app/services/auth_login.py`, `backend/app/services/github_auth.py`, `backend/app/services/sessions.py`, `backend/app/services/mock_github.py`, `backend/app/core/auth.py`, `backend/app/main.py`, `frontend/src/pages/LoginPage.tsx`.
- **Specs e ADRs Relacionados:** `specs/012-github-login/spec.md`, `specs/012-github-login/adr-0009-github-login.md`, `specs/036-local-github-mock/spec.md`, `specs/036-local-github-mock/adr-0023-local-github-mock.md`.
