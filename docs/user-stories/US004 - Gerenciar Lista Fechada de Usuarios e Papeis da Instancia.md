# US004 - Gerenciar Lista Fechada de Usuários e Papéis da Instância

## 1. Identificação e Enquadramento
- **ID:** US004
- **Épico / Domínio:** Autenticação, Usuários, Tokens e Configurações da Instância
- **Prioridade:** P1
- **Superfícies:** Interface Web (`/settings/users`, aba **Usuários**), API REST (`GET/POST /api/v1/users`, `PATCH /api/v1/users/{user_id}`, `POST /api/v1/users/{user_id}/deactivate`, `POST /api/v1/users/{user_id}/reactivate`)
- **Casos de Uso Relacionados:** [UC003](../use-cases/UC003%20-%20Gerenciar%20Usuarios%20e%20Papeis%20da%20Instancia.md)

## 2. História de Usuário
> **Como** administrador da instância,
> **Quero** cadastrar emails autorizados, atribuir papéis (`admin` ou `member`), ajustar cadastros pendentes e desativar ou reativar contas,
> **Para que** apenas pessoas autorizadas acessem a plataforma e contas bloqueadas percam acesso instantaneamente sem perder o histórico de auditoria.

## 3. Contexto e Motivação
- Uma instância self-hosted não deve aceitar cadastros abertos nem apagar usuários que criaram épicos, cards ou registros de consumo (`specs/012-github-login`, `backend/app/core/permissions.py`).
- A permissão granular `users.manage` isola operações de gestão de acesso dos membros comuns.

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Pré-autorização de novo usuário por email
- **Dado** um administrador autenticado na aba **Usuários** de `/settings/users`,
- **Quando** preenche um email único e escolhe o papel (`member` ou `admin`) e confirma em **Cadastrar usuário**,
- **Então** o backend normaliza o email em minúsculas, cria o usuário em `users` com status `pending`, registra `user_created` em `audit_events` e o exibe na tabela `UsersTable`.

### CA02 - Bloqueio imediato na desativação de usuário
- **Dado** um usuário ativo (que não seja o administrador raiz nem o próprio administrador logado),
- **Quando** o administrador aciona **Desativar**,
- **Então** o status passa para `disabled`, todas as sessões em `sessions` e todos os tokens em `personal_access_tokens` desse usuário são encerrados/revogados imediatamente, o evento `user_disabled` é auditado e conexões WebSocket ligadas aos seus tokens de runner são encerradas no ciclo seguinte.

### CA03 - Reativação e edição de papel ou email pendente
- **Dado** um usuário existente,
- **Quando** o administrador altera o papel via `PATCH /api/v1/users/{user_id}`, edita o email enquanto o status ainda é `pending` (sem `github_id`) ou aciona **Reativar** em um usuário `disabled`,
- **Então** as alterações são persistidas com registro correspondente (`email_changed`, `role_changed`, `user_reactivated`) em `audit_events`.

## 5. Regras e Restrições de Negócio
- **RN01:** Registros em `users` nunca são removidos fisicamente para preservar integridade referencial e autoria histórica.
- **RN02:** O administrador raiz (`is_root = true`, originado de `AGENTIC_ROOT_ADMIN_EMAIL`) é protegido contra rebaixamento de papel e contra desativação (`409 root_protected`).
- **RN03:** Após o primeiro login com vínculo de `github_id`, o campo email torna-se imutável (`409 email_locked`).
- **RN04:** Um administrador não pode desativar a própria conta (`409 self_deactivation`).

## 6. Cenários de Borda e Segurança
- **CB01 - Acesso por usuário membro:** Membros sem `users.manage` veem mensagem restritiva na UI e recebem `403 forbidden` em qualquer rota `/api/v1/users*`.
- **CB02 - Duplicidade de email:** Tentativa de cadastrar ou renomear para email já existente retorna `409 conflict`.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Criação, edição condicional, desativação com revogação de sessões/PATs, reativação, proteção de root/self-deactivation e bloqueio de membro.
- **Referências no Código:** `backend/app/api/v1/users.py`, `backend/app/services/users.py`, `backend/app/core/permissions.py`, `backend/app/models/user.py`, `frontend/src/pages/UsersPage.tsx`, `frontend/src/components/users/UserForm.tsx`, `frontend/src/components/users/UsersTable.tsx`.
- **Specs e ADRs Associados:** `specs/012-github-login/spec.md`, `specs/012-github-login/adr-0009-github-login.md`.
