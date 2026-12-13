# UC004 - Consultar Trilha de Auditoria de Acessos

## 1. Visão Geral
- **ID:** UC004
- **Domínio:** Autenticação, Usuários e Auditoria
- **Objetivo:** Permitir que administradores inspecionem o histórico cronológico e imutável de logins (bem-sucedidos e recusados), logouts, vínculos de conta GitHub e alterações administrativas em usuários.
- **Superfícies de Acesso:** Interface Web (`/settings/users`, aba **Auditoria**), API REST (`GET /api/v1/audit-events`).

## 2. Atores e Permissões
- **Ator Principal:** Administrador (usuário com permissão `users.manage`).
- **Atores Secundários:** Nenhum.
- **Pré-condições de Permissão:** Exige permissão `users.manage`; membros recebem `403 forbidden`.

## 3. Pré-condições
- Administrador autenticado na instância acessando a aba **Auditoria** em `/settings/users` ou consultando `GET /api/v1/audit-events`.

## 4. Pós-condições
- **Em caso de sucesso:** Lista paginada de eventos de auditoria retornada (mais recentes primeiro) com ator, alvo, tipo de evento, login GitHub envolvido, motivo (em recusas) e timestamp.
- **Em caso de falha:** Erro de permissão ou validação retornado sem expor eventos.

## 5. Fluxo Principal
1. O administrador acessa `/settings/users` e seleciona a aba **Auditoria**.
2. O componente `AuditLog` envia `GET /api/v1/audit-events` com parâmetros de paginação (`limit`, `offset`) e opcionalmente `user_id`.
3. O backend valida a permissão `users.manage` e consulta `audit_events` em ordem decrescente de ocorrência (`AuditEventPage` com `items` e `next_offset`).
4. A interface exibe os eventos cobrindo `login`, `login_refused` (com `reason`), `logout`, `account_linked`, `user_created`, `email_changed`, `role_changed`, `user_disabled`, `user_reactivated` e `root_created`.
5. O administrador navega pelas páginas ou filtra por usuário específico utilizando `next_offset`.

## 6. Fluxos Alternativos
- **FA01 - Filtro por usuário:**
  1. Ao passar `user_id` na query, o backend filtra apenas eventos em que aquele usuário figura como ator ou alvo.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `403 forbidden` | Usuário sem permissão `users.manage` | Acesso recusado. |
| `422 validation_error` | `limit` fora de `1..200` ou `offset < 0` ou `user_id` inválido | Retorna erro de validação dos parâmetros. |

## 8. Regras de Negócio
- **RN01:** Registros de auditoria são append-only; não há endpoints de edição ou exclusão para `audit_events`.
- **RN02:** Tentativas de login recusadas registram obrigatoriamente o motivo (`reason`) e o `github_login` informado pelo provedor OAuth, quando conhecido.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET /api/v1/audit-events`.
- **Modelos / Tabelas Principais:** `audit_events` (`AuditEventType`).
- **Arquivos de Referência no Código:** `backend/app/api/v1/users.py`, `backend/app/services/audit.py`, `backend/app/services/users.py`, `backend/app/models/audit_event.py`, `backend/app/schemas/audit.py`, `frontend/src/components/users/AuditLog.tsx`, `frontend/src/pages/UsersPage.tsx`.
- **Specs e ADRs Relacionados:** `specs/012-github-login/spec.md`, `specs/012-github-login/adr-0009-github-login.md`.
