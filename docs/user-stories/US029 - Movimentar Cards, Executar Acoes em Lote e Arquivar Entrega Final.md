# US029 - Movimentar Cards, Executar Ações em Lote e Arquivar Entrega Final

## 1. Identificação e Enquadramento
- **ID:** US029
- **Épico / Domínio:** Quadros Kanban, Cards, Cadeias e Handoffs
- **Prioridade:** P1
- **Superfícies:** Interface Web (`Board.tsx` drag-and-drop por mouse, teclado e toque com pressão longa, `BatchActionBar`, `MoveCardDialog`, `LogViewer` → seletor **Coluna** e **Confirmar deploy e arquivar**, `CommandPalette`), API REST (`POST /api/v1/cards/{card_id}/move`, `POST /api/v1/cards/{card_id}/archive`), MCP (`move_card`, `archive_card`), WebSocket (`JOB_DISPATCH`, `JOB_CANCEL`, `CARD_UPDATED`, `SLOT_QUEUE`, `WORKTREE_RELEASE`)
- **Casos de Uso Relacionados:** [UC027](../use-cases/UC027%20-%20Mover%20Cards,%20Gerenciar%20Execucao%20em%20Lote%20e%20Arquivar%20Card%20Final.md)

## 2. História de Usuário
> **Como** membro conduzindo cards do Backlog até Production,
> **Quero** mover cards entre colunas, por arrasto (mouse, teclado ou toque) ou pelo detalhe do card, e entre quadros (inclusive selecionando vários cards em lote), contar com avanço automático sem perder a vaga na fila, resolver eventuais conflitos de merge e arquivar entregas finais em Production,
> **Para que** o fluxo do Kanban avance de forma reativa e segura até a branch de destino sem gargalos manuais repetitivos.

## 3. Contexto e Motivação
- Cada coluna no Kanban representa automação potencial (`specs/001`, `specs/026`, `specs/029`, `specs/037`, `specs/038`, `docs/adr/54587483-D1`, `docs/adr/a9894e58`).
- Movimentos entre quadros e ações em lote exigem salvaguardas explícitas contra interrupções ou disparos acidentais.
- Em celulares e tablets o arrasto exige pressão longa, para que a rolagem e o toque rápido continuem funcionando; o seletor do detalhe do card é o caminho alternativo, sem arrastar, e segue a mesma regra de negócio (`docs/adr/92e6bf4c-D1`, `docs/adr/92e6bf4c-D4`).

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

### CA04 - Arrasto por toque com pressão longa
- **Dado** um usuário em tela de toque vendo o Kanban, com acesso ao repositório,
- **Quando** mantém um dedo sobre o corpo de um card por cerca de 500 ms, sem deslocar mais de 8 px, e arrasta até outra coluna,
- **Então** o card levantado (com sombra e borda de destaque) acompanha o dedo, o quadro rola ao aproximar o dedo das bordas, a coluna sob o dedo é o destino e, ao soltar, o card é movido com as mesmas regras de CA01 (`POST .../move`, disparo de agentes, `auto_advance`); um gesto mais curto continua rolando o quadro ou tocando no card, e soltar entre colunas ou fora do quadro devolve o card sem mover. Multitoque e controles do card (botões, links, campos e rótulos) não iniciam o arrasto (`frontend/src/components/kanban/dragSensors.test.ts`, `frontend/src/components/kanban/Board.test.tsx`).

### CA05 - Seletor de coluna no detalhe do card
- **Dado** um card não arquivado aberto no detalhe (`LogViewer`) e um usuário com acesso ao repositório,
- **Quando** escolhe outra coluna ativa do mesmo quadro no seletor **Coluna** (no lugar do texto **Coluna: …**), com o ponteiro, o dedo ou o teclado (setas para percorrer e Enter para mover),
- **Então** o card é movido com as mesmas regras de CA01 pelo mesmo `POST .../move`, o seletor fica desabilitado durante o movimento, e em sucesso um toast informa para onde o card foi (por exemplo `AD-1 movido para Review.`, com o aviso do estado dos agentes e, se arquivado, o link **Ver Finalizados**) e o modal fecha; em falha, o modal permanece aberto com o motivo e o seletor volta à coluna atual. Card arquivado mantém o texto **Coluna: …** (`frontend/src/components/terminal/LogViewer.test.tsx`).

## 5. Regras e Restrições de Negócio
- **RN01:** Mover um card com `status == "running"` sem `force = true` retorna `409 job_running` e solicita confirmação para cancelar o job em execução antes de mover.
- **RN02:** Movimentos para outro quadro nunca podem direcionar diretamente para a coluna `production` (`422 final_column`).
- **RN03:** `archive_card` manual só é permitido quando o card já se encontra na coluna final `production` (`409 conflict` fora dela).
- **RN04:** Arrasto (mouse, teclado ou toque) e seletor **Coluna** do detalhe do card aplicam a mesma regra de negócio: o mesmo `POST /api/v1/cards/{card_id}/move`, sem `board_id`, com RN01 e RN02 válidas nos dois caminhos; o seletor não troca de quadro (`frontend/src/components/kanban/useCardMove.ts`).

## 6. Cenários de Borda e Segurança
- **CB01 - Sem acesso ao repositório (`403 repo_access_denied`):** Impede mover e despachar trabalho em Runner sem autorização no GitHub App.
- **CB02 - Coluna `production` sem agentes e sem merge:** Arquiva o card imediatamente no ato da movimentação (ou valida conclusão transacional do épico caso seja um card controlador `type = "epic"` vinculado, bloqueando com `409 epic_completion_blocked` se `epic.status != "executing"` ou houver cards filhos não arquivados).
- **CB03 - Movimento por toque ou seletor recusado:** com `409 job_running`, os dois caminhos abrem a confirmação **Interromper execução** (`Interromper e mover` reenvia com `force = true`; cancelar deixa o card onde estava). Com `403 repo_access_denied` ou `409 epic_completion_blocked`, o arrasto reverte o card no quadro e mostra o erro; o seletor mantém o modal aberto, mostra o motivo e volta à coluna atual (`frontend/src/components/terminal/LogViewer.test.tsx`).
- **CB04 - Toque que não é arrasto:** pressão curta, rolagem, multitoque ou toque em controle do card não movem o card; soltar sem destino sob o dedo também não (`frontend/src/components/kanban/dragSensors.test.ts`).

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Drag-and-drop (mouse, teclado e toque com pressão longa) e seletor de coluna do detalhe do card com confirmação de `force`, `inherit_slot` em `auto_advance`, troca atômica de quadro com reset de `agentic_execution`, `BatchActionBar`, devolução por `merge_conflict` e arquivamento final.
- **Referências no Código:** `backend/app/api/v1/cards.py`, `backend/app/services/orchestrator.py`, `backend/app/services/epic_execution.py`, `frontend/src/components/kanban/Board.tsx`, `frontend/src/components/kanban/BatchActionBar.tsx`, `frontend/src/components/kanban/MoveCardDialog.tsx`, `frontend/src/components/kanban/dragSensors.ts`, `frontend/src/components/kanban/useCardMove.ts`, `frontend/src/components/kanban/moveResultMessage.ts`, `frontend/src/components/terminal/LogViewer.tsx`.
- **Specs e ADRs Associados:** `specs/001-core-platform/spec.md`, `specs/026-multiple-kanban-boards/spec.md`, `specs/037-home-shell-redesign/spec.md`, `specs/038-home-shell-refine/spec.md`, `docs/adr/54587483-D1-metodo-change-board-atomico-no-orquestra.md`, `docs/adr/fefb9785-D3-bloqueio-total-de-agentes-automatico-e-m.md`, `docs/adr/fefb9785-D5-conclusao-do-epico-na-entrada-do-card-ep.md`.
