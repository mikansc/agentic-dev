# UC027 - Mover Cards, Gerenciar Execução em Lote e Arquivar Card Final

## 1. Visão Geral
- **ID:** UC027
- **Domínio:** Quadros Kanban e Cards
- **Objetivo:** Movimentar cards entre colunas (com disparo reativo de agentes e avanço automático) ou entre quadros do projeto, executar ações em lote sobre múltiplos cards selecionados no Kanban, realizar o merge automático de PRs de épico na coluna final e arquivar cards concluídos.
- **Superfícies de Acesso:** Interface Web (`BoardPage` / `Board.tsx` drag-and-drop, `BatchActionBar`, `MoveCardDialog`, `LogViewer` → **Confirmar deploy e arquivar**, `CommandPalette`), API REST (`POST /api/v1/cards/{card_id}/move`, `POST /api/v1/cards/{card_id}/archive`), MCP (`move_card`, `archive_card`), WebSocket (`/ws/runners`, `/ws/clients`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (membro ou administrador) ou Orquestrador (quando em `auto_advance`).
- **Atores Secundários:** Local Runner do usuário solicitante (`JOB_DISPATCH`, `JOB_CANCEL`, `WORKTREE_RELEASE`), GitHub (`gh` para merge na feature branch).
- **Pré-condições de Permissão:** Mover card exige acesso ao repositório via GitHub App (`require_dispatch_access`) e escopo `write` em PAT/MCP; os agentes da coluna destino rodam nos runners de quem moveu o card.

## 3. Pré-condições
- Card existe, não está arquivado e seu épico (se houver) está ativo.
- Coluna destino está ativa no quadro escolhido.
- Para mover para outro quadro (`board_id != card.board_id`): coluna destino não pode ter `role = "final"`.
- Para arquivamento manual (`POST /cards/{id}/archive`): o card deve estar na coluna final (`production`).

## 4. Pós-condições
- **Em caso de sucesso (movimento na mesma tabela/quadro):**
  - `requested_by_id` atualizado para o usuário que moveu; `column` e `position` atualizados; estado anterior resetado (`_reset_card_state`).
  - Se `type != "epic"`, `agentic_execution = true` e coluna tiver agentes (ou for `production` em card filho de épico com `feature_branch`), despacha job ao runner; cards `type = "epic"` nunca disparam agentes nem merge (`_merges_into_feature` retorna `false`), permanecendo `idle` nas colunas intermediárias; se `production` sem agentes e sem merge, arquiva imediatamente (`archive_card`, validando `validate_epic_completion` quando for card controlador `type = "epic"`).
  - Ao concluir job com sucesso: se `production`, arquiva o card (`is_archived = true`, `status = "success"`, `WORKTREE_RELEASE`); senão, se `auto_advance = true` e `agentic_execution = true`, move automaticamente para a próxima coluna herdando o slot liberado (`inherit_slot = true`); caso contrário, fica `ready_for_review`.
- **Em caso de sucesso (movimento entre quadros):**
  - Novo `number` alocado no quadro destino (nova chave `<NOVO_PREFIXO>-<N>`), `agentic_execution` desligado (`false`), `status = "idle"`, preservando `branch_name`, `commit_hash`, `pr_url` e `pr_merged_at`.
- **Em caso de falha / conflito de merge:**
  - Conflito no merge do PR do card para a `feature_branch` do épico grava `merge_conflict_at`, cria handoff automático de conflito e devolve o card para a última coluna com agentes antes de `production`.

## 5. Fluxo Principal
1. No Kanban, o usuário arrasta um card via drag-and-drop para outra coluna (ou chama `POST /api/v1/cards/{card_id}/move`).
2. O backend valida acesso ao repositório, verifica que a coluna destino está ativa, define `requested_by_id = user.id`, move o card, reseta status anterior e invoca `orchestrator.trigger_column`.
3. Se a coluna tiver `COLUMN_ACTIONS` (`review` → `ensure_pull_request`) ou agentes configurados, o runner executa em sua worktree isolada (`UC034`).
4. Para cards de épico com `feature_branch`: as branches dos cards partem da `feature_branch` e seus PRs apontam para ela; ao entrar em `production`, `actions` inclui `merge_pull_request` antes de qualquer agente da coluna final.
5. Ao concluir `production` com sucesso (ou entrar nela sem agentes nem merge pendente), o card é arquivado (`is_archived = true`, `status = "success"`) e libera sua worktree (`WORKTREE_RELEASE`); se for o card controlador `type = "epic"` de um épico, a entrada/arquivamento em `production` executa `validate_epic_completion` e conclui o épico (`UC022`).
6. Para mover para outro quadro, o usuário clica em **Mover para outro quadro** no card (`MoveCardDialog`), escolhe quadro e coluna não-final e confirma (`POST /cards/{id}/move` com `board_id`).

## 6. Fluxos Alternativos
- **FA01 - Mover card com job em execução (`force = true`):**
  1. Se `card.status == "running"` e `force = false`, a API responde `409 job_running`.
  2. Na UI, o quadro reverte otimisticamente e abre `ConfirmDialog` (`"Interromper execução"`); ao confirmar, reenvia `move` com `force = true`, cancelando o job em voo (`JOB_CANCEL`) antes de mover.
- **FA02 - Seleção e ações em lote (`BatchActionBar` + `CommandPalette`):**
  1. O usuário ativa **Selecionar cards**, marca cards individualmente ou usa **Selecionar todos**, e aciona **Mover** (com diálogo confirmando disparo de agentes na coluna destino), **Executar** (`runCard`, que filtra automaticamente cards `type = "epic"` e avisa caso não haja cards elegíveis) ou **Cancelar** (`cancelCard`) em lote (também acessíveis via `Cmd/Ctrl-K`).
- **FA03 - Arquivamento manual na coluna final (`POST /cards/{id}/archive`):**
  1. Se um card permaneceu em `production` (ex.: `agentic_execution = false`, falha ou aguardando confirmação manual), o botão **Confirmar deploy e arquivar** no `LogViewer` conclui e arquiva o card.
- **FA04 - Conflito de merge na feature branch do épico:**
  1. Quando `merge_pull_request` em `production` falha com `error_code = "merge_conflict"`, o backend preenche `merge_conflict_at`, salva um handoff com a pendência `"resolver conflito com a feature branch"` e devolve o card à última coluna com agentes antes de `production` (forçando o card a disparar mesmo se não consumir handoff normalmente).

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `409 job_running` | Movimento com job `running` sem `force = true` | Recusa e solicita confirmação de interrupção. |
| `409 conflict` | Mover/arquivar card já arquivado, ou tentar `archive` fora da coluna `production` | Bloqueia operação. |
| `409 epic_completion_blocked` | Mover/arquivar card controlador `type = "epic"` para `production` com épico fora de `executing` ou com cards filhos ativos | Rejeita movimento/arquivamento antes de alterar a coluna, revertendo o board otimisticamente. |
| `403 repo_access_denied` | Usuário sem acesso ao repositório tenta mover card | Impede despacho de trabalho no runner. |
| `404 board_not_found` | Quadro destino inexistente ou de outro projeto | Rejeita movimento entre quadros. |
| `422 column_not_in_board` / `final_column` | Coluna destino inexistente no quadro ou tentativa de mover entre quadros direto para `production` | Rejeita movimento inválido. |

## 8. Regras de Negócio
- **RN01:** Durante `auto_advance`, o card avança imediatamente para a próxima coluna do quadro usando `inherit_slot = true`, aproveitando a vaga recém-liberada sem voltar para o fim da fila de slots.
- **RN02:** Mover um card para outro quadro gera uma chave nova no quadro destino e sempre desliga `agentic_execution = false` para evitar disparo automático inesperado em outro pipeline.
- **RN03:** `auto_advance` não se aplica caso `card.agentic_execution = false`, deixando o card em `ready_for_review`.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `POST /api/v1/cards/{card_id}/move`, `POST /api/v1/cards/{card_id}/archive`, MCP `move_card`, `archive_card`, WS `JOB_DISPATCH`, `JOB_CANCEL`, `JOB_FINISHED`, `CARD_UPDATED`, `SLOT_QUEUE`, `WORKTREE_RELEASE`.
- **Modelos / Tabelas Principais:** `task_cards`, `board_columns`, `kanban_boards`, `card_handoffs`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/cards.py`, `backend/app/services/orchestrator.py`, `backend/app/services/epic_execution.py`, `frontend/src/components/kanban/Board.tsx`, `frontend/src/components/kanban/BatchActionBar.tsx`, `frontend/src/components/kanban/MoveCardDialog.tsx`, `frontend/src/components/terminal/LogViewer.tsx`.
- **Specs e ADRs Relacionados:** `specs/001-core-platform/spec.md`, `specs/026-multiple-kanban-boards/spec.md`, `specs/029-epics-replace-deliveries/spec.md`, `specs/037-home-shell-redesign/spec.md`, `specs/038-home-shell-refine/spec.md`, `docs/adr/54587483-D1-metodo-change-board-atomico-no-orquestra.md`, `docs/adr/fefb9785-D3-bloqueio-total-de-agentes-automatico-e-m.md`, `docs/adr/fefb9785-D5-conclusao-do-epico-na-entrada-do-card-ep.md`.
