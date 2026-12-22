# US024 - Acompanhar Execução do Épico, Tratar Mudanças e Concluir pelo Card Épico

## 1. Identificação e Enquadramento
- **ID:** US024
- **Épico / Domínio:** Ciclo de Vida de Épicos
- **Prioridade:** P1
- **Superfícies:** Interface Web (`/projects/:projectId/epics/:epicId/tarefas`, `EpicHeader`, `TasksTab`, `Board`), API REST (`GET /api/v1/projects/{project_id}/epics/{epic_id}/progress`, `GET /api/v1/epics/{epic_id}/cards`, `POST /api/v1/cards/{card_id}/move`, `POST /api/v1/cards/{card_id}/archive`), MCP (`get_epic`, `list_epic_cards`, `move_card`, `archive_card`) e WebSocket (`EPIC_UPDATED`, `CARD_UPDATED`, `WORKTREE_RELEASE`)
- **Casos de Uso Relacionados:** [UC022](../use-cases/UC022%20-%20Acompanhar%20Progresso%20e%20Concluir%20PR%20de%20Feature%20do%20Epico.md)

## 2. História de Usuário
> **Como** membro coordenando a entrega de um épico,
> **Quero** visualizar o progresso agregado apenas dos cards filhos nos quadros Kanban e concluir o épico diretamente movendo seu card controlador (`type = "epic"`) para a coluna final (`Production`),
> **Para que** o encerramento do épico seja governado explicitamente pelo time no board sem depender de polling externo de Pull Request.

## 3. Contexto e Motivação
- Cards de um épico podem percorrer vários quadros Kanban; agregar o progresso na aba **Tarefas** (excluindo o card controlador `type = "epic"` das contagens) e transferir a conclusão do épico para a chegada do card controlador em `production` substitui o antigo ciclo `ready_for_merge`/polling de PR (`specs/029`, `specs/028/adr-0018`, `docs/adr/fefb9785-D5`, `docs/adr/fefb9785-D6`, `docs/adr/fefb9785-D7`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Painel de progresso agregado por quadro e coluna (excluindo card controlador)
- **Dado** um épico ativo com card controlador `type = "epic"` e cards filhos vinculados em um ou mais quadros Kanban,
- **Quando** o usuário abre a aba **Tarefas** (`GET .../progress`),
- **Então** visualiza a barra de progresso (`cards_done / cards_total`), a tabela **Cards por coluna**, a tabela **Cards por repositório** (`by_repository`) e os **PRs de feature** de cada repositório preparado, calculados exclusivamente sobre os cards filhos (`type != "epic"`), além de links diretos para o Kanban filtrado por `?epic=<epicId>` (enquanto `EpicRead.cards` e `GET /epics/{epic_id}/cards` preservam o card controlador com `type = "epic"` para localizar quadro e coluna).

### CA02 - Trava de conclusão antes da hora ao mover card controlador para `Production`
- **Dado** um card controlador `type = "epic"` vinculado a um épico que ainda não está em `executing` (ex.: `planning`, `preparing`, `prepare_failed`) ou que possui cards filhos (`type != "epic"`) não arquivados (`is_archived = false`),
- **Quando** o usuário tenta movê-lo para `production` (`POST .../move`) ou arquivá-lo (`POST .../archive`),
- **Então** a operação é bloqueada com `409 epic_completion_blocked`, o movimento otimista no board é revertido e um alerta claro informa o impedimento.

### CA03 - Conclusão transacional do épico na chegada do card controlador em `Production`
- **Dado** um épico em `status = "executing"` sem nenhum card filho ativo (`is_archived = false`),
- **Quando** o usuário move o card controlador `type = "epic"` para a coluna final (`production`) ou o arquiva,
- **Então** na mesma transação o card controlador é arquivado (`is_archived = true`, `status = "success"`), o épico transiciona para `status = "completed"` (**Concluído**) com `completed_at` preenchido, a worktree `/epics/<epic_id>` é liberada (`WORKTREE_RELEASE`) e `CARD_UPDATED` + `EPIC_UPDATED` são emitidos.

## 5. Regras e Restrições de Negócio
- **RN01:** Métricas (`cards_total`, `cards_done`), barra de progresso e `by_column` ignoram o card controlador `type = "epic"`.
- **RN02:** O estado do PR de feature fica por repositório (`epic_repositories.feature_pr_state`, exposto em `EpicSummary.feature_prs`) apenas como leitura histórica/passiva (gravado como `"open"` na criação do PR draft durante `prepare`), sem polling de atualização.
- **RN04:** Card de repositório com a feature branch parte dela e faz merge nela em `production`; card de repositório sem a branch parte da branch base e abre PR contra ela (`backend/tests/test_epic_repositories.py::test_only_a_card_of_a_prepared_repository_merges_into_the_feature_branch`).
- **RN03:** O `WORKTREE_RELEASE` remove apenas a worktree local temporária do épico nos Runners, mantendo branches remotas e histórico.

## 6. Cenários de Borda e Segurança
- **CB01 - Exclusão manual do card controlador no Backlog:** Se o card `type = "epic"` for excluído no Backlog (mesmo com o épico em `executing`), não há recriação automática; o usuário pode criar ou vincular manualmente outro card `type = "epic"` ao épico para concluí-lo posteriormente (`US028`).
- **CB02 - Épicos legados migrados (`0036_epic_control_cards`):** Épicos que estavam em `ready_for_merge` são convertidos para `executing` e recebem card controlador `type = "epic"` no Backlog para conclusão normal em `production`.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Progresso multi-quadro filtrando `type != "epic"`, filtro `?epic=`, bloqueio `409 epic_completion_blocked` com rollback otimista, conclusão atômica `executing -> completed` ao mover card controlador para `production` e limpeza `WORKTREE_RELEASE`.
- **Referências no Código:** `backend/app/api/v1/epics.py`, `backend/app/services/epics.py`, `backend/app/services/epic_repositories.py`, `backend/app/services/orchestrator.py`, `backend/tests/test_epic_repositories.py`, `backend/app/services/errors.py`, `backend/alembic/versions/0036_epic_control_cards.py`, `frontend/src/components/epic/TasksTab.tsx`, `frontend/src/components/epic/EpicHeader.tsx`, `frontend/src/components/kanban/Board.tsx`.
- **Specs e ADRs Associados:** `specs/029-epics-replace-deliveries/spec.md`, `specs/029-epics-replace-deliveries/adr-0019-epics-replace-deliveries.md`, `specs/028-runner-worktree-jobs/adr-0018-runner-job-worktrees.md`, `docs/adr/fefb9785-D5-conclusao-do-epico-na-entrada-do-card-ep.md`, `docs/adr/fefb9785-D6-remocao-de-ready-for-merge-e-polling-de.md`, `docs/adr/fefb9785-D7-exclusao-do-card-epico-de-metricas-progr.md`, `docs/adr/fefb9785-D8-migracao-0036-conversao-de-ready-for-mer.md`.
