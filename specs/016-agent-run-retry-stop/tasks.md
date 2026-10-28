---

description: "Lista de tarefas da feature 016: Reiniciar e Parar a Execução de um Agente no Card"
---

# Tasks: Reiniciar e Parar a Execução de um Agente no Card

**Input**: documentos de design em `/specs/016-agent-run-retry-stop/`

**Prerequisites**: plan.md, spec.md, research.md (R1–R14), data-model.md, contracts/card-steps-api.md, contracts/mcp-tools.md, contracts/ui-card-chain.md, quickstart.md, adr-0011-agent-step-restart.md

**Tests**: INCLUÍDOS. A constituição (V) exige pytest para rotas REST, mensagens WebSocket e migrações, e o plano (R14) lista os testes de backend, runner, MCP e frontend. Escreva ou ajuste cada teste antes da implementação e confirme que ele falha.

**Organization**: tarefas agrupadas por história de usuário da spec, em ordem de prioridade (P1: US1, US2; P2: US3, US4).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: pode rodar em paralelo (arquivos diferentes, sem dependência de tarefa incompleta)
- **[Story]**: história à qual a tarefa pertence
- Caminhos relativos à raiz do repositório

### Convenções

- Textos de interface, mensagens de erro e descrições de tools MCP em português; código, identificadores, comentários e nomes de teste em inglês, como no resto do repositório.
- Backend: erros via `backend/app/services/errors.py`, subclasses de `ConflictError` com `code` próprio, no padrão de `JobRunningError` e `CardNotEditableError`. Mensagens exatamente as da tabela R10 de `research.md`.
- Testes de backend: reaproveitar `client`, `make_project`, `issue`/`bearer` de `backend/tests/conftest.py`, o runner falso e `run_db` de `backend/tests/test_websocket_protocol.py`. Helpers usados por mais de um arquivo novo (ex.: montar uma cadeia de 3 agentes numa coluna, gravar `AgentRun` com status) vão para `conftest.py`.
- Frontend: styled-components (sem Tailwind), ícones de `lucide-react` (`Square`, `RotateCcw`, `Link2`), componentes base de `frontend/src/styles/ui`.
- "Run mais recente do passo `i`" = `AgentRun` com `card_id = card.id`, `scope = column`, `target = card.column`, `step_index = i`, maior `created_at`; se o `agent_id` dele difere do agente atual do passo, conta como sem run (`status = "not_run"`).
- Ações existentes do card (`retry`, `cancel`, `move`) mantêm o contrato (FR-015); só passam a zerar `resume_step_index`.

---

## Phase 1: Setup (governança)

**Purpose**: registrar a mudança de esquema e de protocolo antes de implementá-la (constituição, Governance; R13)

- [X] T001 Revisar `specs/016-agent-run-retry-stop/adr-0011-agent-step-restart.md` contra o plano final: confirmar que cobre `task_cards.resume_step_index` (migração `0009`), `JOB_DISPATCH.previous_output`, protocolo do runner v3 com recusa 4426 de runners v2 e a limitação conhecida de R5 (sem `entered_column_at`). Mudar o status de "Proposed" para "Accepted".

---

## Phase 2: Foundational (pré-requisitos bloqueantes)

**Purpose**: esquema, protocolo v3 (cloud e runner), erros, despacho a partir de um passo e a visão da cadeia com as regras de R5. Bloqueia todas as histórias.

**⚠️ CRITICAL**: nenhuma história começa antes desta fase.

### Tests (Foundational) ⚠️

- [X] T002 [P] Em `backend/tests/test_migrations.py`, adicionar `test_0009_adds_card_resume_step`: com a migração até `0008`, inserir um card; aplicar `0009`; verificar que `task_cards.resume_step_index` existe, é nullable e o card existente fica com `NULL`; aplicar o downgrade para `0008` e verificar que a coluna sumiu. Confirmar que `test_migration_matches_models` continua passando.
- [X] T003 [P] Em `backend/tests/test_websocket_protocol.py`: (a) registro do runner falso com `protocol_version = 2` recebe `ERROR` "Runner outdated: upgrade agentic-runner (protocol 3 required)" e close `4426`; `3` é aceito (atualizar os testes existentes que registram com `2`); (b) `JobDispatch` serializa `previous_output` presente e `null` e aceita `steps` começando em `step_index > 0`.
- [X] T004 [P] Em `runner/tests/test_executor.py`: (a) um job com `previous_output = "X"` e o primeiro passo com `chain_previous = true` monta o prompt com "X" como saída do agente anterior (e o `AGENT_RUN_STARTED` traz `chained_input = "X"`); (b) sem `previous_output`, o comportamento atual se mantém; (c) `AGENT_RUN_STARTED`/`AGENT_RUN_FINISHED` usam o `step_index` recebido (ex.: 1 e 2), sem renumerar. Em `runner/tests/test_client.py`, o `RUNNER_REGISTER` envia `protocol_version = 3`.
- [X] T005 [P] Criar `backend/tests/test_card_chain.py`, testando `services/card_chain.py` por tabela (data-model.md, "Regras"):
  - cadeia de 1, 3 e 4 passos com combinações de `success`/`failed`/`cancelled`/`skipped`/sem run: `status`, `can_restart`, `can_stop` e `restart_blocked_reason` de cada passo;
  - card `idle` → nenhum `can_restart`, motivo `card_not_restartable`; card arquivado → nenhum `can_restart`/`can_stop`;
  - card `running` → `can_stop` só no passo cujo run mais recente é do `current_job_id` e está `running`; os demais com motivo `card_busy`;
  - run mais recente com `agent_id` diferente do agente atual do passo (cadeia reordenada) → `latest_run = null`, `status = "not_run"`, e os passos seguintes com `previous_step_not_done`;
  - dois jobs para o mesmo passo → `latest_run` é o mais novo; runs de outra coluna são ignorados;
  - `previous_output_for(card, n)`: `None` para `n = 0` ou passo `n` sem `chain_previous`; senão o `output` do run mais recente com sucesso do passo `n - 1`;
  - coluna sem agentes → `steps == []`.
- [X] T006 [P] Em `backend/tests/test_cards.py`, adicionar um caso de `GET /api/v1/cards/{id}/chain`: 200 com o formato de `contracts/card-steps-api.md` (campos `card_status`, `current_job_id`, `resume_step_index`, `steps[*].agent`, `agent_version`, `latest_run`), 404 para card inexistente, e `TaskCardRead` com `resume_step_index` em `GET /cards/{id}`.

### Implementation (Foundational)

- [X] T007 Criar `backend/alembic/versions/0009_card_resume_step.py` (revision `"0009"`, down_revision `"0008"`), docstring citando ADR-0011: `upgrade` com `batch_alter_table("task_cards")` → `add_column(sa.Column("resume_step_index", sa.Integer(), nullable=True))`; `downgrade` remove a coluna. Fazer T002 passar.
- [X] T008 [P] Em `backend/app/models/task_card.py`, adicionar `resume_step_index: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)`.
- [X] T009 [P] Em `backend/app/schemas/task_card.py`, adicionar `resume_step_index: int | None` a `TaskCardRead` e criar `StepActionRequest(BaseModel)` com `agent_id: uuid.UUID`.
- [X] T010 [P] Em `backend/app/schemas/ws_messages.py`, `RUNNER_PROTOCOL_VERSION = 3` e `JobDispatch.previous_output: str | None = None`. Conferir que a recusa em `backend/app/api/websocket.py` (linha ~57) já usa a constante. Fazer T003 passar.
- [X] T011 [P] Em `runner/agentic_runner/executor.py` (`_run_steps`, linha ~229), iniciar com `answer: str | None = job.get("previous_output")`; em `runner/agentic_runner/client.py`, `PROTOCOL_VERSION = 3`. Fazer T004 passar.
- [X] T012 [P] Em `backend/app/services/errors.py`, criar `ChainChangedError` (`chain_changed`), `PreviousStepNotDoneError` (`previous_step_not_done`), `CardBusyError` (`card_busy`), `AgentNotRunningError` (`agent_not_running`) e `CardNotRestartableError` (`card_not_restartable`, mensagem configurável para `idle` vs. arquivado), todos `ConflictError`, mensagens da tabela R10. Conferir que o handler de erros da API devolve `{"detail", "code"}` para eles.
- [X] T013 [P] Criar `backend/app/schemas/card_chain.py` com `ChainStepRead` e `CardChainRead` conforme data-model.md (`status: AgentRunStatus | Literal["not_run"]`, `latest_run: AgentRunRead | None`, `agent: AgentSummary` reaproveitando o schema de resumo já usado em `AgentRunRead`/pipeline).
- [X] T014 Criar `backend/app/services/card_chain.py` (docstring: regras únicas de reiniciar/parar para API e MCP, R5):
  - `async load_chain(session, card) -> tuple[list[PipelineStep], dict[int, AgentRun | None]]`: passos da cadeia atual da coluna (mesma consulta que `trigger_column` usa) e o run mais recente válido de cada passo, em uma consulta por passos e uma por runs do card;
  - `card_restartable(card)`, `can_stop(card, i, latest)`, `can_restart(card, i, latest)` e `restart_blocked_reason(...)` conforme data-model.md;
  - `async build_chain_view(session, card) -> CardChainRead`;
  - `async previous_output_for(session, card, steps, latest, n) -> str | None`;
  - `async validate_restart(session, card, step_index, agent_id)` e `async validate_stop(...)`: levantam os erros de T012 na ordem do contrato (`card_not_restartable` → `card_busy` → `chain_changed` → `previous_step_not_done`; stop: `chain_changed` → `agent_not_running`) e devolvem `(steps, latest)` para reuso.
  Fazer T005 passar.
- [X] T015 Em `backend/app/services/orchestrator.py`, refatorar `_dispatch_card_job(session, card, steps, start_index: int = 0, previous_output: str | None = None)`: `_pending_runs` e `step_specs` só para `steps[start_index:]`, mantendo o `step_index` original de cada `PipelineStep`; `JobDispatch.previous_output = previous_output`; zera `card.resume_step_index`. Sem mudança de comportamento para `start_index = 0` (os testes atuais de `test_websocket_protocol.py` continuam passando).
- [X] T016 Em `backend/app/api/v1/cards.py`, adicionar `GET /cards/{card_id}/chain` (`response_model=CardChainRead`) chamando `card_chain.build_chain_view`; mesma autorização de `GET /cards/{card_id}/runs`. Fazer T006 passar.
- [X] T017 [P] Em `frontend/src/types/api.ts`, adicionar `ChainStepStatus`, `ChainStep`, `CardChain` (data-model.md) e `TaskCard.resume_step_index: number | null`; corrigir fixtures de teste que constroem `TaskCard`.
- [X] T018 [P] Em `frontend/src/services/api.ts`, adicionar `getCardChain`, `restartCardStep(cardId, stepIndex, agentId)` e `stopCardStep(cardId, stepIndex, agentId)` exatamente como em `contracts/ui-card-chain.md`.
- [X] T019 Rodar `cd backend && uv run alembic upgrade head && uv run pytest && uv run mypy app` e `cd runner && uv run pytest`; corrigir regressões.

**Checkpoint**: o banco tem `resume_step_index`; cloud e runner falam o protocolo v3; o orquestrador sabe despachar a partir de um passo com `previous_output`; `GET /cards/{id}/chain` devolve status e permissões por passo. Nada visível mudou na interface.

---

## Phase 3: User Story 1 - Reiniciar um agente que falhou (Priority: P1) 🎯 MVP

**Goal**: no detalhe do card, a cadeia da coluna aparece com o status de cada agente; "Reiniciar agente" num passo elegível cria um job novo com os passos `N..fim`, o passo `N` recebe a saída do passo `N-1` e a cadeia segue como no fluxo automático (ações da coluna, auto-advance). Funciona com o runner offline (fila) e contra cliques duplicados.

**Independent Test**: coluna com `A → B → C`, `B` falhando; clicar "Reiniciar agente" em `B` → `A` não roda, `B` recebe a saída de `A`, `C` roda em seguida; o job anterior continua no histórico (quickstart, cenários 1, 2, 3, 5, 6, 8, 9).

### Tests for User Story 1 ⚠️

- [X] T020 [P] [US1] Criar `backend/tests/test_card_step_actions.py` com os casos de restart:
  - runner online: `POST /cards/{id}/steps/1/restart` com o `agent_id` de `B` → 200, card `running`, novo `current_job_id`; o runner falso recebe `JOB_DISPATCH` com `steps` de índices `[1, 2]` e `previous_output` = `output` de `A`; existem `AgentRun` `pending` só para os passos 1 e 2 no novo job; runs do job antigo inalterados (FR-010);
  - `B` sem `chain_previous` → `previous_output` `null`;
  - restart do passo 0 → `previous_output` `null`, cadeia inteira;
  - cadeia de 1 agente `failed` → restart aceito (FR-011);
  - fim do job com sucesso e `auto_advance` ligado → card movido para a próxima coluna; desligado → `ready_for_review` (FR-006);
  - restart de um passo já `success` com antecessores `success` → aceito;
  - erros: card `idle` → `card_not_restartable`; arquivado → `card_not_restartable`; `running` → `card_busy`; `agent_id` diferente ou `step_index` fora da cadeia → `chain_changed`; passo anterior `failed` → `previous_step_not_done`; Entrega arquivada → `delivery_archived`; em todos, o card não muda (FR-013);
  - token `read` → 403 (FR-016).
- [X] T021 [P] [US1] Em `backend/tests/test_card_step_actions.py`, casos de fila e concorrência:
  - sem runner: restart → card `queued`, `resume_step_index = 1`; conectar o runner falso (`on_runner_online`) → `JOB_DISPATCH` começa no passo 1 com `previous_output`, `resume_step_index` volta a `NULL`;
  - na fila, trocar o agente do passo 1 na cadeia antes de conectar → no despacho o card vai para `failed` com `last_error` orientando "Tentar novamente" e nenhum `JOB_DISPATCH` é enviado;
  - `retry`, `cancel` e `move` de um card com `resume_step_index` definido zeram o campo; `retry` despacha a cadeia inteira;
  - dois restarts simultâneos (`asyncio.gather`) → exatamente um 200 e um `409 card_busy`, um único job novo (R8).
- [X] T022 [P] [US1] Criar `frontend/src/components/runs/CardChain.test.tsx` (casos 2, 3, 4, 5, 6 e 7 de `contracts/ui-card-chain.md`): passo `failed` com `can_restart` mostra só "Reiniciar agente" e o clique chama `restartCardStep(cardId, i, agent_id)`; passo `skipped` sem permissão não tem botão; cadeia de 1 agente `failed` tem "Reiniciar agente"; botão desabilitado com a mutação pendente; 409 mostra a mensagem do servidor; card `queued` com `resume_step_index` mostra "Na fila: retoma a partir de {agente} quando o runner conectar."; coluna sem agentes não renderiza nada.
- [X] T023 [P] [US1] Em `frontend/src/hooks/useWebSocket.test.ts`: `AGENT_RUN_UPDATED` com `run.card_id` e `CARD_UPDATED` invalidam `['cardChain', cardId]`; `CARD_DELETED` remove a query; `AGENTS_CHANGED` invalida `['cardChain']`.
- [X] T024 [P] [US1] Em `frontend/src/components/runs/AgentRunList.test.tsx`: um job cujo primeiro run tem `step_index = 1` mostra "Execução mais recente · retomada a partir do passo 2" (e "Execução anterior · …" para jobs antigos).

### Implementation for User Story 1

- [X] T025 [US1] Em `backend/app/services/orchestrator.py`, adicionar `async restart_step(session, card, step_index, agent_id) -> TaskCard`:
  - `card_chain.validate_restart` (e `ensure_card_active` de `app/services/cards.py`, se ainda não estiver na rota);
  - runner online (`pick_runner`): compare-and-set `UPDATE task_cards SET status = running, current_job_id = :job WHERE id = :id AND status = :lido`; `rowcount == 0` → `CardBusyError`; então `_dispatch_card_job(..., start_index=step_index, previous_output=card_chain.previous_output_for(...))`;
  - sem runner: mesmo CAS para `queued` com `resume_step_index = step_index`;
  - `broadcast_card` e `_broadcast_runs` como em `trigger_column`.
  Fazer T020 passar.
- [X] T026 [US1] Em `backend/app/services/orchestrator.py`:
  - `trigger_column`: se `card.resume_step_index = N` não é `NULL`, revalidar com `card_chain` que o passo `N` ainda existe na cadeia atual e que todos os passos `< N` têm run mais recente `success` com o agente atual, e que o run mais recente do passo `N` (de qualquer agente), se existir, é do agente atual do passo; senão `chain_changed`. O `agent_id` original não é guardado: essa última regra cobre o cenário 6 do quickstart (`B` removido, `C` passa a ocupar o passo 1, cujo último run é de `B`). Se falhar: card `failed`, `last_error` = mensagem de `chain_changed`/`previous_step_not_done` + "Use 'Tentar novamente' para rodar a cadeia inteira.", `resume_step_index = NULL`, broadcast, sem `JOB_DISPATCH`. Se passar: despachar a partir de `N` com `previous_output`;
  - `retry_card`, `cancel_card` e `move_card` zeram `resume_step_index` antes de seguir.
  Fazer T021 passar.
- [X] T027 [US1] Em `backend/app/api/v1/cards.py`, adicionar `POST /cards/{card_id}/steps/{step_index}/restart` (`body: StepActionRequest`, `response_model=TaskCardRead`) com a mesma dependência de permissão e `ensure_card_active` de `retry`; chama `orchestrator.restart_step`.
- [X] T028 [P] [US1] Em `frontend/src/hooks/useWebSocket.ts`, adicionar `queryKeys.cardChain = (cardId) => ['cardChain', cardId]` e as invalidações de `contracts/ui-card-chain.md` (`AGENT_RUN_UPDATED`, `CARD_UPDATED`, `CARD_DELETED`, `AGENTS_CHANGED` e o evento de pipeline já tratado). Fazer T023 passar.
- [X] T029 [US1] Criar `frontend/src/components/runs/CardChain.tsx`: `useQuery(queryKeys.cardChain(cardId), api.getCardChain)`; `<ol aria-label="Agentes da coluna">` com um item `data-testid="chain-step-{step_index}"` por passo (`{n}. {agent.name}`, `v{agent_version}`, `CanWriteBadge`, `Link2` se `chain_previous`, status com `Status`/`RUN_STATUS_LABELS` de `AgentRunList`, `not_run` → "Não executado"); botão ícone `RotateCcw` com `aria-label`/`title` "Reiniciar agente" quando `can_restart`, via `useMutation(api.restartCardStep)`, desabilitado com a mutação pendente; `onError` mostra `ErrorText` com `errorMessage(error)` e invalida `cardChain`; nota de fila quando `card_status = queued` e `resume_step_index` definido. Exportar `RUN_STATUS_LABELS`/`Status` de `AgentRunList.tsx` se ainda não forem exportados. Fazer T022 passar (exceto o caso de "Parar", em US2).
- [X] T030 [US1] Em `frontend/src/components/terminal/LogViewer.tsx`, montar `<CardChain cardId={card.id} />` acima de `CardRuns`, sem mexer nos botões "Cancelar"/"Tentar novamente"/"Arquivar" (FR-015). Ajustar `LogViewer.test.tsx` se precisar mockar `getCardChain`.
- [X] T031 [P] [US1] Em `frontend/src/components/runs/AgentRunList.tsx`, rótulo "· retomada a partir do passo {step_index + 1}" para jobs cujo menor `step_index` é `> 0`. Fazer T024 passar.

**Checkpoint**: US1 completa. Um agente falho pode ser reiniciado pela interface, com runner online ou na fila; o MVP já resolve a dor principal.

---

## Phase 4: User Story 2 - Parar um agente em execução (Priority: P1)

**Goal**: "Parar agente" no passo em execução interrompe o job no runner; o passo fica "Cancelado", os seguintes "Não executado", o card `cancelled`, e o ícone vira "Reiniciar agente".

**Independent Test**: cadeia de 2 agentes; clicar "Parar agente" no 1º durante a execução → 1º `cancelled`, 2º `skipped`, card `cancelled`, ícone "Reiniciar agente" no 1º (quickstart, cenário 4).

### Tests for User Story 2 ⚠️

- [X] T032 [P] [US2] Em `backend/tests/test_card_step_actions.py`, casos de stop: com o runner falso e o passo 0 `running`, `POST /cards/{id}/steps/0/stop` → 200, card `cancelled`, `current_job_id = null`, runner falso recebe `JOB_CANCEL` do job; run 0 `cancelled`, run 1 `skipped`; em seguida `GET /chain` mostra `can_restart` no passo 0. Erros: stop no passo 1 `pending` → `agent_not_running`; card não `running` → `agent_not_running`; `agent_id` diferente → `chain_changed`; segundo stop → `agent_not_running`; token `read` → 403.
- [X] T033 [P] [US2] Em `frontend/src/components/runs/CardChain.test.tsx`, caso 1 do contrato: passo `running` com `can_stop` mostra só "Parar agente" (`aria-label`/`title`), variante `danger`, e o clique chama `stopCardStep(cardId, i, agent_id)`; desabilitado com a mutação pendente.

### Implementation for User Story 2

- [X] T034 [US2] Em `backend/app/services/orchestrator.py`, adicionar `async stop_step(session, card, step_index, agent_id) -> TaskCard`: `card_chain.validate_stop` e então o mesmo caminho de `cancel_card` (`_cancel_job`, `_close_runs_of_job`: `running → cancelled`, `pending → skipped`), card `cancelled`, `current_job_id = None`, `resume_step_index = None`, broadcasts. Extrair o corpo de `cancel_card` num helper se necessário para não duplicar. Fazer T032 passar.
- [X] T035 [US2] Em `backend/app/api/v1/cards.py`, adicionar `POST /cards/{card_id}/steps/{step_index}/stop` (`body: StepActionRequest`, `response_model=TaskCardRead`), mesma permissão e `ensure_card_active` de `cancel`.
- [X] T036 [US2] Em `frontend/src/components/runs/CardChain.tsx`, botão ícone `Square` "Parar agente" (variante `danger`) quando `can_stop`, via `useMutation(api.stopCardStep)`; no máximo um ícone por passo; mesmo tratamento de pendência e erro de US1. Fazer T033 passar.

**Checkpoint**: US1 e US2 completas: ciclo parar → reiniciar pela interface.

---

## Phase 5: User Story 3 - Reiniciar com a versão mais recente do agente (Priority: P2)

**Goal**: após editar um agente no catálogo, o reinício usa a configuração nova no passo reiniciado e nos seguintes (FR-009). O despacho novo já tira o snapshot no envio (R9); esta fase garante e expõe isso.

**Independent Test**: parar um agente, alterar suas instruções, reiniciar e verificar que o novo run registra `agent_snapshot.version` nova e o prompt alterado no `JOB_DISPATCH` (quickstart, cenário 2).

### Tests for User Story 3 ⚠️

- [X] T037 [P] [US3] Em `backend/tests/test_card_step_actions.py`: após um job com `B` `cancelled`, editar `B` e `C` via `PATCH` do catálogo; restart do passo 1 → `JOB_DISPATCH.steps[*].version`/`prompt` refletem a configuração nova de `B` e `C`; os novos `AgentRun` têm `agent_snapshot.version` nova; o run antigo mantém a versão antiga; `GET /chain` mostra `agent_version` atual. Caso na fila: editar `B` depois do restart sem runner e antes de conectar → o despacho usa a versão do momento do despacho.
- [X] T038 [P] [US3] Em `frontend/src/components/runs/CardChain.test.tsx`: `AGENTS_CHANGED` (via `useWebSocket`) faz a cadeia aberta ser refeita e mostrar o novo `v{agent_version}`.

### Implementation for User Story 3

- [X] T039 [US3] Conferir em `backend/app/services/orchestrator.py` que `restart_step` e o despacho a partir de `resume_step_index` recarregam `PipelineStep.agent` do banco (sem cache do card/sessão anterior; `session.refresh` ou consulta nova em `card_chain.load_chain`) antes de `step_specs`. Ajustar se T037 falhar.
- [X] T040 [US3] Em `frontend/src/components/runs/CardChain.tsx`, quando `latest_run.agent_snapshot.version` difere de `agent_version`, mostrar ao lado da versão um texto discreto "última execução: v{n}" (com `title` "O próximo reinício usará a versão atual"). Fazer T038 passar.

**Checkpoint**: o ciclo parar → ajustar → reiniciar usa a configuração nova e mostra isso.

---

## Phase 6: User Story 4 - Reiniciar e parar pelo MCP (Priority: P2)

**Goal**: `get_card_chain`, `restart_card_agent` e `stop_card_agent` com as mesmas regras e erros da interface (FR-012, SC-006).

**Independent Test**: roteiro "MCP" do quickstart (passos 1 a 5).

### Tests for User Story 4 ⚠️

- [X] T041 [P] [US4] Em `mcp-server/tests/contract/test_tools.py`: as três tools existem com os nomes do contrato; `get_card_chain` é READ_ONLY e chama `GET /cards/{id}/chain`; `restart_card_agent` e `stop_card_agent` são WRITE, exigem `card_id`, `step_index (int ≥ 0)` e `agent_id`, e chamam `POST /cards/{id}/steps/{i}/restart|stop` com `{"agent_id": …}`; a descrição de `retry_card` menciona `restart_card_agent`; as instruções do servidor mencionam `get_card_chain`.
- [X] T042 [P] [US4] Em `mcp-server/tests/integration/test_flows.py`: cadeia com passo falho → `get_card_chain` mostra `can_restart` no passo falho e `restart_blocked_reason = "previous_step_not_done"` no seguinte; `restart_card_agent` no seguinte → `conflito/previous_step_not_done`; no passo falho → card `running` ou `queued`; `stop_card_agent` num passo `pending` → `conflito/agent_not_running`; token `read` → `sem_permissao`.

### Implementation for User Story 4

- [X] T043 [P] [US4] Em `mcp-server/agentic_mcp/tools/read.py`, adicionar `get_card_chain(card_id: CardId)` com a descrição de `contracts/mcp-tools.md`, resumindo cada `latest_run` com `_run_view` (linha ~44), como `list_card_runs`.
- [X] T044 [P] [US4] Em `mcp-server/agentic_mcp/tools/kanban.py`, adicionar `restart_card_agent(card_id, step_index, agent_id)` e `stop_card_agent(card_id, step_index, agent_id)` com as descrições do contrato, no padrão de `retry_card`/`cancel_card` (linhas ~129–138); acrescentar à descrição de `retry_card` "Para reexecutar só a partir de um agente, use `restart_card_agent`."
- [X] T045 [US4] Em `mcp-server/agentic_mcp/server.py`, acrescentar às instruções: "Para reexecutar ou parar um agente específico do card, consulte `get_card_chain` e use `restart_card_agent` / `stop_card_agent`." Rodar `cd mcp-server && uv run pytest`.

**Checkpoint**: todas as histórias completas; UI e MCP passam pelas mesmas rotas e regras.

---

## Phase 7: Polish & Cross-Cutting Concerns

- [X] T046 [P] Em `README.md`, seção do Kanban: reiniciar/parar um agente do card (UI e MCP), comportamento na fila, e aviso de que o runner precisa ser atualizado para o protocolo 3 ("Runner outdated" em runners antigos).
- [X] T047 [P] Atualizar a seção de tools do MCP no `README.md` (ou `mcp-server/README.md`, se existir) com as três tools novas.
- [X] T048 Rodar a suíte completa: `cd backend && uv run pytest && uv run mypy app`; `cd runner && uv run pytest`; `cd mcp-server && uv run pytest`; `cd frontend && npm run typecheck && npm test`. Corrigir regressões.
- [ ] T049 Executar os cenários manuais 1–10 e o roteiro MCP de `specs/016-agent-run-retry-stop/quickstart.md` com um runner v3 real; confirmar que um runner v2 é recusado.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: sem dependências.
- **Foundational (Phase 2)**: depende de T001; bloqueia todas as histórias.
- **US1 (Phase 3)**: depende da Phase 2. É o MVP.
- **US2 (Phase 4)**: depende da Phase 2; no frontend, T036 depende de T029 (componente `CardChain`). O backend de US2 (T032, T034, T035) pode andar em paralelo com US1.
- **US3 (Phase 5)**: depende de T025/T026 (restart) e de T029 (UI).
- **US4 (Phase 6)**: depende das rotas de T016, T027 e T035; os testes de contrato (T041) podem ser escritos logo após a Phase 2.
- **Polish (Phase 7)**: depois das histórias desejadas.

### Within Phase 2

- T007 → T008 (modelo casa com a migração); T010 e T011 juntos (protocolo v3 dos dois lados).
- T012, T013 → T014 → T016. T015 depende de T010.
- T017, T018 independentes do backend.

### Within Each User Story

- Testes primeiro (devem falhar), depois serviço → rota → frontend.
- `orchestrator.py` é tocado por T015, T025, T026, T034 e T039: não paralelizar essas tarefas entre si.
- `CardChain.tsx` é tocado por T029, T036 e T040; `test_card_step_actions.py` por T020, T021, T032 e T037: sequenciais dentro do arquivo.

---

## Parallel Example: Phase 2

```text
T002 test_migrations.py   | T003 test_websocket_protocol.py | T004 runner tests
T005 test_card_chain.py   | T006 test_cards.py
T008 models/task_card.py  | T009 schemas/task_card.py | T010 ws_messages.py | T011 runner
T012 errors.py            | T013 schemas/card_chain.py | T017 types/api.ts | T018 services/api.ts
```

## Parallel Example: User Story 1

```text
T020/T021 test_card_step_actions.py | T022 CardChain.test.tsx | T023 useWebSocket.test.ts | T024 AgentRunList.test.tsx
Depois: T025→T026→T027 (backend) em paralelo com T028, T031 (frontend); T029→T030
```

## Parallel Example: User Story 4

```text
T041 contract tests | T042 integration tests
T043 read.py        | T044 kanban.py
```

---

## Implementation Strategy

### MVP First (User Story 1)

1. Phase 1 (ADR) e Phase 2 (fundação: migração, protocolo v3, visão da cadeia).
2. Phase 3 (US1): reiniciar pela interface, com fila e CAS.
3. **Parar e validar**: cenários 1, 2, 3, 5, 6, 8 e 9 do quickstart.

### Incremental Delivery

1. Fundação → US1 (MVP: reiniciar).
2. US2 (parar) → ciclo completo na interface.
3. US3 (versão mais recente) → verificação e indicação de versão.
4. US4 (MCP) → paridade com assistentes.
5. Polish → README, suíte completa, quickstart manual.

### Notes

- O runner precisa ser atualizado junto com o backend (protocolo 3): publicar os dois na mesma entrega.
- Limitação aceita (R5): se o card volta a uma coluna e espera na fila antes de rodar, "run mais recente" ainda se refere à visita anterior.
