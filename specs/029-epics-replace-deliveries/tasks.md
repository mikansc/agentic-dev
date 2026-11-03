---

description: "Lista de tarefas — 029 Épicos no lugar de Entregas"
---

# Tasks: Épicos no lugar de Entregas

**Input**: documentos de `/specs/029-epics-replace-deliveries/`

**Prerequisites**: plan.md, spec.md, research.md (R1–R15), data-model.md, contracts/ (rest-api, runner-protocol, agent-envelope, mcp-tools, ui), quickstart.md, adr-0019-epics-replace-deliveries.md

**Tests**: incluídos. O Princípio V da constituição exige pytest para todo protocolo WebSocket, contrato de mensagem e endpoint REST. Os testes do runner usam repositórios git temporários reais (como `runner/tests/test_job_worktrees.py`) e um `gh` falso em `PATH`.

**Base de código**: parte do código com a 028 (protocolo v6, migração `0015`). Números novos: protocolo **v7**, migração **`0016_epics`** (`down_revision = "0015"`), ADR **0019**, constituição **2.0.0**.

**Organization**: uma fase por história da spec, na ordem de prioridade:

| História | Prioridade | FRs | SCs |
|---|---|---|---|
| US1 — Épico como contêiner | P1 🎯 MVP | FR-001–008, FR-025, FR-032 | SC-004, SC-006 |
| US2 — Refinar o épico técnico num chat | P1 | FR-009–012 | SC-003 |
| US3 — Aprovar decisão por decisão | P1 | FR-013–020 | SC-001, SC-005 |
| US4 — Da aprovação aos cards | P2 | FR-021–024 | SC-002 |
| US5 — Execução na feature branch e conclusão | P2 | FR-026–031 | SC-007 |

## Format: `[ID] [P?] [Story] Description`

- **[P]**: pode rodar em paralelo (arquivos diferentes, sem dependência de tarefa pendente)
- **[Story]**: história da spec (US1…US5)

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: governança e esqueleto dos módulos novos

- [x] T001 Emendar `.specify/memory/constitution.md` para 2.0.0 (research R1): reescrever o Princípio III como "Epic Lifecycle & Spec-Driven Workflow" (PRD aprovado → épico técnico com decisões ligadas a requisitos, cada uma aprovada ou revisada → aprovação cria a feature branch com ADRs e gera cards → cards executam e mergeiam na feature branch → PR de feature para a main conclui o épico). No Princípio II, trocar "Delivery" por "Epic", permitir cards de épico em qualquer quadro e registrar que cards de épico com feature branch partem dela e mergeiam nela na coluna final. Atualizar o Sync Impact Report (1.4.0 → 2.0.0, MAJOR, fonte `specs/029-epics-replace-deliveries`, ADR-0019) e `Last Amended: 2026-11-02`
- [ ] T002 [P] Criar módulos vazios com docstring: `backend/app/models/tech_decision.py`, `backend/app/services/epic_technical.py`, `backend/app/services/epic_execution.py`, `backend/app/schemas/tech_decision.py`, `frontend/src/components/epic/` (pasta), `frontend/src/utils/lineDiff.ts`; e arquivos de teste vazios `backend/tests/test_epics.py`, `backend/tests/test_epic_technical.py`, `backend/tests/test_epic_execution.py`, `backend/tests/test_migration_0016.py`, `backend/tests/test_ws_protocol_v7.py`, `runner/tests/test_epic_jobs.py`, `runner/tests/test_merge_pull_request.py`
- [ ] T003 [P] Criar o `gh` falso para testes do runner em `runner/tests/fixtures/fake_gh.py` + fixture `fake_gh` em `runner/tests/conftest.py`: script em `PATH` que registra as chamadas num JSON e responde a `pr view`, `pr create [--draft]`, `pr edit`, `pr ready`, `pr merge`, `repo view --json …Allowed` conforme o estado configurado pelo teste (PR existente, conflito, estado `MERGED`/`CLOSED`)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: rename Delivery → Epic, remoção de fases e protocolo v7 sem `STAGE_*`. Todas as histórias dependem disto.

**⚠️ CRITICAL**: nenhuma história começa antes desta fase.

### Modelos e migração

- [x] T004 Renomear `backend/app/models/delivery.py` → `backend/app/models/epic.py`: classe `Epic` (`__tablename__ = "epics"`), remover `DeliveryStageData`, `phase` e `stages`; adicionar os campos de data-model.md (`status`, `prd`, `prd_approved_at/by_id`, `technical_summary`, `technical_revision`, `approved_at/by_id/approved_revision`, `target_board_id`, `feature_branch`, `feature_pr_url`, `feature_pr_state`, `cards_generated_revision`, `prepare_error`, `completed_at`) e as relações `cards`, `source_idea`, `technical_conversation`, `decisions`, `rounds`
- [x] T005 [P] Renomear `backend/app/models/delivery_archive.py` → `backend/app/models/epic_archive.py` (`EpicArchiveEvent` com `epic_id` e `status` no lugar de `phase`; `EpicDeletion` com `epic_id`)
- [x] T006 Em `backend/app/models/enums.py`: adicionar `EpicStatus` (`planning`, `preparing`, `prepare_failed`, `executing`, `ready_for_merge`, `completed`), `FeaturePrState`, `TechRoundKind`, `DecisionReviewState`, `IdeaKind` (`product`, `technical`), `DiscoverTurnKind.TECH_CLOSE`, `DiscoverMessageKind.REVIEW_SCOPE`, `JobKind.EPIC`, `UsageSource.EPIC`, `PipelineScope.TECHNICAL`/`CARD_GENERATION` e alvos `TECHNICAL_TARGET`/`CARD_GENERATION_TARGET`; renomear `DeliveryArchiveAction` → `EpicArchiveAction`; remover `StageStatus`, `JobKind.STAGE`, `UsageSource.STAGE`, `PipelineScope.PHASE`, `DEFAULT_PHASES`, `FIXED_PHASES`, `TASK_BREAKDOWN`, `EXECUTION` e limites de fase
- [x] T007 [P] Implementar `TechRound`, `TechDecision`, `TechDecisionVersion` em `backend/app/models/tech_decision.py` conforme data-model.md (chave `D<n>` única por épico, PK composta `decision_id+version`, índice único parcial "no máx. uma rodada aberta por épico")
- [x] T008 [P] Alterar `backend/app/models/task_card.py` (`epic_id`, `requirement_refs`, `decision_keys`, `pr_url`, `pr_merged_at`), `backend/app/models/discover.py` (`kind`, `epic_id`, índice único parcial `epic_id WHERE kind='technical'`), `backend/app/models/project.py` (`adr_dir` default `docs/adr`; remover relação `phases`) e `backend/app/models/usage.py` (`epic_id` no lugar de `delivery_id`/`phase`)
- [x] T009 Remover `backend/app/models/delivery_phase.py` e atualizar `backend/app/models/__init__.py` (exports novos, sem os de Delivery/fases)
- [x] T010 Escrever `backend/alembic/versions/0016_epics.py` (research R2, R13): renomear tabelas/colunas/índices/FKs; criar `tech_rounds`, `tech_decisions`, `tech_decision_versions`; adicionar colunas; converter dados (fase `discovery` → `prd`; demais fases exceto `task_breakdown`/`execution` → `technical_summary` com `## <nome>`; `prd_approved_at` = `closed_at` da ideia de origem ou `created_at`; `status` = `executing`/`completed`/`planning` conforme cards); converter `usage_records.source='stage'` → `epic`; remover `delivery_stage_data`, `delivery_phase_configs`, `pipeline_steps` de escopo `phase`, coluna `deliveries.phase`, colunas `delivery_stage_data.queued_at`. `downgrade` recria a estrutura vazia de fases (documentar a perda de conteúdo no docstring)
- [x] T011 [P] Teste de migração em `backend/tests/test_migration_0016.py` no modelo de `test_migration_0013_data.py`: semear entregas (ativa com cards, arquivada com `report_snapshot`, sem conteúdo técnico, com fase personalizada, originada de ideia) em `0015`, aplicar `0016` e verificar PRD, `technical_summary`, `status`, cards/ideias vinculados, relatório e eventos de arquivo preservados (SC-006)

### Schemas, serviços e API renomeados

- [x] T012 Renomear schemas: `backend/app/schemas/delivery.py` → `epic.py` (`EpicCreate`, `EpicUpdate`, `EpicSummary`, `EpicRead` conforme contracts/rest-api.md), `delivery_report.py` → `epic_report.py`; remover `backend/app/schemas/phases.py` e `stage_config.py`; atualizar `task_card.py` (`epic_id`, `epic_title`, `requirement_refs`, `decision_keys`, `pr_url`, `pr_merged_at`), `board.py`, `discover.py` (`IdeaConfirmed.epic_id`), `slot_queue.py` (sem `kind="stage"`; `kind="epic"` com `epic_id`), `agents.py` (escopos de pipeline)
- [x] T013 Renomear serviços: `backend/app/services/deliveries.py` → `epics.py` (CRUD, `get_epic`, `list_epics`, `epic_summary`, sem `stage_of/update_stage/approve_stage/advance_delivery/execution_preview`), `delivery_archive.py` → `epic_archive.py`, `delivery_report.py` → `epic_report.py` (relatório sem fases: PRD, decisões aprovadas, cards, PRs, tokens); remover `backend/app/services/delivery_phases.py` e, se ficar sem uso, `task_parser.py` + `backend/tests/test_task_parser.py`
- [x] T014 Em `backend/app/services/projects.py` e `backend/app/services/agents.py`/`agent_presets.py`: remover `seed_defaults` de fases e pipelines de fase; pipelines aceitam escopos `discover`, `technical`, `card_generation` (no máx. um passo cada); criar presets "Arquiteto técnico" e "Gerador de cards" (o "Gerador de cards" fica para a US4, T068); `adr_dir` validado (relativo, sem `..`) no `ProjectUpdate`
- [x] T015 Em `backend/app/services/orchestrator.py`: remover despacho/fila/eventos de fase (`STAGE_*`, `queued_at` de estágio, worktree `delivery`), `active_card_filter` usa `Epic.archived_at`, fila do projeto passa a conter `card` e `epic`; `WorktreeKind = Literal["card", "epic"]`
- [x] T016 Em `backend/app/schemas/ws_messages.py` e `backend/app/api/websocket.py`: `RUNNER_PROTOCOL_VERSION = 7`; remover `STAGE_DISPATCH`/`STAGE_FINISHED`; adicionar `EPIC_DISPATCH`, `EPIC_FINISHED`, `JOB_FINISHED.error_code/pr_url/pr_merged`, `DISCOVER_DISPATCH.conversation_kind/context`, `LOG_STREAM` com `epic_id`, `WORKTREE_*` com `kind=epic`; eventos de frontend `EPIC_UPDATED/ARCHIVED/DELETED` no lugar de `DELIVERY_*`, sem `PHASES_UPDATED` (contracts/runner-protocol.md)
- [x] T017 [P] Teste de protocolo em `backend/tests/test_ws_protocol_v7.py` no modelo de `test_ws_protocol_v6.py`: runner v6 recusado; esquemas de `EPIC_DISPATCH`/`EPIC_FINISHED`; `JOB_FINISHED` com `error_code`; `STAGE_*` rejeitado
- [x] T018 Renomear `backend/app/api/v1/deliveries.py` → `epics.py` com as rotas de épico de contracts/rest-api.md (CRUD, archived, report, archive/restore/delete); remover `backend/app/api/v1/phases.py`; registrar em `backend/app/main.py`; atualizar `backend/app/core/permissions.py` e `backend/app/services/errors.py` (sem `PhasesChangedError/PhasesLockedError`; `TechnicalChangedError`, `EpicStateError`)
- [x] T019 Remover/reescrever testes de fase: apagar `backend/tests/test_delivery_phases.py`; renomear `test_deliveries.py`, `test_delivery_archive.py`, `test_delivery_report.py` para `test_epics.py`/`test_epic_archive.py`/`test_epic_report.py` com a API nova; ajustar `backend/tests/conftest.py` (fábricas de épico) e demais testes que citam entregas/fases (`test_cards.py`, `test_slot_queue.py`, `test_usage_*`, `test_discover_*`, `test_projects.py`)

### Runner v7 (base)

- [x] T020 Em `runner/agentic_runner/client.py` e `executor.py`: protocolo 7; remover `run_stage_job`/`build_stage_prompt`/`STAGE_*`; despachar `EPIC_DISPATCH` para `run_epic_job` (stub que responde `failed: not implemented` até US4); `LOG_STREAM` com `epic_id`
- [x] T021 Em `runner/agentic_runner/job_worktrees.py`: trocar `deliveries/<id>` por `epics/<id>` com `ensure_epic_worktree(epic_id, feature_branch, base_branch, log)` (branch em checkout; cria a partir de `origin/<base>` ou reusa `origin/<feature>`), `epic_path`, `WORKTREE_SYNC/RELEASE` com `kind=epic`; atualizar `runner/tests/test_job_worktrees.py` e `test_client.py`; texto do `--data-dir` em `cli.py`

### MCP e frontend (base)

- [x] T022 [P] Renomear `mcp-server/agentic_mcp/tools/deliveries.py` → `epics.py` com `list_epics`, `get_epic`, `create_epic`, `archive_epic`, `get_epic_report`, `list_epic_cards`; remover tools de fases de `config.py` (`get_phases`, `update_phases`, `update_phase_content`, `run_phase_pipeline`, `list_phase_runs`) e `advance_delivery`/`approve_phase`; `create_card`/`get_card`/`get_kanban_board` com `epic_id` em `kanban.py`/`read.py`; `confirm_idea` → `epic_id` em `discover.py`; escopos de pipeline em `config.py`; reescrever as instruções do servidor; atualizar `mcp-server/tests/unit/test_tools.py` e `mcp-server/tests/integration/test_flows.py`
- [x] T023 [P] Frontend base: tipos em `frontend/src/types/api.ts` (`Epic*`, `TechDecision*`, `EpicStatus`; sem `Delivery*`/`Phase*`), chamadas em `frontend/src/services/api.ts` (rotas `/epics`), rotas `epics` em `frontend/src/routes/paths.ts` e `AppRoutes.tsx` (+ testes), `frontend/src/hooks/useWebSocket.ts`/`logStore.ts`/`useSlotQueue.ts` com eventos `EPIC_*`, `frontend/src/test/utils.tsx` (fábricas)
- [x] T024 Remover UI de fases: `frontend/src/components/settings/DeliveryPhasesTab*`, `PhaseCardRow.tsx`, `PhaseFormModal*`, `phaseRules.ts`, `frontend/src/hooks/useProjectPhases.ts`, `usePhaseAutosave*`, `useDeliveryTitle.ts`; `frontend/src/pages/PipelinesPage.tsx` e `PipelineSettings.tsx` mostram Discover, Técnico e Geração de cards; ajustar `LogViewer.tsx`, `AgentRunList.tsx`, `StatusBadge.tsx`, `Sidebar.tsx` (item "Épicos")

**Checkpoint**: backend, runner, MCP e frontend compilam e passam nos testes sem nenhuma referência a Entrega/fase (`grep -ri "deliver\|phase"` só encontra migrações antigas e specs).

---

## Phase 3: User Story 1 - Épico como contêiner do trabalho de uma ideia (Priority: P1) 🎯 MVP

**Goal**: épico com abas Produto/Técnico/Tarefas, criado pelo Discover, lista Ativos/Arquivo, filtro no Kanban.

**Independent Test**: confirmar uma ideia → épico na aba Produto com PRD aprovado; Entregas antigas aparecem como épicos com cards (quickstart 1–2).

### Tests for User Story 1

- [x] T025 [P] [US1] Testes de API em `backend/tests/test_epics.py`: criar épico (PRD aprovado pelo criador), listar ativos/arquivados, `PATCH prd` só em `planning`, `GET /progress` (total, done, por quadro/coluna), arquivar/restaurar/excluir
- [x] T026 [P] [US1] Testes em `backend/tests/test_discover_api.py`: `confirm` cria épico com `prd`, `prd_approved_by` = quem confirmou, `IdeaConfirmed.epic_id`; `GET /ideas` não lista `kind=technical`
- [x] T027 [P] [US1] Testes em `backend/tests/test_cards.py`/`test_boards_api.py`: `create_card` com `epic_id` em quadro não padrão; `GET board?epic_id=` filtra

### Implementation for User Story 1

- [x] T028 [US1] Em `backend/app/services/discover.py` (`confirm_idea`): criar `Epic` com `prd`, `prd_approved_at/by_id`, `status=planning`; vincular `idea.epic_id`; listas filtram `kind=product`
- [x] T029 [US1] Em `backend/app/services/epics.py` e `backend/app/api/v1/epics.py`: `create_epic` (PRD aprovado pelo criador), `update_epic` (prd só em `planning`, `conflito/epic_state`), `epic_progress` e `GET /progress`; broadcast `EPIC_UPDATED`
- [x] T030 [US1] Em `backend/app/services/cards.py` e `boards.py`: remover a restrição "card de épico só no quadro padrão" (FR-025); filtro `epic_id` em `get_board`/`GET /boards/{bid}`; `TaskCardRead.epic_title`
- [x] T031 [P] [US1] Página de lista `frontend/src/pages/EpicsPage.tsx` + `frontend/src/components/epic/EpicsView.tsx` (abas Ativos/Arquivo, colunas título, estado, progresso, PR) reaproveitando `ArchiveDialog`/`DeleteDialog` movidos para `frontend/src/components/epic/`; remover `frontend/src/pages/DeliveriesPage.tsx` e `frontend/src/components/delivery/*`
- [x] T032 [US1] Página do épico `frontend/src/pages/EpicPage.tsx` + `frontend/src/components/epic/EpicHeader.tsx` (título, objetivo, badge de estado, links branch/PR, ações) e `EpicTabs.tsx` (abas `produto`/`tecnico`/`tarefas`, padrão `produto`) + hook `frontend/src/hooks/useEpic.ts` (carga + `EPIC_UPDATED`)
- [x] T033 [P] [US1] `frontend/src/components/epic/ProductTab.tsx`: PRD em Markdown, "PRD aprovado por X em D", edição só em Planejamento
- [x] T034 [P] [US1] `frontend/src/components/epic/TasksTab.tsx`: barra `done/total`, contagem por quadro/coluna, "Abrir no Kanban" → quadro alvo (ou padrão) com `?epic=<id>`
- [x] T035 [US1] Kanban: `frontend/src/components/kanban/Board.tsx` lê `?epic=` e mostra chip removível "Épico: <título>"; `Card.tsx` mostra o título do épico; `CardFormDialog.tsx` troca "Entrega" por "Épico" e aceita qualquer quadro
- [x] T036 [P] [US1] Discover: `frontend/src/pages/IdeaReviewPage.tsx`/`IdeaChatPage.tsx`/`IdeaSideCard.tsx` navegam para `/epics/:epicId/produto` e exibem "Épico"
- [x] T037 [P] [US1] Testes de frontend: `frontend/src/components/epic/EpicsView.test.tsx`, `EpicTabs.test.tsx`, `TasksTab.test.tsx`, `frontend/src/components/kanban/Board.test.tsx` (filtro por épico)

**Checkpoint**: US1 funcional e demonstrável sozinha (quickstart 1–2).

---

## Phase 4: User Story 2 - Refinar o épico técnico num chat (Priority: P1)

**Goal**: conversa técnica no modelo do Discover que gera resumo e decisões versionadas ligadas a requisitos.

**Independent Test**: iniciar refinamento, responder perguntas, fechar → resumo e decisões com refs, todas em Aprovado (quickstart 3).

### Tests for User Story 2

- [x] T038 [P] [US2] Testes do envelope em `backend/tests/test_discover_envelope.py`: tipo `decisions` válido; `requirement_refs` com padrão `RF/RNF/US-NN` ou trecho ≤ 200; vazio exige `cross_cutting`; campos obrigatórios; inválido vira texto (contracts/agent-envelope.md)
- [x] T039 [P] [US2] Testes em `backend/tests/test_epic_technical.py`: `technical/start` cria conversa `technical` + rodada `initial` e dispara turno (`conflito` se já existe; sem runner → aguardando); mensagens/respostas/cancelamento pelas rotas do Discover; `technical/close` → `TECH_CLOSE`; ao concluir, decisões `D1…Dn` versão 1, `technical_summary`, `technical_revision=1`, rodada fechada, todas `approved`
- [x] T040 [P] [US2] Teste de orquestração em `backend/tests/test_discover_orchestration.py`: `DISCOVER_DISPATCH` de conversa técnica leva `conversation_kind="technical"`, `context.prd`, `context.decisions`, agente do pipeline `technical` e roda na worktree de Discover sem ocupar vaga

### Implementation for User Story 2

- [x] T041 [US2] Em `backend/app/services/discover_envelope.py`: modelo `DecisionsEnvelope` (`summary`, `decisions[]`, `removed[]`) com as validações de contracts/agent-envelope.md; prompt do turno `close` do PRD pede `RF-NN`/`RNF-NN`/`US-NN`; prompt de `TECH_CLOSE` pede o envelope `decisions`
- [x] T042 [US2] Em `backend/app/services/discover.py`: suporte a `kind=technical` (pipeline `technical`, contexto PRD + decisões atuais + escopo de revisão no dispatch, `turn_kind` `tech_close`), sem `close_idea`/`confirm_idea` para conversas técnicas; `finish_turn` delega `TECH_CLOSE` para `epic_technical.apply_decisions`
- [x] T043 [US2] Em `backend/app/services/epic_technical.py`: `start_technical(epic)` (cria conversa + `TechRound initial`, primeira mensagem de sistema com título/objetivo), `close_round(epic)` (dispara `TECH_CLOSE`), `apply_decisions(epic, round, envelope)` (rodada `initial`: cria decisões com chaves `D<n>` atribuídas quando ausentes/repetidas; grava `technical_summary`, incrementa `technical_revision`, fecha a rodada, broadcast `EPIC_UPDATED`)
- [x] T044 [US2] Schemas em `backend/app/schemas/tech_decision.py` (`TechDecisionRead`, `TechDecisionVersionRead`, `TechRoundRead`) e rotas em `backend/app/api/v1/epics.py`: `POST technical/start`, `POST technical/close`, `GET decisions/{key}/versions`; `EpicRead` com `technical_conversation_id`, `open_round`, `decisions` (atual + anterior)
- [x] T045 [P] [US2] MCP em `mcp-server/agentic_mcp/tools/epics.py`: `start_technical_refinement`, `send_technical_message`, `answer_technical_questions`, `close_technical_refinement` (reaproveitando os helpers de `discover.py`) + testes em `mcp-server/tests/unit/test_tools.py`
- [x] T046 [US2] `frontend/src/components/epic/TechnicalTab.tsx`: estado vazio com "Iniciar refinamento técnico" (desabilitado sem runner, aviso como no Discover; texto técnico legado acima, se houver); rodada aberta reaproveita `ChatThread`, `ChatInput`, `QuestionCard`, `ThinkingIndicator`, "Interromper" de `frontend/src/components/discover/` + botão "Fechar refinamento"; sem rodada: resumo + `DecisionList` (somente leitura nesta história) + "Ver conversa"
- [x] T047 [P] [US2] `frontend/src/components/epic/DecisionList.tsx` e `DecisionRow.tsx` (modo leitura): chave, título, chips de requisito ou "Transversal", descrição/trade-offs/impactos recolhíveis, "Ver ADR", "Histórico (N versões)" via `GET versions`; âncora `#D<n>`
- [x] T048 [P] [US2] Testes `frontend/src/components/epic/TechnicalTab.test.tsx` e `DecisionRow.test.tsx`

**Checkpoint**: US2 funcional sobre US1 (quickstart 3).

---

## Phase 5: User Story 3 - Aprovar decisão por decisão (Priority: P1)

**Goal**: seletor Aprovado/Revisar por decisão, rodada de revisão com escopo reduzido, selo e diff, aprovação do épico com escolha de quadro.

**Independent Test**: revisar 2 de 3 decisões com comentário, fechar a rodada, ver só elas reescritas; aprovar com todas em Aprovado (quickstart 4).

### Tests for User Story 3

- [x] T049 [P] [US3] Testes em `backend/tests/test_epic_technical.py`: `POST technical/review` (≥ 1 item; chaves válidas; `revision` desatualizada → `conflito/technical_changed`; turno ativo/rodada aberta → `conflito`) abre rodada `review` com escopo, marca `review_state=review` + comentário, posta `REVIEW_SCOPE`, dispara turno; num épico aprovado invalida `approved_*` e volta a `planning` sem tocar cards (FR-020)
- [x] T050 [P] [US3] Testes de `apply_decisions` em rodada `review`: chave no escopo → nova versão; chave fora do escopo alterada → nova versão + `changed_in_round_seq`; chave nova → decisão nova; `removed` → `removed_at`; ao fechar, todas voltam a `approved`, comentários limpos, `technical_revision` +1
- [x] T051 [P] [US3] Testes de `POST approve`: exige `revision` atual, sem rodada aberta, nenhuma em `review`, `board_id` do projeto; registra `approved_at/by/revision`, `target_board_id`, `status=preparing` e chama o gancho de preparação (stub em US3, real em US4)

### Implementation for User Story 3

- [x] T052 [US3] Em `backend/app/services/epic_technical.py`: `submit_review(epic, revision, items, user)` e o ramo `review` de `apply_decisions` (escopo, fora do escopo, novas, removidas, reset para `approved`)
- [x] T053 [US3] Em `backend/app/services/epics.py`: `approve_epic(epic, revision, board_id, user)` com as validações de data-model.md e transição para `preparing`; ganchos `on_approved(epic)` chamando `epic_execution.start_preparation` (implementado em US4; até lá apenas mantém `preparing`)
- [x] T054 [US3] Rotas em `backend/app/api/v1/epics.py`: `POST technical/review`, `POST approve` (contracts/rest-api.md)
- [x] T055 [P] [US3] MCP: `submit_technical_review`, `approve_epic` (`board_id` UUID ou prefixo; padrão = quadro padrão) em `mcp-server/agentic_mcp/tools/epics.py` + testes
- [x] T056 [P] [US3] `frontend/src/utils/lineDiff.ts` (diff por linha via LCS, saída `{type: 'same'|'add'|'del', text}[]`) + `frontend/src/utils/lineDiff.test.ts`
- [x] T057 [P] [US3] `frontend/src/hooks/useApprovalDraft.ts`: estado `{key: {state, comment}}` no `localStorage` (`epic:<id>:rev:<n>`) com try/catch, descartado ao enviar ou quando `technical_revision` muda + teste
- [x] T058 [US3] `DecisionRow.tsx`: seletor segmentado **Aprovado | Revisar** (padrão Aprovado), textarea "O que te incomoda? (opcional)" ao marcar Revisar, selo "alterada nesta rodada" quando `changed_in_round_seq` = última rodada, "Ver diferenças" com `frontend/src/components/epic/DecisionDiff.tsx` (usa `lineDiff` sobre `previous`/`current`)
- [x] T059 [US3] `frontend/src/components/epic/ApprovalBar.tsx` + `ApproveDialog.tsx`: botão único "Aprovar épico" / "Enviar N para revisão"; diálogo com seletor de quadro (padrão pré-selecionado); aviso "Enviar invalida a aprovação; os cards existentes não mudam" em épico aprovado; "Aprovado por X em D"; `conflito/technical_changed` → aviso com "Recarregar"
- [x] T060 [US3] `TechnicalTab.tsx`: card de sistema para `REVIEW_SCOPE` ("Rodada de revisão: D2, D5" + comentários) no `MessageBubble`; lista de decisões em leitura durante a rodada
- [x] T061 [P] [US3] Testes `frontend/src/components/epic/ApprovalBar.test.tsx`, `DecisionRow.test.tsx` (seletor, comentário, selo, diff), `TechnicalTab.test.tsx` (envio de revisão e aprovação)

**Checkpoint**: US1–US3 entregam o planejamento completo sem tocar no GitHub (quickstart 1–4).

---

## Phase 6: User Story 4 - Da aprovação aos cards, com rastreabilidade (Priority: P2)

**Goal**: aprovar cria a feature branch com ADRs e PR draft; agente gera cards no quadro escolhido com refs; reaprovação atualiza ADRs; "Gerar cards para as mudanças".

**Independent Test**: aprovar com quadro não padrão → branch com ADRs, PR draft, cards com refs no Backlog (quickstart 5, 9).

### Tests for User Story 4

- [ ] T062 [P] [US4] Testes do runner em `runner/tests/test_epic_jobs.py` (repo git real com remoto bare + `fake_gh`): `prepare` cria `epic/<id8>-<slug>` a partir de `origin/main`, grava ADRs em `adrs[].path`, commita, faz push e cria PR `--draft` (reusa PR/branch existentes); `update_adrs` faz `pull --ff-only`, commita só com mudança; `generate_cards` roda os `steps` na worktree do épico e devolve `output`; falha de push/gh → `EPIC_FINISHED failed` com `error`
- [ ] T063 [P] [US4] Testes em `backend/tests/test_epic_execution.py`: aprovação inicial → `EPIC_DISPATCH prepare` com ADRs das versões aprovadas (caminho `<adr_dir>/<id8>-<key>-<slug>.md`) e PR com título/corpo; `EPIC_FINISHED prepare success` grava `feature_branch`/`feature_pr_url`/`feature_pr_state=open` e despacha `generate_cards`; `generate_cards success` cria cards no Backlog do `target_board_id` com `requirement_refs`/`decision_keys` (chaves desconhecidas descartadas), `cards_generated_revision`, `status=executing`; envelope inválido ou falha → `prepare_failed` com `prepare_error`; `prepare/retry`; reaprovação com branch → `update_adrs` sem cards → `executing`; `cards/generate` com `scope=changed` envia só decisões alteradas desde `cards_generated_revision` e os cards existentes; sem runner → fila; `prepare`/`update_adrs`/`generate_cards` ocupam vaga
- [ ] T064 [P] [US4] Testes do envelope `cards` em `backend/tests/test_discover_envelope.py` (≥ 1 card, título ≤ 300, ao menos um ref por card)

### Implementation for User Story 4

- [ ] T065 [P] [US4] Em `runner/agentic_runner/tools/github.py`: `ensure_pull_request(..., draft=False)`, `edit_pull_request_body`, `mark_ready`, `pull_request_state`; em `runner/agentic_runner/tools/git.py`: `write_files_and_commit(path, files, message)`, `push(path, branch)`, `pull_ff_only`
- [ ] T066 [US4] Em `runner/agentic_runner/executor.py`: `run_epic_job` com as ações `prepare`, `update_adrs`, `generate_cards` (com slot + lock de worktree, `_prepare_worktree`, prompt `build_card_generation_prompt(job)` com PRD, decisões, escopo e cards existentes) e `EPIC_FINISHED` (`pr_url`, `pr_state`, `output`); `finalize_pr`/`check_pr` ficam para US5
- [ ] T067 [US4] Em `backend/app/services/discover_envelope.py`: `CardsEnvelope` + `parse_cards_envelope` (contracts/agent-envelope.md)
- [ ] T068 [US4] Em `backend/app/services/epic_execution.py`: `start_preparation(epic)` (escolhe `prepare` ou `update_adrs`; monta ADRs, `commit_message`, PR title/body), `adr_files(epic)`, `feature_branch_name(epic)`, `dispatch_generate_cards(epic, scope)`, `on_epic_finished(msg)` (transições de data-model.md, criação dos cards via `boards.allocate_card_numbers` + `orchestrator.trigger_column`), `retry_preparation`, `generate_for_changes`
- [ ] T069 [US4] Em `backend/app/services/orchestrator.py`: despacho de `EPIC_DISPATCH` pela fila do projeto (`kind="epic"`, ocupa vaga para `prepare`/`update_adrs`/`generate_cards`), tratamento de `EPIC_FINISHED` → `epic_execution.on_epic_finished`, logs `LOG_STREAM` com `epic_id`, `WORKTREE_RELEASE kind=epic` ao arquivar/excluir o épico; ligar `epics.on_approved` → `start_preparation`
- [ ] T070 [US4] Rotas em `backend/app/api/v1/epics.py`: `POST prepare/retry`, `POST cards/generate` (validações de estado)
- [ ] T071 [P] [US4] MCP: `retry_epic_preparation`, `generate_epic_cards_for_changes`; `list_epic_cards` com refs e PR + testes
- [ ] T072 [US4] `TasksTab.tsx`: estado Preparando com passos "Criando branch e ADRs" → "Gerando cards" e logs do job (`LogViewer` com `epic_id`); Falha na preparação com motivo + "Tentar de novo"; botão "Gerar cards para as mudanças" quando `cards_generated_revision < approved_revision`; `EpicHeader.tsx` com links da feature branch e do PR
- [ ] T073 [US4] Kanban: detalhe do card (`frontend/src/components/kanban/Card.tsx` e o painel de card) mostra requisitos e decisões com links para `/epics/:id/tecnico#D<n>`
- [ ] T074 [P] [US4] Testes `frontend/src/components/epic/TasksTab.test.tsx` (preparando, falha, gerar para mudanças) e do card com refs

**Checkpoint**: aprovar um épico produz branch, ADRs, PR draft e cards rastreáveis (quickstart 5).

---

## Phase 7: User Story 5 - Execução na feature branch e conclusão pelo PR (Priority: P2)

**Goal**: cards partem da feature branch, PR do card aponta para ela, merge automático na coluna final, conflito volta ao agente, PR de feature pronto e conclusão no merge.

**Independent Test**: dois cards até a coluna final → PRs mergeados na feature branch, PR de feature pronto com relatório, merge → épico concluído (quickstart 6–8).

### Tests for User Story 5

- [ ] T075 [P] [US5] Testes do runner em `runner/tests/test_merge_pull_request.py` (`fake_gh`): escolhe o método permitido (merge → squash → rebase); sem commits além da base → sucesso sem PR; conflito/não mergeável → `JOB_FINISHED failed` + `error_code=merge_conflict`; ordem `ensure_pull_request` → `merge_pull_request` → agentes
- [ ] T076 [P] [US5] Testes do runner em `runner/tests/test_epic_jobs.py`: `finalize_pr` edita o corpo e marca pronto sem ocupar vaga; `check_pr` devolve `open/closed/merged` sem worktree
- [ ] T077 [P] [US5] Testes em `backend/tests/test_epic_execution.py`: `JOB_DISPATCH.base_branch` = feature branch para card de épico com branch e branch padrão para avulsos/legados; entrar na coluna final despacha job com `merge_pull_request` mesmo sem agentes (só cards de épico com branch); `merge_conflict` move o card para a última coluna com agentes antes da final, grava pendência de conflito no handoff e dispara; sucesso grava `pr_url`/`pr_merged_at` e arquiva; último card ativo arquivado ou excluído → `finalize_pr` com o relatório e `ready_for_merge`; poller despacha `check_pr` a cada 30 s e na conexão do runner; `merged` → `completed` + `completed_at` + `WORKTREE_RELEASE`; `closed` → mantém `ready_for_merge` com `feature_pr_state=closed`

### Implementation for User Story 5

- [ ] T078 [P] [US5] Em `runner/agentic_runner/tools/github.py`: `merge_pull_request(repo, branch, base)` (ensure PR, sem diff → None, método permitido via `gh repo view`, conflito → `MergeConflictError`)
- [ ] T079 [US5] Em `runner/agentic_runner/executor.py`: ação `merge_pull_request` no `run_card_job` (antes dos agentes; `MergeConflictError` → `error_code=merge_conflict`), `pr_url`/`pr_merged` no `JOB_FINISHED`; ações `finalize_pr` e `check_pr` no `run_epic_job` fora do `SlotLimiter`
- [ ] T080 [US5] Em `backend/app/services/orchestrator.py`: `base_branch` do `JOB_DISPATCH` pela feature branch do épico (R8); `epic` no payload do job; `COLUMN_ACTIONS` com `merge_pull_request` na coluna `FINAL_KEY` só para cards de épico com feature branch; entrada na coluna final despacha esses cards mesmo sem agentes; `JOB_FINISHED` grava `pr_url`/`pr_merged_at`; `error_code=merge_conflict` → `epic_execution.handle_merge_conflict(card)`
- [ ] T081 [US5] Em `backend/app/services/epic_execution.py` + `backend/app/services/handoffs.py`: `handle_merge_conflict` (última coluna com agentes antes da final no mesmo quadro, pendência "resolver conflito com a feature branch `<branch>`" no handoff, `trigger_column`); `on_card_closed(card)` chamado ao arquivar/excluir card de épico → se não restam cards ativos, `finalize_pr` com `epic_report` em Markdown e `status=ready_for_merge`
- [ ] T082 [US5] Poller em `backend/app/services/epic_execution.py` iniciado no lifespan de `backend/app/main.py`: a cada 30 s, para épicos `ready_for_merge` com runner online, despacha `check_pr` (sem vaga); também na conexão do runner; `on_epic_finished(check_pr)` aplica `merged`/`closed`; `completed` dispara `WORKTREE_RELEASE kind=epic`
- [ ] T083 [P] [US5] Prompt do card em `runner/agentic_runner/executor.py` (`build_card_prompt`): quando há `epic`, citar título do épico, feature branch e decisões atendidas pelo card
- [ ] T084 [US5] Frontend: `EpicHeader.tsx` mostra estado do PR de feature (aberto, pronto, fechado sem merge, mergeado) e "Concluído"; `Card.tsx` mostra link do PR do card e o aviso de conflito do handoff; `EpicsView.tsx` com "Aguardando merge"/"Concluído"
- [ ] T085 [P] [US5] Testes de frontend: `EpicHeader.test.tsx` (estados do PR) e `Card.test.tsx` (PR e conflito)

**Checkpoint**: ciclo completo ideia → main (quickstart 1–10).

---

## Phase 8: Polish & Cross-Cutting Concerns

- [ ] T086 [P] Atualizar `README.md`: seção de Épicos no lugar de Entregas/fases, requisito do `gh` autenticado com push/merge no runner, protocolo v7 (atualizar runner junto do backend), `adr_dir`
- [ ] T087 [P] Atualizar specs relacionadas com nota "substituído por 029/ADR-0019" em `specs/007-editable-delivery-phases/adr-0005-editable-delivery-phases.md` e `specs/023-phase-cards-autosave/adr-0014-phase-cards-autosave.md` (Status: Substituído)
- [ ] T088 Varredura final: `grep -rniE "deliver|entrega|phase|fase" backend/app runner/agentic_runner mcp-server/agentic_mcp frontend/src` só pode encontrar usos legítimos (ex.: textos de migração antigos); remover sobras
- [ ] T089 Rodar mypy/pyright e `tsc --noEmit` nos quatro pacotes e corrigir tipos
- [ ] T090 Executar os testes e cenários de `specs/029-epics-replace-deliveries/quickstart.md` e registrar o resultado

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: sem dependências. T001 (constituição) antes de qualquer merge.
- **Foundational (Phase 2)**: depende do Setup; **bloqueia todas as histórias**. Ordem interna: T004–T009 → T010–T011 → T012–T019; T020–T021 depois de T016; T022–T024 depois de T012/T018.
- **US1 (Phase 3)**: depende da Foundational.
- **US2 (Phase 4)**: depende de US1 (página e abas do épico).
- **US3 (Phase 5)**: depende de US2 (decisões existem).
- **US4 (Phase 6)**: depende de US3 (gate de aprovação); T062/T065–T066 (runner) podem começar logo após a Foundational.
- **US5 (Phase 7)**: depende de US4 (feature branch existe); T075/T078 (runner merge) podem começar após a Foundational.
- **Polish (Phase 8)**: depois das histórias desejadas.

### Within Each User Story

- Testes escritos primeiro e falhando antes da implementação.
- Envelope/modelos → serviços → rotas → MCP → UI.

### Parallel Opportunities

- Phase 1: T002 e T003.
- Phase 2: T005, T007, T008 em paralelo após T004/T006; T011 e T017 em paralelo; T022 e T023 em paralelo.
- US1: T025–T027 juntos; T031, T033, T034, T036 juntos após T032.
- US2: T038–T040 juntos; T045, T047 em paralelo com T046.
- US3: T049–T051 juntos; T055–T057 juntos.
- US4: trilha do runner (T062, T065, T066) em paralelo com a trilha do backend (T063, T064, T067–T070).
- US5: trilha do runner (T075, T076, T078, T079, T083) em paralelo com o backend (T077, T080–T082).

---

## Parallel Example: User Story 4

```bash
# Trilha runner
Task: "T062 Testes de prepare/update_adrs/generate_cards em runner/tests/test_epic_jobs.py"
Task: "T065 Helpers git/gh em runner/agentic_runner/tools/github.py e git.py"

# Trilha backend
Task: "T063 Testes de preparação e geração em backend/tests/test_epic_execution.py"
Task: "T064 Testes do envelope cards em backend/tests/test_discover_envelope.py"
```

---

## Implementation Strategy

### MVP First (User Story 1)

1. Phase 1 + Phase 2 (rename, migração, remoção de fases, v7).
2. Phase 3 (US1).
3. **Parar e validar**: Entregas migradas aparecem como épicos; Discover cria épico; Kanban filtra por épico. Já elimina o stepper e o trabalho em dois lugares.

### Incremental Delivery

1. Fundação + US1 → épico como contêiner (MVP).
2. US2 + US3 → planejamento técnico com gate por decisão (sem GitHub).
3. US4 → branch, ADRs, PR draft e cards rastreáveis.
4. US5 → execução na feature branch e conclusão pelo PR.

Os incrementos batem com os três do plan.md: (a) Fundação + US1, (b) US2 + US3, (c) US4 + US5. Cada um pode virar um PR.

### Notes

- Runner e backend sobem juntos (v7): não publicar a Fundação sem a mudança do runner.
- Commitar por tarefa ou grupo lógico; graphify atualizado no PR (CLAUDE.md).
