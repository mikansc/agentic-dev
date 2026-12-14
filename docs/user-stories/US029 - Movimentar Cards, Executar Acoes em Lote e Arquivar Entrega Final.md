# US029 - Movimentar Cards, Executar Ações em Lote e Arquivar Entrega Final

## 1. Identificação e Enquadramento
- **ID:** US029
- **Épico / Domínio:** Quadros Kanban, Cards, Cadeias e Handoffs
- **Prioridade:** P1
- **Superfícies:** Interface Web (`Board.tsx` drag-and-drop, `BatchActionBar`, `MoveCardDialog`, `LogViewer` → **Confirmar deploy e arquivar**, `CommandPalette`), API REST (`POST /api/v1/cards/{card_id}/move`, `POST /api/v1/cards/{card_id}/archive`), MCP (`move_card`, `archive_card`), WebSocket (`JOB_DISPATCH`, `JOB_CANCEL`, `CARD_UPDATED`, `SLOT_QUEUE`, `WORKTREE_RELEASE`)
- **Casos de Uso Relacionados:** [UC027](../use-cases/UC027%20-%20Mover%20Cards,%20Gerenciar%20Execucao%20em%20Lote%20e%20Arquivar%20Card%20Final.md)

## 2. História de Usuário
> **Como** membro conduzindo cards do Backlog até Production,
> **Quero** mover cards entre colunas e quadros (inclusive selecionando vários cards em lote), contar com avanço automático sem perder a vaga na fila, resolver eventuais conflitos de merge e arquivar entregas finais em Production,
> **Para que** o fluxo do Kanban avance de forma reativa e segura até a branch de destino sem gargalos manuais repetitivos.

## 3. Contexto e Motivação
- Cada coluna no Kanban representa automação potencial (`specs/001`, `specs/026`, `specs/029`, `specs/037`, `specs/038`, `docs/adr/54587483-D1`, `docs/adr/a9894e58`).
- Movimentos entre quadros e ações em lote exigem salvaguardas explícitas contra interrupções ou disparos acidentais.

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Movimento entre colunas com disparo reativo e `auto_advance`
- **Dado** um card ativo com usuário possuidor de acesso ao repositório (`require_dispatch_access`),
- **Quando** o usuário arrasta o card (ou chama `POST .../move` / MCP `move_card`) para outra coluna ativa do mesmo quadro,
- **Então** o sistema define `requested_by_id = user.id`, reseta o estado anterior e aciona `trigger_column`: para cards não-`epic` (`type != "epic"`), se a coluna possuir agentes (ou merge pendente em `production`) e `agentic_execution = true`, despacha para os Runners do solicitante e, ao concluir com sucesso em coluna `auto_advance = true`, avança imediatamente à próxima coluna herdando o slot (`inherit_slot = true`); cards `type = "epic"` nunca disparam agentes nem `auto_advance`, permanecendo `idle` nas colunas intermediárias.

### CA02 - Movimento entre quadros com nova chave e pausa automática
- **Dado** um usuário selecionando **Mover para outro quadro** (`MoveCardDialog` ou `move` com `board_id` diferente),
- **Quando** escolhe um quadro de destino e qualquer coluna não-final (`role != "final"`),
- **Então** a operação atômica aloca novo `<NOVO_PREFIXO>-<N>`, desliga `agentic_execution = false`, define `status = "idle"` e preserva `branch_name`, `commit_hash`, `pr_url` e `pr_merged_at`.

### CA03 - Ações em lote (`BatchActionBar`), conflito de merge e arquivamento em Production
- **Dado** múltiplos cards marcados via modo seleção (**Selecionar todos** / seleção de intervalo ou paleta de comandos), ou um card chegando à coluna final `production`,
- **Quando** o usuário aplica **Mover**, **Executar** ou **Cancelar** em lote, ou o card conclui `production` (automaticamente ou via **Confirmar deploy e arquivar**),
- **Então** ações em lote reportam sucesso/falhas por card (a ação **Executar** em `BatchActionBar` ignora automaticamente cards `type = "epic"` e avisa caso nenhum card elegível esteja selecionado), conflitos de merge na `feature_branch` do épico preenchem `merge_conflict_at`, criam handoff de conflito e devolvem o card à última coluna com agentes anterior a `production`, entregas concluídas em `production` são arquivadas (`is_archived = true`, `WORKTREE_RELEASE`) e, quando o card é um controlador `type = "epic"` vinculado a um épico em `executing` sem cards filhos ativos, sua entrada/arquivamento em `production` conclui o épico (`status = "completed"`, `UC022`).

## 5. Regras e Restrições de Negócio
- **RN01:** Mover um card com `status == "running"` sem `force = true` retorna `409 job_running` e solicita confirmação para cancelar o job em execução antes de mover.
- **RN02:** Movimentos para outro quadro nunca podem direcionar diretamente para a coluna `production` (`422 final_column`).
- **RN03:** `archive_card` manual só é permitido quando o card já se encontra na coluna final `production` (`409 conflict` fora dela).

## 6. Cenários de Borda e Segurança
- **CB01 - Sem acesso ao repositório (`403 repo_access_denied`):** Impede mover e despachar trabalho em Runner sem autorização no GitHub App.
- **CB02 - Coluna `production` sem agentes e sem merge:** Arquiva o card imediatamente no ato da movimentação (ou valida conclusão transacional do épico caso seja um card controlador `type = "epic"` vinculado, bloqueando com `409 epic_completion_blocked` se `epic.status != "executing"` ou houver cards filhos não arquivados).

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Drag-and-drop com confirmação de `force`, `inherit_slot` em `auto_advance`, troca atômica de quadro com reset de `agentic_execution`, `BatchActionBar`, devolução por `merge_conflict` e arquivamento final.
- **Referências no Código:** `backend/app/api/v1/cards.py`, `backend/app/services/orchestrator.py`, `backend/app/services/epic_execution.py`, `frontend/src/components/kanban/Board.tsx`, `frontend/src/components/kanban/BatchActionBar.tsx`, `frontend/src/components/kanban/MoveCardDialog.tsx`.
- **Specs e ADRs Associados:** `specs/001-core-platform/spec.md`, `specs/026-multiple-kanban-boards/spec.md`, `specs/037-home-shell-redesign/spec.md`, `specs/038-home-shell-refine/spec.md`, `docs/adr/54587483-D1-metodo-change-board-atomico-no-orquestra.md`, `docs/adr/fefb9785-D3-bloqueio-total-de-agentes-automatico-e-m.md`, `docs/adr/fefb9785-D5-conclusao-do-epico-na-entrada-do-card-ep.md`.
