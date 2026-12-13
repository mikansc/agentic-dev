# UC003 - Gerenciar Usuários e Papéis da Instância

## 1. Visão Geral
- **ID:** UC003
- **Domínio:** Autenticação, Usuários e Auditoria
- **Objetivo:** Permitir que administradores controlem a lista fechada de usuários autorizados a acessar a instância, definindo papéis (`admin` ou `member`), editando emails de usuários pendentes e desativando ou reativando contas sem excluir registros históricos.
- **Superfícies de Acesso:** Interface Web (`/settings/users`, aba **Usuários**), API REST (`GET/POST /api/v1/users`, `PATCH /api/v1/users/{user_id}`, `POST /api/v1/users/{user_id}/deactivate`, `POST /api/v1/users/{user_id}/reactivate`).

## 2. Atores e Permissões
- **Ator Principal:** Administrador (usuário com papel `admin` e permissão `users.manage`).
- **Atores Secundários:** Usuário alvo, Sistema de Sessões, Tokens e Runners.
- **Pré-condições de Permissão:** Todas as rotas de `/api/v1/users*` exigem permissão `users.manage` (administradores) e token com escopo `write` (quando via Bearer). Membros sem `users.manage` recebem `403 forbidden` na API e veem mensagem restritiva na tela.

## 3. Pré-condições
- Administrador autenticado na instância e acessando `/settings/users` ou API `/api/v1/users`.

## 4. Pós-condições
- **Em caso de sucesso:**
  - Cadastro criado (`status = pending`), atualizado, desativado (`status = disabled`) ou reativado (`status = active` ou `pending` conforme vínculo prévio).
  - Na desativação, todas as sessões e todos os Personal Access Tokens (`agd_pat_...`) do usuário são encerrados/revogados imediatamente.
  - Eventos correspondentes (`user_created`, `email_changed`, `role_changed`, `user_disabled`, `user_reactivated`) gravados em `audit_events`.
- **Em caso de falha:**
  - Nenhuma alteração aplicada ao usuário; regras de proteção do root e auto-desativação preservadas.

## 5. Fluxo Principal
1. O administrador acessa **Configurações → Usuários e auditoria** (`/settings/users`), aba **Usuários**.
2. A página consulta `GET /api/v1/users` e exibe o formulário **Cadastrar usuário** e a tabela `UsersTable` com email, conta GitHub vinculada (quando existir), papel (`admin` / `member`) e status (`pending` / `active` / `disabled`).
3. Para autorizar uma nova pessoa, o administrador informa o email do GitHub e escolhe o papel (`member` ou `admin`) e envia `POST /api/v1/users`.
4. O backend normaliza o email (lowercase/trim), cria o registro em `users` com `status = pending` (sem enviar email externo), grava `user_created` em `audit_events`, comita e retorna `201 Created`.
5. Para editar email (enquanto `pending`) ou alterar papel de um usuário existente, o administrador aciona a edição via `PATCH /api/v1/users/{user_id}`; o backend grava `email_changed` e/ou `role_changed` em `audit_events`.
6. Para bloquear um usuário existente, o administrador aciona **Desativar** (`POST /api/v1/users/{user_id}/deactivate`), marcando `status = disabled`, encerrando sessões em `sessions`, revogando todos os tokens em `personal_access_tokens` e gravando `user_disabled`.
7. Para restaurar acesso, o administrador aciona **Reativar** (`POST /api/v1/users/{user_id}/reactivate`), gravando `user_reactivated`.

## 6. Fluxos Alternativos
- **FA01 - Paginação na listagem via API:**
  1. `GET /api/v1/users` aceita `limit` (1 a 500, padrão 100) e `offset` (padrão 0).
- **FA02 - Acesso sem permissão `users.manage`:**
  1. Na UI, se `me` não possuir `users.manage`, `UsersPage` não carrega os endpoints de administração e exibe `"Apenas administradores podem gerenciar usuários."`.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `403 forbidden` | Usuário sem permissão `users.manage` ou token com escopo `read` | Recusa a operação sem expor ou alterar dados. |
| `404 not_found` | `user_id` inexistente | Retorna erro de usuário não encontrado. |
| `409 conflict` | Tentativa de criar ou alterar para email já cadastrado | Recusa duplicidade de email. |
| `409 email_locked` | Tentativa de editar email de usuário que já concluiu primeiro login (`github_id` vinculado) | Bloqueia alteração de email pois a identidade já é vinculada ao GitHub. |
| `409 root_protected` | Tentativa de rebaixar papel ou desativar o administrador raiz (`is_root`) | Protege o administrador raiz contra rebaixamento ou desativação. |
| `409 self_deactivation` | Administrador tenta desativar a própria conta | Impede auto-desativação com erro `self_deactivation`. |

## 8. Regras de Negócio
- **RN01:** Usuários nunca são excluídos da tabela `users` para preservar integridade referencial e autoria histórica em épicos, cards, auditoria e consumo.
- **RN02:** O administrador raiz (`AGENTIC_ROOT_ADMIN_EMAIL`, `is_root = true`) é criado automaticamente na inicialização caso não exista administrador e não pode ser rebaixado nem desativado.
- **RN03:** O email do usuário só pode ser alterado enquanto ele ainda não realizou o primeiro login (`status == pending` e sem `github_id` vinculado).
- **RN04:** Desativar um usuário revoga instantaneamente seus tokens pessoais (incluindo tokens de `runner`, derrubando sessões WebSocket conectadas no próximo ciclo do monitor de heartbeat) e encerra sessões ativas do navegador.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET /api/v1/users`, `POST /api/v1/users`, `PATCH /api/v1/users/{user_id}`, `POST /api/v1/users/{user_id}/deactivate`, `POST /api/v1/users/{user_id}/reactivate`.
- **Modelos / Tabelas Principais:** `users`, `sessions`, `personal_access_tokens`, `audit_events`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/users.py`, `backend/app/services/users.py`, `backend/app/core/permissions.py`, `backend/app/models/user.py`, `frontend/src/pages/UsersPage.tsx`, `frontend/src/components/users/UserForm.tsx`, `frontend/src/components/users/UsersTable.tsx`.
- **Specs e ADRs Relacionados:** `specs/012-github-login/spec.md`, `specs/012-github-login/adr-0009-github-login.md`.
