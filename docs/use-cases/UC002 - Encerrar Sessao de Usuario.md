# UC002 - Encerrar Sessão de Usuário

## 1. Visão Geral
- **ID:** UC002
- **Domínio:** Autenticação, Usuários e Auditoria
- **Objetivo:** Encerrar de forma segura e idempotente a sessão autenticada do usuário no navegador, invalidando o registro no banco e removendo o cookie de sessão.
- **Superfícies de Acesso:** Interface Web (menu do avatar na navbar → **Sair**), API REST (`POST /api/v1/auth/logout`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (qualquer papel).
- **Atores Secundários:** Sistema de Sessões e Auditoria.
- **Pré-condições de Permissão:** Requisição via sessão web deve informar cabeçalho `Origin` pertencente a `settings.allowed_origins` para proteção contra CSRF.

## 3. Pré-condições
- Usuário está conectado na interface web (menu `UserMenu` visível na navbar) ou envia `POST /api/v1/auth/logout` com `Origin` permitido.

## 4. Pós-condições
- **Em caso de sucesso:**
  - Registro da sessão correspondente ao cookie é encerrado/removido no banco de dados.
  - Evento `logout` é registrado em `audit_events` quando havia sessão válida.
  - Cabeçalho `Set-Cookie` limpa o cookie de sessão no navegador.
  - Cache do TanStack Query é limpo no frontend e usuário é redirecionado para `/login`.
- **Em caso de falha:**
  - Origem não permitida retorna `403` sem alterar a sessão; no frontend, mesmo que a chamada de logout falhe após tentativa, o estado local é limpo e redireciona para `/login`.

## 5. Fluxo Principal
1. O usuário abre o menu do avatar na barra superior (`UserMenu`) e clica em **Sair**.
2. O frontend envia `POST /api/v1/auth/logout` com credenciais de cookie e cabeçalho `Origin`.
3. O backend valida se o cabeçalho `Origin` normalizado está na lista `settings.allowed_origins`.
4. O backend lê o cookie `SESSION_COOKIE`, invalida a sessão no serviço `sessions`, registra o evento de auditoria `logout` (quando aplicável) e comita a transação.
5. O backend responde `204 No Content` com `Set-Cookie` expirando o cookie de sessão.
6. O frontend executa `queryClient.clear()` e redireciona o navegador para `/login`.

## 6. Fluxos Alternativos
- **FA01 - Logout idempotente sem cookie válido:**
  1. Se o cookie de sessão já expirou ou foi removido, `auth_login.logout` conclui sem erro e o endpoint ainda retorna `204 No Content` limpando o cookie.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `403 forbidden` | Cabeçalho `Origin` ausente ou fora de `settings.allowed_origins` | Recusa a requisição com `"Request origin not allowed"`, impedindo logout forçado por terceiros (CSRF). |

## 8. Regras de Negócio
- **RN01:** A operação de logout usa exatamente a mesma verificação de `Origin` exigida pelas demais rotas de escrita autenticadas por cookie (`AuthMiddleware`).
- **RN02:** Encerrar a sessão do navegador não revoga Personal Access Tokens (`agd_pat_...`) nem desconecta máquinas de Local Runner do usuário.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `POST /api/v1/auth/logout`.
- **Modelos / Tabelas Principais:** `sessions`, `audit_events`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/auth.py`, `backend/app/services/auth_login.py`, `backend/app/services/sessions.py`, `backend/app/core/cookies.py`, `frontend/src/components/auth/UserMenu.tsx`.
- **Specs e ADRs Relacionados:** `specs/012-github-login/spec.md`, `specs/012-github-login/adr-0009-github-login.md`.
