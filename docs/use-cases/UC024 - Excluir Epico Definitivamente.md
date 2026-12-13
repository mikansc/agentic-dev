# UC024 - Excluir Épico Definitivamente

## 1. Visão Geral
- **ID:** UC024
- **Domínio:** Ciclo de Vida de Épicos
- **Objetivo:** Permitir que administradores excluam permanentemente um épico (ativo ou arquivado) após confirmação explícita do título, removendo seus cards, épico técnico, execuções e logs, enquanto preservam a trilha de auditoria de exclusão e o histórico de consumo financeiro/tokens.
- **Superfícies de Acesso:** Interface Web (`EpicActions` → `DeleteDialog`), API REST (`DELETE /api/v1/projects/{project_id}/epics/{epic_id}`). *(Fora da v1 do MCP.)*

## 2. Atores e Permissões
- **Ator Principal:** Administrador (usuário com permissão `epic.delete`).
- **Atores Secundários:** Local Runners (`WORKTREE_RELEASE`), Browser Clients (`EPIC_DELETED`).
- **Pré-condições de Permissão:** Exige estritamente `Permission.EPIC_DELETE` (`epic.delete`, concedida apenas a `admin`) e token `write` via Bearer; membros não veem o botão **Excluir** na interface e recebem `403 forbidden` na API.

## 3. Pré-condições
- Épico existe no projeto.
- Não há jobs ou cards do épico com execução pendente/em andamento (`_ensure_idle`).
- Usuário confirmou digitando exatamente o título do épico (`confirm_title`).

## 4. Pós-condições
- **Em caso de sucesso:**
  - Registro gravado em `epic_deletions` com `epic_id`, `project_id`, `title`, `deleted_by` e `deleted_by_id`.
  - Épico, épico técnico (`tech_rounds`, `tech_decisions`, `tech_decision_versions`), conversas técnicas (`DiscoverIdea` `kind = "technical"`), cards (`task_cards`), `agent_runs`, `agent_run_logs`, handoffs e `report_snapshot` removidos permanentemente.
  - Ideia de produto de origem (se houver) permanece preservada com `epic_id` desvinculado; registros de consumo em `usage_records` sobrevivem com `epic_id = NULL` (`ON DELETE SET NULL`).
  - Eventos `EPIC_DELETED` e `WORKTREE_RELEASE` emitidos; UI redireciona para `/projects/:id/epics`.
- **Em caso de falha:**
  - Nenhuma entidade removida.

## 5. Fluxo Principal
1. O administrador abre o épico e clica em **Excluir** em `EpicActions`, abrindo `DeleteDialog`.
2. O diálogo solicita que o administrador digite o título exato do épico para habilitar a confirmação.
3. O frontend envia `DELETE /api/v1/projects/{project_id}/epics/{epic_id}` com `{confirm_title}`.
4. O backend valida a permissão `epic.delete`, verifica se `confirm_title.strip() == epic.title.strip()` e confirma via `_ensure_idle` que não há trabalho ativo em andamento.
5. Na mesma transação, o backend grava o log permanente em `epic_deletions`, exclui explicitamente `AgentRun`, versões/decisões/rodadas técnicas, conversas técnicas vinculadas e o próprio `Epic` (cascateando cards e logs), e comita.
6. O backend transmite `EPIC_DELETED` aos navegadores conectados e `WORKTREE_RELEASE` aos runners para limpeza das worktrees do épico e dos cards removidos, retornando `204 No Content`.

## 6. Fluxos Alternativos
- **FA01 - Exclusão de épico arquivado:**
  1. Mesmo épicos já arquivados e somente leitura podem ser excluídos definitivamente por um administrador através deste fluxo (inclusive eliminando seu `report_snapshot`).

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `403 forbidden` | Usuário sem permissão `epic.delete` | Recusa operação. |
| `404 not_found` | Projeto ou épico inexistente | Informa erro de não encontrado. |
| `409 epic_busy` | Há cards ou runs do épico em execução/fila | Bloqueia exclusão retornando lista `active`. |
| `422 validation_error` | `confirm_title` não corresponde ao título do épico | Rejeita sem excluir. |

## 8. Regras de Negócio
- **RN01:** A exclusão de épico é a única ação destrutiva do fluxo restrita a administradores (`epic.delete`) e não está exposta no servidor MCP na v1.
- **RN02:** Registros em `usage_records` sobrevivem à exclusão do épico (`epic_id` torna-se `NULL` via `ON DELETE SET NULL`), garantindo integridade da contabilidade de custos do projeto.
- **RN03:** Apenas as conversas técnicas (`kind = "technical"`) são removidas com o épico; a conversa de produto original no Discover (`kind = "product"`) é preservada.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `DELETE /api/v1/projects/{project_id}/epics/{epic_id}`, WS `EPIC_DELETED`, `WORKTREE_RELEASE`.
- **Modelos / Tabelas Principais:** `epics`, `epic_deletions`, `task_cards`, `agent_runs`, `tech_rounds`, `tech_decisions`, `discover_ideas`, `usage_records`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/epics.py`, `backend/app/services/epic_archive.py`, `backend/app/models/epic_archive.py`, `frontend/src/components/epic/DeleteDialog.tsx`, `frontend/src/components/epic/EpicActions.tsx`.
- **Specs e ADRs Relacionados:** `specs/004-archive-delete-deliveries/spec.md`, `specs/004-archive-delete-deliveries/adr-0003-delivery-archive-and-permissions.md`, `specs/029-epics-replace-deliveries/spec.md`, `docs/adr/293c413e-D1-coluna-epic-id-em-usagerecord-com-fk-set.md`, `docs/adr/293c413e-D2-registro-de-consumo-sobrevive-a-exclusao.md`.
