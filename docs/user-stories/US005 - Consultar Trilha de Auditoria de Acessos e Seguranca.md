# US005 - Consultar Trilha de Auditoria de Acessos e Segurança

## 1. Identificação e Enquadramento
- **ID:** US005
- **Épico / Domínio:** Autenticação, Usuários, Tokens e Configurações da Instância
- **Prioridade:** P2
- **Superfícies:** Interface Web (`/settings/users`, aba **Auditoria**), API REST (`GET /api/v1/audit-events`)
- **Casos de Uso Relacionados:** [UC004](../use-cases/UC004%20-%20Consultar%20Trilha%20de%20Auditoria%20de%20Acessos.md)

## 2. História de Usuário
> **Como** administrador da instância,
> **Quero** consultar a linha do tempo imutável de logins, recusas de acesso, logouts e alterações de usuários,
> **Para que** eu possa investigar tentativas não autorizadas, diagnosticar problemas de login de membros e comprovar quem alterou permissões.

## 3. Contexto e Motivação
- Em ambientes com lista fechada de emails e tokens de execução local, administradores precisam de rastreabilidade clara sobre quem tentou entrar na instância e o motivo exato de bloqueios (`specs/012-github-login`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Listagem cronológica de eventos de auditoria
- **Dado** um administrador com permissão `users.manage` acessando a aba **Auditoria** em `/settings/users`,
- **Quando** a aba carrega `GET /api/v1/audit-events`,
- **Então** os eventos (`login`, `login_refused`, `logout`, `account_linked`, `user_created`, `email_changed`, `role_changed`, `user_disabled`, `user_reactivated`, `root_created`) são exibidos do mais recente para o mais antigo com paginação via `limit`/`offset` (`next_offset`).

### CA02 - Diagnóstico de tentativas recusadas e filtro por usuário
- **Dado** tentativas de login recusadas ou necessidade de auditar uma conta específica,
- **Quando** o administrador inspeciona os eventos ou filtra por `user_id`,
- **Então** o backend retorna apenas eventos nos quais aquele usuário participou como ator ou alvo, exibindo `reason` e `github_login` informado em recusas.

## 5. Regras e Restrições de Negócio
- **RN01:** A tabela `audit_events` é estritamente *append-only*, não havendo operações de edição ou exclusão expostas.
- **RN02:** Apenas usuários com permissão `users.manage` acessam `/api/v1/audit-events` (`403 forbidden` para membros).

## 6. Cenários de Borda e Segurança
- **CB01 - Parâmetros de paginação fora do intervalo (`422 validation_error`):** Valores de `limit` fora de `1..200`, `offset < 0` ou `user_id` malformado são rejeitados pela validação de schema.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Exibição paginada na UI, suporte a filtro por `user_id`, preservação append-only e bloqueio de leitura para membros.
- **Referências no Código:** `backend/app/api/v1/users.py`, `backend/app/services/audit.py`, `backend/app/models/audit_event.py`, `backend/app/schemas/audit.py`, `frontend/src/components/users/AuditLog.tsx`, `frontend/src/pages/UsersPage.tsx`.
- **Specs e ADRs Associados:** `specs/012-github-login/spec.md`, `specs/012-github-login/adr-0009-github-login.md`.
