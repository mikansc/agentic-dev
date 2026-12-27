# UC022 - Acompanhar Progresso e Concluir Épico pelo Card Controlador

## 1. Visão Geral
- **ID:** UC022
- **Domínio:** Ciclo de Vida de Épicos
- **Objetivo:** Acompanhar o progresso agregado dos cards filhos vinculados ao épico em múltiplos quadros Kanban e concluir o épico de forma transacional quando o seu card controlador (`type = "epic"`) entra na coluna final (`production`) sem pendências.
- **Superfícies de Acesso:** Interface Web (`/projects/:projectId/epics/:epicId/tarefas`, `EpicHeader`, `TasksTab`, `Board`), API REST (`GET /api/v1/projects/{project_id}/epics/{epic_id}/progress`, `GET /api/v1/epics/{epic_id}/cards`, `POST /api/v1/cards/{card_id}/move`, `POST /api/v1/cards/{card_id}/archive`), MCP (`get_epic`, `list_epic_cards`, `move_card`, `archive_card`), WebSocket (`/ws/clients`, `/ws/runners`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (membro ou administrador).
- **Atores Secundários:** Orquestrador (`validate_epic_completion`, `archive_card`), Browser Clients (`CARD_UPDATED`, `EPIC_UPDATED`), Local Runners (`WORKTREE_RELEASE`).
- **Pré-condições de Permissão:** Leitura aberta a qualquer usuário autenticado; movimentação ou arquivamento do card controlador exige usuário autenticado (escopo `write` em PAT/MCP).

## 3. Pré-condições
- Para acompanhamento de progresso: épico existente no projeto.
- Para conclusão do épico:
  - Card controlador `type = "epic"` vinculado ao épico (`epic_id IS NOT NULL`).
  - Épico em `status = "executing"`.
  - Zero cards filhos (`TaskCard.epic_id == epic.id`, `type != "epic"`) com `is_archived = false`.

## 4. Pós-condições
- **Em caso de sucesso:**
  - Card controlador `type = "epic"` arquivado (`is_archived = true`, `archived_at = utcnow()`, `status = "success"`).
  - Épico atualizado na mesma transação para `status = "completed"` (**Concluído**) com `completed_at = utcnow()`.
  - Worktree local do épico liberada nos runners (`release_worktree(epic.project_id, "epic", epic.id)` via `WORKTREE_RELEASE`).
  - Eventos `CARD_UPDATED` e `EPIC_UPDATED` emitidos.
- **Em caso de falha / bloqueio:**
  - Nenhuma alteração persistida; `409 epic_completion_blocked` é retornado e o movimento otimista no Kanban é revertido.

## 5. Fluxo Principal
1. Na aba **Tarefas** (`TasksTab`) do épico, o usuário acompanha a barra de progresso (`cards_done / cards_total`), a tabela **Cards por coluna** agrupada por quadro/coluna e a tabela **Cards por repositório** (`GET .../progress`, `by_column` e `by_repository`, filtrando `type != "epic"`), a lista **PRs de feature** (um por repositório preparado, com o estado) e acessa links diretos para o Kanban filtrado por `?epic=<epicId>`. O `EpicHeader` liga a feature branch e o PR de cada repositório preparado.
2. À medida que cada card filho do épico chega à coluna final (`production`): se o repositório do card tem a feature branch do épico, seu PR é mergeado nela (`UC027`); senão o PR do card aponta para a branch base do repositório e o card é apenas arquivado.
3. Quando todos os cards filhos foram concluídos/arquivados e o épico está em `executing`, o usuário move o card controlador `type = "epic"` para a coluna final (`production`) via Kanban (`POST /api/v1/cards/{card_id}/move`) ou aciona `POST /api/v1/cards/{card_id}/archive`.
4. Antes de alterar a coluna, `orchestrator.move_card` (e `orchestrator.archive_card`) executa a validação de conclusão do épico (`validate_epic_completion`), confirmando `epic.status == "executing"` e zero cards filhos com `is_archived = false`.
5. Sem disparar agentes (`card.type == "epic"` nunca entra em `trigger_column`), `archive_card` arquiva o card controlador e marca o épico como `status = "completed"` (`completed_at = utcnow()`) na mesma transação.
6. Após o commit, o backend transmite `CARD_UPDATED` e `EPIC_UPDATED` e envia `WORKTREE_RELEASE` para limpar a worktree `/epics/<epic_id>` nos runners.

## 6. Fluxos Alternativos
- **FA01 - Card `type = "epic"` legado sem vínculo (`epic_id IS NULL`):**
  1. Cards `type = "epic"` não podem ser criados nem editados sem `epic_id` válido (`UC026`); eventuais registros legados sem épico vinculado são apenas arquivados normalmente ao entrar em `production`, sem alterar nenhum épico.
- **FA02 - Card controlador excluído no Backlog e substituição manual:**
  1. Enquanto o épico não estiver `completed` nem arquivado, se o card controlador tiver sido excluído no Backlog, o usuário pode criar ou vincular manualmente outro card `type = "epic"` (`UC026`) para concluir o épico posteriormente.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `404 not_found` | Épico ou card não pertence ao projeto ou não existe | Retorna `404`. |
| `409 epic_completion_blocked` | Mover/arquivar card controlador para `production` com `epic.status != "executing"` | Bloqueia transição antes de alterar coluna e informa estado atual do épico. |
| `409 epic_completion_blocked` | Mover/arquivar card controlador para `production` com cards filhos não arquivados | Bloqueia transição informando quantos cards filhos ainda estão ativos. |

## 8. Regras de Negócio
- **RN01:** `card_counts` (`cards_total`, `cards_done`) e `progress` (`by_column`) contabilizam exclusivamente cards filhos (`type != "epic"`), enquanto `EpicRead.cards` e `GET /epics/{epic_id}/cards` incluem o card controlador para identificação de quadro/coluna.
- **RN02:** O PR de feature e seu estado ficam por repositório em `epic_repositories` (`feature_pr_url`, `feature_pr_state`) e são expostos em `EpicSummary.feature_prs` e `EpicRead.repositories`; o estado permanece leitura histórica/passiva (`"open"` quando o PR draft é criado na preparação), sem polling de merge no GitHub.
- **RN04:** O card parte da feature branch e abre PR para ela só quando o repositório do card já tem a branch do épico; o merge na feature branch ao chegar em `production` vale só nesse caso, e o conflito devolve o card citando a branch e o repositório (`backend/app/services/orchestrator.py:982`, `backend/tests/test_epic_repositories.py::test_a_card_starts_from_the_feature_branch_only_in_a_prepared_repository`, `backend/tests/test_epic_repositories.py::test_a_merge_conflict_cites_the_branch_of_the_cards_repository`).
- **RN05:** `EpicProgress.by_repository` conta os cards filhos por repositório do card (`backend/app/services/epic_repositories.py`, `backend/tests/test_epic_repositories.py::test_progress_counts_the_cards_per_repository`).
- **RN03:** Ao concluir (`completed`), o backend envia `WORKTREE_RELEASE` para limpar a worktree `<data-dir>/worktrees/<project_id>/epics/<epic_id>` nos runners, preservando branches remotas e histórico.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET /api/v1/projects/{project_id}/epics/{epic_id}/progress`, `GET /api/v1/epics/{epic_id}/cards`, `POST /api/v1/cards/{card_id}/move`, `POST /api/v1/cards/{card_id}/archive`, MCP `get_epic`, `list_epic_cards`, `move_card`, `archive_card`, WS `CARD_UPDATED`, `EPIC_UPDATED`, `WORKTREE_RELEASE`.
- **Modelos / Tabelas Principais:** `epics`, `epic_repositories`, `task_cards`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/epics.py`, `backend/app/services/epics.py`, `backend/app/services/epic_repositories.py`, `backend/app/services/orchestrator.py`, `backend/app/services/errors.py`, `backend/alembic/versions/0036_epic_control_cards.py`, `frontend/src/components/epic/TasksTab.tsx`, `frontend/src/components/epic/EpicHeader.tsx`, `frontend/src/components/kanban/Board.tsx`.
- **Specs e ADRs Relacionados:** `specs/029-epics-replace-deliveries/spec.md`, `specs/029-epics-replace-deliveries/adr-0019-epics-replace-deliveries.md`, `specs/028-runner-worktree-jobs/adr-0018-runner-job-worktrees.md`, `docs/adr/fefb9785-D5-conclusao-do-epico-na-entrada-do-card-ep.md`, `docs/adr/fefb9785-D6-remocao-de-ready-for-merge-e-polling-de.md`, `docs/adr/fefb9785-D7-exclusao-do-card-epico-de-metricas-progr.md`, `docs/adr/fefb9785-D8-migracao-0036-conversao-de-ready-for-mer.md`, `docs/adr/1e9a218d-D11-estado-do-epico-por-repositorio-e-revisa.md`, `docs/adr/1e9a218d-D13-branch-de-feature-adrs-e-pr-por-reposito.md`.
