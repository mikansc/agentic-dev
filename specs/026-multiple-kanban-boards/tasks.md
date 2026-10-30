---

description: "Task list for 026-multiple-kanban-boards"
---

# Tasks: Múltiplos quadros Kanban e Propriedades do projeto

**Input**: Design documents from `/specs/026-multiple-kanban-boards/`

**Prerequisites**: plan.md, spec.md, research.md (R1–R21), data-model.md, contracts/ (rest-api, mcp-tools, runner-protocol, ui), quickstart.md, adr-0016-multiple-kanban-boards.md

**Tests**: Incluídos, porque a constituição exige (Princípio V): os endpoints REST, os eventos WS e o protocolo do runner precisam de pytest, e o frontend usa Vitest. Em cada bloco, escreva ou ajuste os testes antes da implementação e confirme que falham.

**Organization**: Tarefas agrupadas por user story da spec. US1, US2 e US3 são P1; US4 e US5 são P2; US6 é P3.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: pode rodar em paralelo (arquivos diferentes, sem dependência de tarefa incompleta)
- **[Story]**: user story da tarefa (US1…US6)

## Path Conventions

- Backend: `backend/app/{models,schemas,services,api/v1}`, migrações em `backend/alembic/versions/`, testes em `backend/tests/` (SQLite por padrão; `AGENTIC_TEST_DATABASE_URL` para PG).
- Runner: `runner/agentic_runner/`, testes em `runner/tests/`.
- MCP: `mcp-server/agentic_mcp/tools/`, testes em `mcp-server/tests/{unit,contract,integration}/`.
- Frontend: `frontend/src/`. O detalhe do card é `components/terminal/LogViewer.tsx`, e as sidebars ficam em `components/layout/Sidebar.tsx` (`ProjectSidebar`, `SettingsSidebar`).
- A nova "coluna inicial" é a de `role = initial` (Backlog) e a "final" é a de `role = final` (Production), conforme research R3.

---

## Phase 1: Setup (Governança)

**Purpose**: cumprir a seção Governance antes de qualquer código (plan.md → Constitution Check).

- [x] T001 Emendar o Princípio II em `.specify/memory/constitution.md` com o texto de research.md R20: versão 1.4.0, Last Amended 2026-10-29 e Sync Impact Report no topo (MINOR, Princípio II alterado, fonte specs/026-multiple-kanban-boards). Aplicada em 2026-10-29, antes do implement (análise C1).
- [x] T002 [P] Mudar o status para `Accepted` em `specs/026-multiple-kanban-boards/adr-0016-multiple-kanban-boards.md` e, se a feature 025 já tiver criado a revisão `0013`, renumerar as referências a `0013_kanban_boards` para a próxima revisão livre neste ADR, em research.md R19, data-model.md, plan.md e quickstart.md

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: modelo de quadros e colunas, migração, orquestração por quadro, numeração de cards e protocolo do runner. Ao fim desta fase, o app funciona como hoje, só que sobre o quadro padrão migrado.

**⚠️ CRITICAL**: nenhuma user story começa antes do checkpoint desta fase.

### Testes da fundação

- [x] T003 [P] Escrever `backend/tests/test_migration_0013_data.py` no padrão de `test_migration_0012_data.py`:
  - cria um projeto com cards ativos e arquivados, passos de coluna, `column_configs` com auto-avanço, `agent_runs` e `agent_run_logs` na revisão 0012 e aplica 0013;
  - verifica: 1 quadro padrão "Kanban - <nome>" com prefixo derivado (agentic-dev → AD), 6 colunas com `role` correto e `auto_advance` preservado, cards numerados por `created_at` e `next_card_number = max + 1`;
  - verifica `pipeline_steps.board_id` preenchido só no escopo column, `agent_runs.board_id` e `agent_run_logs.board_id` preenchidos, `column_configs` removida e contagens iguais antes e depois;
  - verifica que o downgrade recria `column_configs`.
- [x] T004 [P] Escrever `backend/tests/test_board_prefix.py` com a tabela de casos do algoritmo de R7 (agentic-dev → AD, "Speckit flow" → SF, "Speckit" → SP, colisão AD → próxima opção, nome sem letras → KB, acentos removidos, máximo de 10 letras). A mesma tabela será espelhada no frontend em T052.
- [x] T005 [P] Escrever `backend/tests/test_board_numbering.py`:
  - 20 `create_card` concorrentes no mesmo quadro geram os números 1..20 sem repetição;
  - excluir o card N não reutiliza N;
  - a ida à Execução com N tarefas reserva N números consecutivos;
  - `TaskCardRead.key == f"{prefix}-{number}"`.
- [x] T006 [P] Ajustar `backend/tests/test_cards.py` e `backend/tests/test_websocket_protocol.py`:
  - cards nascem na coluna `initial` do quadro padrão e trazem `board_id`, `number` e `key`;
  - mover para coluna inexistente no quadro → 422 `column_not_in_board`;
  - arquivar fora da coluna `final` → 409;
  - auto-avanço segue `position` no quadro;
  - coluna `final` sem agentes arquiva ao receber o card;
  - `JOB_DISPATCH` tem `column: str`, `column_name` e `board_name`;
  - colunas homônimas em dois quadros disparam só os passos do quadro do card.
- [x] T007 [P] Ajustar `runner/tests/` (teste do executor que monta o prompt) para que o prompt e o resumo usem `column_name` quando presente e caiam para `column` quando ausente, cobrindo o runner antigo e o novo.

### Modelo e migração

- [x] T008 Em `backend/app/models/enums.py`:
  - substituir `KanbanColumn` por `DEFAULT_COLUMNS: tuple[tuple[str, str], ...]` (backlog/Backlog, todo/To Do, doing/Doing, review/Review, staging/Staging, production/Production);
  - criar `INITIAL_KEY = "backlog"`, `FINAL_KEY = "production"`, `class ColumnRole(StrEnum)` com `initial`/`final`/`free` e `COLUMN_KEY_MAX = 40`;
  - criar os limites `MAX_COLUMNS = 12`, `BOARD_NAME_MAX = 60`, `BOARD_DESCRIPTION_MAX = 160`, `BOARD_PREFIX_MIN = 2` e `BOARD_PREFIX_MAX = 10`.
- [x] T009 Criar `backend/app/models/board.py` com `KanbanBoard` e `BoardColumn`, conforme os campos, constraints (UNIQUE `(project_id, prefix)`, índice único parcial `uq_kanban_boards_default` em `(project_id) WHERE is_default`, UNIQUE `(board_id, key)`) e relações (`columns` ordenada por `position` e filtrada por `removed_at IS NULL`, `cards`, cascades) de `data-model.md`. Exportar em `backend/app/models/__init__.py`.
- [x] T010 Atualizar os modelos existentes:
  - `backend/app/models/task_card.py`: `board_id` FK CASCADE indexado, `number` INT, `column` como `String(COLUMN_KEY_MAX)`, propriedade `key` via `board.prefix` e relação `board`;
  - `AgentRunLog.column` como `String(40)` e `board_id`;
  - `backend/app/models/agent.py`: `PipelineStep.board_id` nullable com o CHECK de data-model.md e `AgentRun.board_id` nullable (SET NULL);
  - `backend/app/models/project.py`: trocar a relação `column_configs` por `boards`;
  - apagar `backend/app/models/stage_config.py` e retirar `ColumnConfig` de `models/__init__.py`.
- [x] T011 Criar `backend/alembic/versions/0013_kanban_boards.py` seguindo research.md R19, com `batch_alter_table`, uma cópia congelada do algoritmo de prefixo e `ROW_NUMBER()` para a numeração. O `downgrade` recria `column_configs` a partir do quadro padrão e remove os quadros extras. Rodar T003 até passar.

### Serviços de base

- [x] T012 Criar `backend/app/services/board_prefix.py` com `suggest_prefix(name: str, taken: set[str]) -> str` e `normalize_prefix(raw: str) -> str` (`upper()` + validação `^[A-Z]{2,10}$`, erro `prefix_invalid`). Rodar T004 até passar.
- [x] T013 Criar `backend/app/services/boards.py` (núcleo) com:
  - `list_boards(session, project_id)`, ordenada com o padrão primeiro e depois por `created_at`;
  - `get_board(session, board_id)` (404 `board_not_found`);
  - `get_default_board(session, project_id)`;
  - `get_board_by_prefix(session, project_id, prefix)`;
  - `resolve_board(session, project_id, board_id | None)`, que usa o padrão quando recebe `None`;
  - `active_columns(session, board_id)`;
  - `column_by_key(board, key)` (422 `column_not_in_board`);
  - `initial_column(board)`, `final_column(board)` e `next_column(board, key)` por `position`;
  - `create_default_columns(board, auto_advance_map)`, que aplica o mapa global por chave (R17);
  - `allocate_card_numbers(session, board, count=1) -> int` com `SELECT … FOR UPDATE` na linha do quadro (R5).
- [x] T014 Adicionar os códigos de erro de `data-model.md` (Mapa de validação → erro) em `backend/app/services/errors.py`: `board_not_found`, `board_name_invalid`, `board_name_taken`, `prefix_invalid`, `prefix_taken`, `board_description_too_long`, `board_is_default`, `board_has_cards`, `columns_changed`, `column_has_cards`, `columns_invalid`, `delivery_card_board`, `column_not_in_board` e `card_not_found`. Seguir o padrão das classes existentes (ex.: `PhasesChangedError`), com os campos extras `active_cards` quando aplicável.
- [x] T015 Atualizar `backend/app/services/projects.py`:
  - `create_project` cria o quadro padrão "Kanban - <nome>" com prefixo sugerido e as 6 colunas, com o auto-avanço do mapa global;
  - remover `get_column_config`, `set_auto_advance` e o ramo `columns` de `get_pipeline`/`update_pipeline`/`_validate_agents`;
  - criar `get_column_steps(session, board_id, key)` no lugar de `get_steps(..., COLUMN, ...)`.
- [x] T016 Atualizar `backend/app/schemas/stage_config.py`: retirar `columns` de `PipelineRead` e `PipelineUpdate` (com `extra="forbid"`, enviar `columns` passa a dar 422) e mover `ColumnPipelineRead`/`ColumnPipelineWrite` para `backend/app/schemas/board.py`. Ajustar `backend/tests/test_projects.py` e `backend/tests/test_agents.py`, que usavam `columns` no pipeline do projeto.
- [x] T017 Atualizar `backend/app/schemas/task_card.py`, `backend/app/schemas/card_chain.py` e `backend/app/schemas/ws_messages.py`:
  - `column: str`;
  - `TaskCardRead` com `board_id`, `number` e `key`;
  - `CardChainRead.column_name`;
  - `JobDispatch.column: str`, com os campos opcionais `column_name` e `board_name` (contracts/runner-protocol.md);
  - novo evento `BoardsUpdated {type: "BOARDS_UPDATED", project_id}`.
- [x] T018 Atualizar `backend/app/schemas/app_settings.py`: `advanceable_columns()` passa a ser as chaves de `DEFAULT_COLUMNS` exceto `FINAL_KEY`, e o tipo do mapa passa a ser `dict[str, bool]`. Ajustar `backend/tests/test_app_settings.py`.
- [x] T019 Atualizar `backend/app/services/orchestrator.py`:
  - `COLUMN_ACTIONS` indexado por chave (`{"review": ["ensure_pull_request"]}`, R8);
  - `_next_position(session, board_id, key)`;
  - despacho com `get_column_steps(card.board_id, card.column)`;
  - `JobDispatch` com `column_name` e `board_name`;
  - arquivamento automático por `role == final` (linhas ~178 e ~582);
  - auto-avanço com `boards.next_column` e o `auto_advance` da `BoardColumn`;
  - `move_card` validando a coluna no quadro do card;
  - `AgentRun.board_id` e `AgentRunLog.board_id` preenchidos.
- [x] T020 Atualizar `backend/app/services/cards.py`:
  - `ensure_editable` passa a usar `role == initial`;
  - `create_card(session, project_id, data)` aceita `data.board_id` opcional, resolve o quadro (padrão quando ausente), rejeita `delivery_id` em quadro não padrão (`delivery_card_board`), aloca o número e cria na coluna `initial`.
- [x] T021 Atualizar `backend/app/api/v1/cards.py`:
  - `GET /projects/{id}/board` com a query opcional `board_id`;
  - `POST /projects/{id}/cards` com `board_id` no corpo (atualizar `TaskCardCreate`);
  - `POST /deliveries/{id}/cards` sempre no quadro padrão;
  - `archive_card` exige `role == final`;
  - `move` aceita `column: str`;
  - novo `GET /projects/{id}/cards/by-key/{key}`, que faz o parse de `PREFIXO-N` e responde 404 `card_not_found`.
- [x] T022 Atualizar `backend/app/services/deliveries.py`: `advance_delivery` cria os cards no Backlog do quadro padrão, com `allocate_card_numbers(board, len(tasks))`, e devolve o quadro usado para a resposta incluir `execution_board` (o schema entra em T074).
- [x] T023 Atualizar `backend/app/services/card_chain.py` para carregar os passos por `(card.board_id, card.column)` e preencher `column_name`.
- [x] T024 Atualizar `backend/app/services/agents.py` e `backend/app/services/delivery_report.py` (R18):
  - os usos de coluna trazem `board_id`, `board_prefix`, `board_name` e `column_name`, ordenados por quadro e posição;
  - o relatório resolve o nome por `(board_id, key)`, incluindo colunas removidas;
  - atualizar os schemas em `backend/app/schemas/agents.py` e `backend/app/schemas/delivery_report.py`;
  - ajustar `backend/tests/test_delivery_report.py` e `backend/tests/test_agents.py`.
- [x] T025 Remover `PUT /projects/{id}/columns/{column}/auto-advance` de `backend/app/api/v1/projects.py` e retirar dali o import de `KanbanColumn`.
- [x] T026 Criar `backend/app/api/v1/boards.py` com os endpoints de leitura e de pipeline por quadro: `GET /projects/{project_id}/boards`, `GET /projects/{project_id}/boards/by-prefix/{prefix}` (compara com `upper()`, 404 `board_not_found`), `GET /boards/{board_id}/columns`, `GET`/`PUT /boards/{board_id}/pipeline` (reusa a validação de passos de `projects.py` e emite `AgentsChanged`) e `PUT /boards/{board_id}/columns/{key}/auto-advance`. Os schemas `BoardRead` (com `active_cards`), `BoardColumnRead`, `BoardColumnsRead`, `BoardPipelineRead`, `BoardPipelineUpdate` e `AutoAdvanceUpdate` ficam em `backend/app/schemas/board.py`, e as funções `get_columns`, `get_board_pipeline`, `update_board_pipeline` e `set_column_auto_advance` em `backend/app/services/boards.py`. Registrar o router em `backend/app/main.py`. Escrever esses casos em `backend/tests/test_boards_api.py` (parte de leitura): lista ordenada com `active_cards`, `by-prefix` sem diferenciar maiúsculas, colunas com `role` e `active_cards`, pipeline por quadro e auto-advance.
- [x] T027 Atualizar `mcp-server/agentic_mcp/tools/config.py` para não depender dos endpoints removidos. `set_column_auto_advance` passa a usar `PUT /boards/{id}/columns/{key}/auto-advance` do quadro padrão, obtido por `GET /projects/{id}/boards`. `set_pipeline(columns)` passa a usar `PUT /boards/{id}/pipeline` do padrão, e `phases`/`discover` continuam no pipeline do projeto. `get_pipeline` junta as colunas do padrão. Nesta tarefa ainda não entra o parâmetro `board_id`. Ajustar `mcp-server/tests/` no que quebrar.
- [x] T028 [P] Atualizar `runner/agentic_runner/executor.py` para usar `job.get('column_name') or job['column']` no prompt (`Kanban column: …`, incluindo `board_name` quando presente) e no resumo. Rodar T007.
- [x] T029 Rodar `cd backend && uv run pytest` e `cd mcp-server && uv run pytest` até ficarem verdes (T003–T006, T026, T027 e as suítes existentes). Remover as referências restantes a `KanbanColumn` (`grep -rn KanbanColumn backend/app` vazio).

### Frontend de base

- [x] T030 [P] Atualizar `frontend/src/types/api.ts`:
  - `TaskCard.column: string`, com `board_id`, `number` e `key`;
  - tipos novos `Board`, `BoardColumn` (`key`, `name`, `description`, `role`, `auto_advance`, `active_cards`), `BoardColumns` e `BoardPipeline`;
  - retirar `columns` de `Pipeline`;
  - remover o union fixo de colunas.
- [x] T031 [P] Atualizar `frontend/src/services/api.ts`:
  - novos `listBoards`, `createBoard`, `updateBoard`, `deleteBoard`, `getBoardColumns`, `putBoardColumns`, `getBoardPipeline`, `putBoardPipeline`, `getExecutionPreview`;
  - `getBoard(projectId, boardId?)`;
  - `createCard` com `boardId`;
  - remover `setAutoAdvance` do projeto.
- [x] T032 Criar `frontend/src/hooks/useBoards.ts` com `useBoards(projectId)` (query `queryKeys.boards(projectId)`), `useBoardColumns(boardId)` e o helper `defaultBoard(boards)`. Em `frontend/src/hooks/useWebSocket.ts`, adicionar `queryKeys.boards`, `queryKeys.boardColumns` e `queryKeys.boardPipeline` e invalidar no evento `BOARDS_UPDATED`.
- [x] T033 Atualizar `frontend/src/components/kanban/Board.tsx` e `frontend/src/components/kanban/Column.tsx`:
  - as colunas vêm de `useBoardColumns(boardId)`, sem constante fixa;
  - `Board` recebe `boardId` e ignora eventos de card de outro quadro;
  - drag-and-drop envia a chave da coluna.

  Ajustar `frontend/src/components/kanban/Board.test.tsx`, `frontend/src/test/utils.tsx` (fixtures com `board_id`, `number`, `key` e colunas), `frontend/src/components/terminal/LogViewer.tsx` e `frontend/src/components/terminal/LogViewer.test.tsx` (coluna como string e nome via `column_name`).
- [x] T034 Atualizar `frontend/src/components/settings/GlobalSettingsForm.tsx` e `frontend/src/components/delivery/DeliveryReport.tsx` para não depender do enum de colunas (as chaves padrão vêm de uma constante local `DEFAULT_COLUMN_KEYS`, e os nomes vêm do relatório).
- [x] T035 Remover o modo e a aba `columns`:
  - em `frontend/src/components/settings/PipelineSettings.tsx`, remover o modo `columns` e a UI de colunas;
  - em `frontend/src/pages/PipelinesPage.tsx`, remover a aba "Colunas do Kanban" e `onGoToColumns`;
  - em `frontend/src/components/settings/DeliveryPhasesTab.tsx`, remover a prop `onGoToColumns` e o link correspondente;
  - em `frontend/src/routes/paths.ts`, trocar `PipelinesTab` por `'phases' | 'discover'`.

  Ajustar `frontend/src/components/settings/PipelineSettings.test.tsx` e `frontend/src/components/settings/DeliveryPhasesTab.test.tsx`.
- [x] T036 Rodar `cd frontend && npm test && npm run typecheck` até ficar verde.

**Checkpoint**: o app funciona sobre o quadro padrão migrado, com cards numerados e com o runner, o orquestrador e o MCP operando por quadro. A edição de agentes de coluna pela UI fica temporariamente indisponível até US2, porque a aba "Colunas do Kanban" sai nesta fase. Pelo MCP, ela continua funcionando no quadro padrão.

---

## Phase 3: User Story 1 - Visualizar e alternar quadros no Kanban (Priority: P1) 🎯 MVP

**Goal**: seletor de quadro no Kanban, persistido em `?board=<PREFIXO>`, com fallback para o padrão, chip da chave do card e "Novo card" no quadro exibido.

**Independent Test**: com dois quadros (o segundo criado via API em `POST /projects/{id}/boards`, que é T051), trocar de quadro, copiar a URL, abrir em outra aba e usar o Voltar do navegador (spec US1).

### Tests for User Story 1

- [x] T037 [P] [US1] Adicionar em `backend/tests/test_cards.py`: `GET /projects/{id}/board?board_id=` devolve só os cards daquele quadro e, sem `board_id`, devolve os do padrão. `POST /projects/{id}/cards` com `board_id` cria no Backlog daquele quadro com a numeração dele.
- [x] T038 [P] [US1] Ajustar `frontend/src/pages/BoardPage.test.tsx`:
  - sem query, mostra o padrão;
  - com `?board=SPEC`, mostra SPEC;
  - com `?board=xyz` inexistente, mostra o padrão, remove a query com replace e exibe o aviso "Quadro não encontrado; exibindo o padrão";
  - trocar no seletor faz push (o histórico cresce);
  - escolher o padrão remove a query;
  - "Novo card" envia o `board_id` do quadro exibido.
- [x] T039 [P] [US1] Ajustar `frontend/src/components/kanban/Card.test.tsx` (chip com `card.key`) e `frontend/src/routes/paths.test.ts` (`switchProjectPath('/projects/a/board?board=SPEC', 'b')` → `/projects/b/board`).

### Implementation for User Story 1

- [x] T040 [P] [US1] Criar `frontend/src/components/kanban/BoardSelector.tsx`, um select estilizado com Styled Components, `aria-label="Quadro"`, a lista de `useBoards` e a marca "Padrão" no quadro padrão.
- [x] T041 [US1] Atualizar `frontend/src/pages/BoardPage.tsx` com `useSearchParams`, a resolução do prefixo (com `upper()`) e o fallback com `setSearchParams({}, { replace: true })`, mais o `Notice` com `role="status"` que pode ser fechado. A troca usa `navigate` com push e remove a query no padrão. O seletor fica no cabeçalho, e `boardId` é passado ao `Board` e ao `CardFormDialog`.
- [x] T042 [US1] Atualizar `frontend/src/components/kanban/CardFormDialog.tsx` para receber `boardId` e enviá-lo em `createCard`.
- [x] T043 [P] [US1] Adicionar o chip de `card.key` em `frontend/src/components/kanban/Card.tsx`, acima do título, em fonte mono pequena e cor `textMuted`, e no cabeçalho de `frontend/src/components/terminal/LogViewer.tsx`.
- [x] T044 [US1] Garantir em `frontend/src/routes/paths.ts` que `switchProjectPath` descarta a query string. Rodar T038 e T039 até passarem.

**Checkpoint**: US1 funciona e pode ser testada de forma independente.

---

## Phase 4: User Story 2 - Cadastrar e editar quadros com colunas e agentes próprios (Priority: P1)

**Goal**: na tela Quadros Kanban, lista, modal "Novo quadro" e edição do quadro, com título e descrição inline e as colunas no padrão dos cards de fase (nome, descrição, agentes e auto-avanço, com autosave).

**Independent Test**: criar o quadro SPEC, adicionar a coluna "Spec review" com um agente, reordenar, ligar o auto-avanço, recarregar e mover um card (spec US2). A navegação até a tela vem de US3. Sem US3, a tela é testada direto pela URL `/projects/:id/settings/boards`.

### Tests for User Story 2

- [x] T045 [P] [US2] Completar `backend/tests/test_boards_api.py` (escrita):
  - `POST /projects/{id}/boards` cria 6 colunas sem agentes, com o auto-avanço do mapa global;
  - o prefixo é normalizado; `prefix_taken`, `prefix_invalid` e `board_name_taken` (sem diferenciar maiúsculas) dão 422;
  - `PATCH /boards/{id}` com nome e descrição, rejeitando `prefix` (422);
  - evento `BOARDS_UPDATED` emitido.
- [x] T046 [P] [US2] Escrever `backend/tests/test_board_columns.py`:
  - `PUT /boards/{id}/columns` com `columns_version` (409 `columns_changed`);
  - coluna nova recebe `c_<8hex>`;
  - as colunas `initial` e `final` não podem sair nem mover (422 `columns_invalid`);
  - limite de 12 colunas e nome duplicado dão 422;
  - remover coluna com cards ativos → 409 `column_has_cards` com `active_cards`;
  - remover com só arquivados funciona, com `removed_at` preenchido e passos apagados, e o nome segue resolvível para o arquivado;
  - alterar os passos com um card rodando não altera o job em curso (snapshot de `step_specs`).
- [x] T047 [P] [US2] Escrever `frontend/src/pages/BoardsSettingsPage.test.tsx`:
  - a lista mostra nome, prefixo, descrição e a tag "Padrão", com o padrão primeiro;
  - o modal sugere o prefixo a partir do nome até o usuário editá-lo e converte para maiúsculas;
  - os erros do servidor aparecem no campo;
  - criar navega para `/settings/boards/:prefix`.
- [x] T048 [P] [US2] Escrever `frontend/src/pages/BoardEditPage.test.tsx`:
  - título e descrição inline salvam no blur e Esc desfaz;
  - o prefixo é só leitura;
  - as colunas `initial` e `final` não têm alça de arrastar nem "Remover" e mostram o selo "Fixa";
  - "Adicionar coluna" insere antes da final e fica desabilitado com 12 colunas;
  - remover uma coluna com cards mostra "Há N cards ativos nesta coluna. Mova-os antes de remover.";
  - o toggle "Avançar automaticamente" não aparece na coluna final;
  - adicionar ou reordenar passos salva;
  - um prefixo inexistente na URL leva à lista com aviso.

### Implementation for User Story 2

- [x] T049 [US2] Implementar em `backend/app/services/boards.py`:
  - `create_board(session, project_id, data)`, que valida nome e prefixo (com `board_prefix.normalize_prefix`), cria as 6 colunas e o auto-avanço global e emite `BOARDS_UPDATED`;
  - `update_board(session, board, data)`, com nome, descrição e unicidade sem diferenciar maiúsculas;
  - `replace_columns(session, board, data)`, com as regras de research R9/R10: versão, fixas, limite, nomes, `c_<hex>` e remoção lógica com exclusão dos passos.
- [x] T050 [US2] Acrescentar em `backend/app/schemas/board.py` os schemas `BoardCreate`, `BoardUpdate` (`extra="forbid"`, sem `prefix`), `BoardColumnWrite` e `BoardColumnsUpdate` (`expected_version`, `columns`).
- [x] T051 [US2] Adicionar em `backend/app/api/v1/boards.py` os endpoints de escrita `POST /projects/{id}/boards`, `PATCH /boards/{id}` e `PUT /boards/{id}/columns`, conforme contracts/rest-api.md. Rodar T045 e T046.
- [x] T052 [P] [US2] Criar `frontend/src/utils/boardPrefix.ts` com `suggestPrefix(name, taken)` e `normalizePrefix(raw)`, espelhando R7, mais `frontend/src/utils/boardPrefix.test.ts` com a mesma tabela de T004.
- [x] T053 [US2] (Feito de outra forma: `useBoardColumnsAutosave` replica a fila de intents e a versão otimista num hook próprio, sem extrair um núcleo comum; `usePhaseAutosave` ficou intacto.) Generalizar `frontend/src/hooks/usePhaseAutosave.ts`: extrair o núcleo (fila de intents, reducer de itens ordenados com passos e versão otimista) para `frontend/src/hooks/orderedItemsAutosave.ts`, mantendo `usePhaseAutosave` com o mesmo comportamento. `frontend/src/hooks/usePhaseAutosave.test.ts` tem que continuar verde.
- [x] T054 [US2] Criar `frontend/src/hooks/useBoardColumnsAutosave.ts` sobre o núcleo de T053. Ele salva colunas por `putBoardColumns` (com `expected_version`; em 409 `columns_changed`, recarrega e reaplica) e passos por `putBoardPipeline`, e expõe `status`, `notice` e `error` como o hook das fases.
- [x] T055 [US2] Generalizar `frontend/src/components/settings/PhaseCardRow.tsx` e `frontend/src/components/settings/PhaseFormModal.tsx` para receber por props:
  - os rótulos ("fase"/"coluna");
  - as regras de fixas (`isFixed`, `canMove`, `canRemove`);
  - a validação de nome (`otherNames`, limite);
  - o extra opcional `autoAdvance` (toggle "Avançar automaticamente").

  `frontend/src/components/settings/DeliveryPhasesTab.tsx` não muda de comportamento: `DeliveryPhasesTab.test.tsx` e `PhaseFormModal.test.tsx` continuam verdes.
- [x] T056 [P] [US2] Criar `frontend/src/components/boards/NewBoardDialog.tsx`, com os campos nome, prefixo (sugestão via `suggestPrefix` enquanto não editado, `normalizePrefix` na digitação) e descrição (contador até 160). Os erros do servidor são mapeados por campo.
- [x] T057 [P] [US2] Criar `frontend/src/components/boards/BoardHeaderForm.tsx`, com título e descrição inline (autosave no blur e no Enter, Esc desfaz, "Salvando…/Salvo") e o prefixo só leitura.
- [x] T058 [US2] Criar `frontend/src/components/boards/BoardColumnsEditor.tsx`, que monta a linha de cards de coluna com o `PhaseCardRow` generalizado e o `useBoardColumnsAutosave`:
  - "Adicionar coluna" antes da final, desabilitado com 12 colunas e o hint "Máximo de 12 colunas";
  - remoção pelo `RemoveDialog`, com a mensagem de cards ativos;
  - selo "Fixa" nas colunas `initial` e `final`.
- [x] T059 [US2] Criar `frontend/src/pages/BoardsSettingsPage.tsx`, com o cabeçalho "Quadros Kanban", o botão "Novo quadro" (abre `NewBoardDialog`) e a lista de links para `/settings/boards/:prefix` (nome, chip do prefixo, tag "Padrão" e descrição).
- [x] T060 [US2] Criar `frontend/src/pages/BoardEditPage.tsx`, que resolve `:prefix` via `useBoards` (inexistente → lista com aviso) e compõe `BoardHeaderForm` e `BoardColumnsEditor`. Deixar um slot para as ações de US5.
- [x] T061 [US2] Registrar as rotas `settings/boards` e `settings/boards/:prefix` em `frontend/src/routes/AppRoutes.tsx` e os helpers `boardsSettingsPath(projectId)` e `boardEditPath(projectId, prefix)` em `frontend/src/routes/paths.ts`. Rodar T047, T048 e T052.

**Checkpoint**: quadros podem ser criados e configurados, e cards em quadros não padrão rodam os agentes do próprio quadro.

---

## Phase 5: User Story 3 - Propriedades do projeto com sidebar própria (Priority: P1)

**Goal**: "Pipelines" sai da sidebar do dashboard, e "Propriedades" abre uma sidebar própria (Voltar ao dashboard · Geral · Consumo · Pipelines · Quadros Kanban).

**Independent Test**: clicar em Propriedades, percorrer os quatro itens e voltar ao dashboard (spec US3).

### Tests for User Story 3

- [x] T062 [P] [US3] Ajustar `frontend/src/components/layout/Sidebar.test.tsx`:
  - o dashboard não tem "Pipelines";
  - `ProjectSettingsSidebar` lista, em ordem: Voltar ao dashboard, Geral, Consumo, Pipelines, Quadros Kanban;
  - "Geral" não fica ativo nas sub-rotas.
- [x] T063 [P] [US3] Ajustar `frontend/src/routes/AppRoutes.test.tsx` e `frontend/src/routes/paths.test.ts`:
  - `/projects/:id/settings`, `/settings/usage`, `/settings/pipelines`, `/settings/pipelines/discover` e `/settings/boards` renderizam o conteúdo certo;
  - `/projects/:id/pipelines` não é redirecionada para Propriedades e cai no fallback genérico;
  - `/settings/pipelines/columns`, uma aba inválida, volta para `/settings/pipelines` com o comportamento atual de aba inválida;
  - `Section` não contém mais `pipelines`.
- [x] T064 [P] [US3] Ajustar `frontend/src/pages/SettingsPage.test.tsx`: sem `RouteTabs`, Geral e Consumo passam a ser rotas da sidebar. Remover o teste que preservava edições não salvas de Geral ao ir para Consumo, porque com rotas separadas o formulário é desmontado e esse comportamento deixa de existir.

### Implementation for User Story 3

- [x] T065 [US3] Atualizar `frontend/src/routes/paths.ts`:
  - remover `pipelines` de `Section` e de `SECTION_LABELS`;
  - criar `SettingsPage = 'general' | 'usage' | 'pipelines' | 'boards'`, os rótulos `PROPERTIES_ITEMS` e o helper `projectSettingsPath(projectId, page?, sub?)`;
  - ajustar `projectPath`, `parseProjectPath` e `DEFAULT_TABS`.
- [x] T066 [US3] Atualizar `frontend/src/routes/AppRoutes.tsx`: remover a rota `pipelines/:tab?` e aninhar sob `settings` as rotas `""` (Geral), `usage`, `pipelines/:tab?`, `boards` e `boards/:prefix`.
- [x] T067 [US3] Em `frontend/src/components/layout/Sidebar.tsx`, remover `pipelines` de `PROJECT_ITEMS` e criar `ProjectSettingsSidebar({ projectId, ...collapse })` no padrão de `SettingsSidebar`, com os itens `ArrowLeft` Voltar ao dashboard, Geral (`end`), Consumo, Pipelines e Quadros Kanban. Em `frontend/src/components/layout/AppShell.tsx`, mostrar `ProjectSettingsSidebar` quando `parseProjectPath(pathname).section === 'settings'`.
- [x] T068 [US3] Reescrever `frontend/src/pages/SettingsPage.tsx` para renderizar Geral (`ProjectSettingsForm`) ou Consumo (`ProjectUsagePanel`) pela rota, sem `RouteTabs`, e atualizar `useDocumentTitle`.
- [x] T069 [US3] Atualizar `frontend/src/pages/PipelinesPage.tsx` para a rota `settings/pipelines/:tab?`: os links das abas "Fases da entrega" e "Discover" passam a usar `projectSettingsPath(id, 'pipelines', tab)`, e `useDocumentTitle` passa a usar o rótulo de Propriedades. O modo `columns` já saiu na fundação.
- [x] T070 [US3] Atualizar os links internos que apontavam para `projectPath(id, 'pipelines')` (ex.: `frontend/src/components/agents/AgentCatalog.tsx` e `frontend/src/components/runs/AgentRunList.tsx`; localizar com `grep -rn "'pipelines'" frontend/src`) para `projectSettingsPath(id, 'pipelines')`. Rodar T062–T064.

**Checkpoint**: US1, US2 e US3 completas, formando o MVP P1.

---

## Phase 6: User Story 4 - Aviso ao enviar uma entrega para Execução (Priority: P2)

**Goal**: modal de confirmação com o nome do quadro padrão e a quantidade de cards antes de ir para Execução.

**Independent Test**: avançar uma entrega com a Lista de Tarefas aprovada, cancelar (nada muda), avançar e confirmar (os cards nascem no padrão) (spec US4).

### Tests for User Story 4

- [x] T071 [P] [US4] Adicionar em `backend/tests/test_deliveries.py`:
  - `GET /deliveries/{id}/execution-preview` devolve `{board, card_count}` igual a `len(parse_tasks(...))`;
  - responde 409 fora de `task_breakdown` aprovado;
  - `POST /deliveries/{id}/advance` para Execução inclui `execution_board` e cria os cards no padrão com números consecutivos.
- [x] T072 [P] [US4] Escrever `frontend/src/components/delivery/ExecutionConfirmDialog.test.tsx` e ajustar `frontend/src/components/delivery/DeliveriesView.test.tsx`:
  - avançar a partir de `task_breakdown` abre o modal com o texto "Os 3 cards serão criados no quadro 'Kanban - x'.";
  - Cancelar não chama `advanceDelivery`;
  - confirmar chama;
  - avançar a partir de outras fases não abre o modal.

### Implementation for User Story 4

- [x] T073 [US4] Criar `execution_preview(session, delivery)` em `backend/app/services/deliveries.py` e o endpoint `GET /deliveries/{id}/execution-preview` em `backend/app/api/v1/deliveries.py`.
- [x] T074 [US4] Incluir `execution_board: {id, prefix, name} | None` no schema de resposta do avanço (`backend/app/schemas/delivery.py`) e preenchê-lo em `backend/app/api/v1/deliveries.py` com o retorno de T022.
- [x] T075 [P] [US4] Criar `frontend/src/components/delivery/ExecutionConfirmDialog.tsx` sobre `Modal`, com o título "Ir para Execução", o texto da spec e as ações Cancelar e "Ir para Execução".
- [x] T076 [US4] Atualizar `frontend/src/components/delivery/StageEditor.tsx`: quando a fase atual é `task_breakdown`, o clique em avançar busca `getExecutionPreview`, abre `ExecutionConfirmDialog` e só chama `advanceDelivery` ao confirmar. Garantir que os links "Ver no Kanban" das telas de entrega usam `projectPath(id, 'board')` sem query. Rodar T071 e T072.

**Checkpoint**: US4 funciona de forma independente.

---

## Phase 7: User Story 5 - Trocar o quadro padrão e excluir quadros (Priority: P2)

**Goal**: o checkbox "Tornar padrão" e a ação "Excluir quadro" na edição do quadro.

**Independent Test**: tornar o SPEC padrão, conferir a tag e o Kanban sem query, depois excluir o antigo sem cards ativos (spec US5).

### Tests for User Story 5

- [x] T077 [P] [US5] Adicionar em `backend/tests/test_boards_api.py`:
  - `PATCH {is_default: true}` troca o padrão atomicamente (sempre exatamente um) sem mover cards;
  - `is_default: false` dá 422;
  - `DELETE` do padrão dá 409 `board_is_default`;
  - `DELETE` com cards ativos dá 409 `board_has_cards` com `active_cards`;
  - `DELETE` com só arquivados apaga em cascata quadro, colunas, passos, cards e logs;
  - depois da troca, `advance_delivery` usa o novo padrão;
  - criar card com `delivery_id` no antigo padrão dá 422 `delivery_card_board`.
- [x] T078 [P] [US5] Adicionar em `frontend/src/pages/BoardEditPage.test.tsx`:
  - o checkbox fica marcado e desabilitado no padrão;
  - marcar o checkbox num outro quadro abre a confirmação com o texto de contracts/ui.md e salva;
  - "Excluir quadro" fica desabilitado no padrão e com cards ativos, com os tooltips;
  - a confirmação de exclusão avisa sobre os arquivados e, ao excluir, volta para a lista.

### Implementation for User Story 5

- [x] T079 [US5] Implementar em `backend/app/services/boards.py`:
  - `set_default(session, board)`, com lock da linha do projeto, desmarcando e depois marcando na mesma transação;
  - `delete_board(session, board)`, com as regras de data-model.md e `BOARDS_UPDATED`.

  Ligar `is_default` no `PATCH` e criar `DELETE /boards/{id}` em `backend/app/api/v1/boards.py`. Rodar T077.
- [x] T080 [US5] Adicionar em `frontend/src/pages/BoardEditPage.tsx` o checkbox "Tornar padrão" (no padrão do modal de agentes, com `ConfirmDialog` de `frontend/src/components/common/ConfirmDialog.tsx`) e o botão "Excluir quadro" (perigo, desabilitado com tooltip, `ConfirmDialog` e, ao confirmar, navegação para `/settings/boards`). Rodar T078.

**Checkpoint**: o ciclo de vida completo dos quadros funciona.

---

## Phase 8: User Story 6 - Operar quadros pelo MCP (Priority: P3)

**Goal**: `list_boards`, `board_id` (UUID ou prefixo) nas tools de Kanban e de configuração, `card_id` aceitando a chave `PREFIXO-N` e `execution_board` no `advance_delivery`.

**Independent Test**: os cenários 14 e 15 de quickstart.md.

### Tests for User Story 6

- [x] T081 [P] [US6] Escrever `mcp-server/tests/unit/test_board_resolution.py`:
  - `resolve_board`: UUID usado direto, prefixo resolvido via `by-prefix`, `None` mantém o padrão;
  - `resolve_card`: UUID usado direto, chave com `project_id` resolvida via `by-key`, chave sem `project_id` dá `validacao: informe project_id para usar a chave do card`.
- [x] T082 [P] [US6] Ajustar `mcp-server/tests/contract/test_tools.py`: `list_boards` registrada como READ_ONLY; `board_id` opcional em `get_kanban_board`, `create_card`, `set_column_auto_advance`, `set_pipeline` e `get_pipeline`; `column` como string livre; `card_id` com a descrição de `CardRef` em todas as tools de card.
- [x] T083 [P] [US6] Ajustar `mcp-server/tests/integration/test_flows.py`:
  - fluxo `list_boards` → `create_card(board_id="SPEC")` → `get_card("SPEC-1", project_id)` → `move_card` para uma coluna `c_…`;
  - `create_card` com `delivery_id` num quadro não padrão dá `validacao`;
  - `advance_delivery` para Execução retorna `execution_board`;
  - `get_kanban_board` ordena pela posição da coluna no quadro.

### Implementation for User Story 6

- [x] T084 [US6] Atualizar `mcp-server/agentic_mcp/tools/_common.py` com `BoardRef` e `CardRef`, `ColumnParam` como `str` e a remoção do `Literal` `Column` (contracts/mcp-tools.md).
- [x] T085 [US6] Criar `mcp-server/agentic_mcp/tools/boards.py` com `resolve_board(client, project_id, board_ref)`, `resolve_card(client, card_ref, project_id)` e a tool `list_boards(project_id)`, que inclui as colunas de cada quadro via `GET /boards/{id}/columns`. Registrar o módulo em `mcp-server/agentic_mcp/server.py`.
- [x] T086 [US6] Atualizar `mcp-server/agentic_mcp/tools/read.py`:
  - `get_kanban_board` recebe `board_id`, ordena pela posição das colunas do quadro (remover `COLUMN_ORDER`) e filtra por chave;
  - `get_card`, `get_card_logs`, `list_card_runs` e `get_card_chain` passam a usar `resolve_card`.
- [x] T087 [US6] Atualizar `mcp-server/agentic_mcp/tools/kanban.py`:
  - `create_card` recebe `board_id`;
  - `update_card`, `delete_card`, `move_card`, `retry_card`, `cancel_card`, `restart_card_agent`, `stop_card_agent` e `archive_card` recebem `card_id: CardRef` com `project_id` opcional e usam `resolve_card`;
  - atualizar a docstring do módulo.
- [x] T088 [US6] Em `mcp-server/agentic_mcp/tools/config.py`, acrescentar `board_id: BoardRef` a `set_pipeline`, `get_pipeline` e `set_column_auto_advance`, resolvido por `resolve_board`. A troca de endpoint já foi feita na fundação (T027).
- [x] T089 [US6] Repassar `execution_board` em `mcp-server/agentic_mcp/tools/deliveries.py` (`advance_delivery`). Atualizar o texto de instruções em `mcp-server/agentic_mcp/server.py` com: vários quadros, `list_boards`, quadro padrão quando `board_id` é omitido e chave legível dos cards. Rodar `cd mcp-server && uv run pytest`.

**Checkpoint**: todas as user stories estão funcionais.

---

## Phase 9: Polish & Cross-Cutting Concerns

- [x] T090 [P] Exibir os usos de coluna como "{Quadro} · {Coluna}" em `frontend/src/components/agents/AgentCatalog.tsx`, ajustando `frontend/src/components/agents/AgentCatalog.test.tsx`.
- [x] T091 [P] Atualizar `README.md` (seções de Kanban, Pipelines e Propriedades, MCP tools e protocolo `JOB_DISPATCH`) e `deploy/README.md`, se ele citar as colunas fixas.
- [x] T092 [P] Varredura final: `grep -rn "KanbanColumn\|COLUMN_ORDER\|'pipelines'" backend/app mcp-server/agentic_mcp frontend/src runner/agentic_runner` deve vir vazio (exceto em migrações antigas). Remover o código morto de colunas fixas.
- [x] T093 Rodar as quatro suítes e o typecheck de quickstart.md (Testes automatizados) e corrigir até ficar tudo verde.
- [ ] T094 (Parcial: cenários 1, 2, 4, 6, 7 e 9 verificados no navegador contra um banco local migrado; os que dependem de runner, entrega e MCP real — 8, 10–16 — ficam para a validação manual.) Executar os 16 cenários manuais de `specs/026-multiple-kanban-boards/quickstart.md` contra um banco com dados anteriores e um runner conectado, e registrar os desvios.
- [ ] T095 Atualizar o graphify (`graphify-out/`) e commitar como "chore: update graphify", conforme `CLAUDE.md`.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: sem dependências. T001 é o gate da constituição para todo o resto.
- **Foundational (Phase 2)**: depende da Phase 1 e bloqueia todas as stories.
  - T008 → T009 → T010 → T011 (modelo antes da migração).
  - T012 e T013 dependem de T009.
  - T015–T025 dependem de T013 e T014.
  - T026 depende de T013, T014 e T016. T027 depende de T026 e T025.
  - T030 → T031 → T032 → T033. T032 e T033 dependem de T026 (endpoints de leitura).
  - T035 depende de T030.
- **US1 (Phase 3)**: depende da fundação, que já entrega os endpoints de leitura de quadros. Para o teste manual com dois quadros, o segundo quadro pode ser criado por fixture ou por API depois de T051.
- **US2 (Phase 4)**: depende da fundação. T053 → T054 → T058. T055 antes de T058.
- **US3 (Phase 5)**: depende da fundação. T061 (rotas de quadros) e T066 tocam `AppRoutes.tsx`, então execute-as em sequência.
- **US4 (Phase 6)**: depende da fundação (T022).
- **US5 (Phase 7)**: depende de US2 (T049–T051 e `BoardEditPage`).
- **US6 (Phase 8)**: depende de T026 e T027 (fundação), T021 (`by-key`) e T074.
- **Polish (Phase 9)**: depois das stories desejadas.

### User Story Dependencies

- **US1**: independente após a fundação.
- **US2**: independente após a fundação. A navegação até a tela vem de US3.
- **US3**: independente após a fundação. O item "Quadros Kanban" aponta para a tela de US2. Sem US2, o link leva a uma rota vazia, por isso as duas devem ser entregues juntas no MVP.
- **US4**: independente após a fundação.
- **US5**: depende de US2.
- **US6**: independente após a fundação (T026/T027).

### Within Each User Story

Testes primeiro (devem falhar) → schemas e serviços → endpoints → frontend → rodar os testes da story.

### Parallel Opportunities

- Fundação: T003–T007 em paralelo. T028 (runner) em paralelo com todo o backend. T030 e T031 em paralelo com o backend depois de fechados os contratos.
- Depois do checkpoint da fundação, US1, US2, US3 e US4 podem seguir em paralelo por pessoas diferentes. Os pontos de contato são `paths.ts` e `AppRoutes.tsx` (US1, US2 e US3); coordene a ordem desses arquivos.
- Dentro de cada story, todas as tarefas de teste marcadas [P].

---

## Parallel Example: User Story 2

```bash
# Testes em paralelo:
Task: "T045 [US2] backend/tests/test_boards_api.py (escrita)"
Task: "T046 [US2] backend/tests/test_board_columns.py"
Task: "T047 [US2] frontend/src/pages/BoardsSettingsPage.test.tsx"
Task: "T048 [US2] frontend/src/pages/BoardEditPage.test.tsx"

# Componentes independentes em paralelo (depois de T052/T055):
Task: "T056 [US2] frontend/src/components/boards/NewBoardDialog.tsx"
Task: "T057 [US2] frontend/src/components/boards/BoardHeaderForm.tsx"
```

## Parallel Example: Foundational

```bash
Task: "T003 backend/tests/test_migration_0013_data.py"
Task: "T004 backend/tests/test_board_prefix.py"
Task: "T005 backend/tests/test_board_numbering.py"
Task: "T007 runner/tests (prompt com column_name)"
Task: "T028 runner/agentic_runner/executor.py"
```

---

## Implementation Strategy

### MVP First (US1 + US2 + US3, todas P1)

1. Phase 1 (governança) → Phase 2 (fundação). **Validar**: app idêntico sobre o quadro migrado (cenário 1 do quickstart).
2. US3 (Propriedades) → US2 (quadros e colunas) → US1 (seletor). Essa ordem dá navegação antes da tela e a tela antes do seletor ter o que listar.
3. **STOP and VALIDATE**: cenários 1–10 do quickstart.

Observação: entre a fundação e US2, a edição de agentes de coluna pela UI fica indisponível, porque a aba antiga sai na fundação. Pelo MCP ela continua funcionando no quadro padrão. Não faça deploy no meio desse intervalo.

### Incremental Delivery

1. MVP (US1–US3) → deploy.
2. US4 (modal de Execução) → deploy.
3. US5 (padrão e exclusão) → deploy.
4. US6 (MCP) → deploy. Até lá, o MCP continua funcionando no quadro padrão, porque a fundação já adapta `set_pipeline` e `set_column_auto_advance` (T027).

---

## Notes

- [P] = arquivos diferentes, sem dependência de tarefa incompleta.
- Commitar ao fim de cada tarefa ou grupo lógico. Ao abrir o PR, commitar também o graphify (T095), com base `main`.
- Riscos registrados: renumeração da migração (T002), API incompatível no pipeline do projeto (ADR-0016) e `ensure_pull_request` preso à chave `review` (R8).
