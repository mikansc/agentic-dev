---

description: "Lista de tarefas — 028 Execução de jobs do runner em worktrees isoladas"
---

# Tasks: Execução de jobs do runner em worktrees isoladas

**Input**: documentos de `/specs/028-runner-worktree-jobs/`

**Prerequisites**: plan.md, spec.md, research.md (R1–R25), data-model.md, contracts/ (runner-protocol, api-and-events, ui), quickstart.md, adr-0018-runner-job-worktrees.md

**Tests**: incluídos. O Princípio V da constituição exige pytest para todo protocolo WebSocket, contrato de mensagem e endpoint REST. Os testes do runner usam repositórios git temporários reais, como `runner/tests/test_discover_worktree.py`. Os testes existentes de handoff (027) e de quadros (026) são gate de regressão e não mudam de expectativa (SC-010).

**Base de código**: esta lista parte do código com as features 026 (vários quadros) e 027 (handoff, protocolo v5, migração 0014). Números novos: protocolo **v6**, migração **`0015`** (`down_revision = "0014"`), ADR **0018** (research R20).

**Organization**: uma fase por história da spec, na ordem de prioridade:

| História | Prioridade | FRs | SCs |
|---|---|---|---|
| US1 — Jobs de card e de fase isolados do clone do usuário | P1 🎯 MVP | FR-001–011, FR-040, FR-041 | SC-001, SC-010 |
| US2 — Vários jobs em paralelo, com limite por projeto | P1 | FR-012–017 | SC-002, SC-004, SC-005 |
| US3 — Fila "Aguardando vaga" visível | P2 | FR-018–029 | SC-003, SC-006, SC-007 |
| US4 — Comando de setup da cópia de trabalho | P2 | FR-030–035 | SC-009 |
| US5 — Limpeza das cópias no fim do ciclo | P3 | FR-036–039 | SC-008 |

## Format: `[ID] [P?] [Story] Description`

- **[P]**: pode rodar em paralelo (arquivos diferentes, sem dependência de tarefa pendente)
- **[Story]**: história da spec (US1…US5)

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: esqueleto dos módulos novos

- [X] T001 [P] Criar os módulos com docstring `runner/agentic_runner/job_worktrees.py` (worktrees de card e de entrega, research R12–R16) e `runner/agentic_runner/slots.py` (limite redimensionável, R11), e os arquivos de teste vazios `runner/tests/test_job_worktrees.py` e `runner/tests/test_slots.py`
- [X] T002 [P] Criar `backend/app/schemas/slot_queue.py` com `SlotQueueItem` (`kind: Literal["card","stage"]`, `card_id`, `board_id`, `delivery_id`, `phase`, `position`) e `SlotQueueRead(items: list[SlotQueueItem])`, conforme contracts/api-and-events.md

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: esquema, enums, protocolo v6 e primitivas do runner usadas por todas as histórias

**⚠️ CRITICAL**: nenhuma história começa antes desta fase terminar

### Backend — esquema e enums

- [X] T003 Criar a migração `backend/alembic/versions/0015_runner_worktrees.py` (`revision = "0015"`, `down_revision = "0014"`): `projects.max_parallel INTEGER NOT NULL server_default 2` com `CHECK (max_parallel BETWEEN 1 AND 8)`, `projects.worktree_setup_command TEXT NULL`, `task_cards.queued_at TIMESTAMPTZ NULL` com índice `(project_id, queued_at)`, `delivery_stage_data.queued_at TIMESTAMPTZ NULL`; `downgrade` remove tudo (data-model.md). Seguir o estilo de `0014_card_handoffs.py`
- [X] T004 [P] Em `backend/app/models/enums.py`: `CardStatus.WAITING_SLOT = "waiting_slot"` (comentário "runner online but no free slot"), `StageStatus.WAITING_SLOT = "waiting_slot"` e o novo `JobKind(StrEnum)` com `CARD = "card"`, `STAGE = "stage"`, `DISCOVER = "discover"`
- [X] T005 [P] Mapear `max_parallel: Mapped[int]` (default 2, `server_default="2"`) e `worktree_setup_command: Mapped[str | None]` (`Text`) em `backend/app/models/project.py`
- [X] T006 [P] Mapear `queued_at: Mapped[datetime | None]` (`DateTime(timezone=True)`) em `backend/app/models/task_card.py` e em `DeliveryStageData` de `backend/app/models/delivery.py`
- [X] T007 [P] Teste `backend/tests/test_migration_0015.py` (seguir `test_migration_0014.py`): upgrade preenche `max_parallel = 2` em projetos existentes, o CHECK recusa 0 e 9, e o downgrade remove as quatro colunas

### Backend — protocolo v6 e contagem de jobs

- [X] T008 Em `backend/app/schemas/ws_messages.py`: `RUNNER_PROTOCOL_VERSION = 6`, acrescentando ao comentário da constante "v5 would run jobs in the user's clone and ignore the slot limit and WORKTREE_* (feature 028, ADR-0018)"; `RunnerRegistered.max_parallel: int`; mensagens novas `RunnerConfig`, `WorktreeSync` (`cards: list[uuid]`, `deliveries: list[uuid]`), `WorktreeRelease` (`kind: Literal["card","delivery"]`, `id`); `JobDispatch.setup_command: str | None = None`; `StageDispatch.base_branch: str` e `StageDispatch.setup_command: str | None = None`; evento de navegador `SlotQueueEvent` (`type = "SLOT_QUEUE"`, `project_id`, `items: list[SlotQueueItem]`). Não mexer nos campos de quadro e handoff existentes (contracts/runner-protocol.md)
- [X] T009 Em `backend/app/services/connection_manager.py`: dataclass `ActiveJob(kind: JobKind, task_id: uuid.UUID | None)`; `RunnerConnection.active_jobs: dict[uuid.UUID, ActiveJob]`; propriedade `slot_jobs` (conta `CARD` + `STAGE`); `has_runner(project_id)`; `pick_runner(project_id, max_parallel: int | None = None)` conforme data-model.md. Em `backend/app/services/orchestrator.py`, adaptar todos os pontos que gravam ou leem `active_jobs`: `_dispatch_card_job` (`ActiveJob(CARD, card.id)`), `run_stage` (`STAGE`), `dispatch_discover_turn` (`DISCOVER`), `_cancel_job`, `cancel_discover_job` e `on_runner_lost`, que passa a decidir por `kind` em vez de buscar o `job_id` no JSON da fase (research R9)
- [X] T010 Em `backend/app/api/websocket.py`: recusar `protocol_version < 6` com o fluxo `RunnerOutdatedError` / `WS_RUNNER_OUTDATED` (4426) existente e incluir `max_parallel` do projeto no `RunnerRegistered`
- [X] T011 [P] Criar `backend/tests/test_ws_protocol_v6.py` (seguir `test_ws_protocol_v5.py`): runner v5 recusado com "Runner outdated" e 4426; runner v6 recebe `max_parallel`; `pick_runner` com e sem limite, ignorando jobs `DISCOVER` na contagem; `has_runner`. Ajustar `test_ws_protocol_v5.py` e `test_websocket_protocol.py` para registrar com versão 6 onde precisarem de um runner válido

### Runner — protocolo e primitivas

- [X] T012 Implementar `SlotLimiter` em `runner/agentic_runner/slots.py` com `asyncio.Condition`: `limit` inicial 1, `active`, `acquire()` (espera enquanto `active >= limit`), `release()`, `set_limit(n)` que notifica quem espera, e uso como `async with` (R11)
- [X] T013 [P] Testes em `runner/tests/test_slots.py`: limite respeitado com N tarefas concorrentes; `set_limit` maior libera quem espera; `set_limit` menor não interrompe quem já entrou e bloqueia novos até sobrar vaga (FR-016); cancelar quem espera não vaza vaga (R25)
- [X] T014 [P] Helpers em `runner/agentic_runner/tools/git.py`: `worktree_add(origin, path, branch, new_branch=None, start=None)`, `worktree_remove(origin, path)` (`--force`), `worktree_prune(origin)`, `branch_exists(repo, ref)`, `checked_out_at(stderr) -> Path | None` (parse de `is already checked out at` / `is already used by worktree at`), `is_clean(repo)` (`status --porcelain` vazio), `detach(repo)` (`checkout --detach`), `current_branch(path)`
- [X] T015 Em `runner/agentic_runner/client.py`: `PROTOCOL_VERSION = 6`; ao receber `RUNNER_REGISTERED`, ler `max_parallel` e chamar `executor.slots.set_limit` (o `Executor` ganha `self.slots = SlotLimiter()` em `runner/agentic_runner/executor.py`)
- [X] T016 [P] Atualizar `runner/tests/test_client.py`: o registro envia versão 6 e aplica o `max_parallel` recebido

**Checkpoint**: backend e runner falam v6; `SlotLimiter`, `ActiveJob` e os helpers de git existem; nenhum comportamento de job mudou

---

## Phase 3: User Story 1 — Jobs de card e de fase isolados do clone do usuário (Priority: P1) 🎯 MVP

**Goal**: cada job de card roda em `<data_dir>/worktrees/<project_id>/cards/<card_id>` no branch do card, em qualquer quadro; cada job de fase roda em `deliveries/<delivery_id>` em detached HEAD de `origin/<base>`. O clone `--repo` vira só origem. O `_repo_lock` sai. Handoff (027) e quadros (026) continuam iguais.

**Independent Test**: com limite 1, mover um card de Doing para Review (Doing produz handoff, Review consome) e rodar uma fase de entrega. O branch e o `git status` do clone ficam iguais antes e depois; o `commit_hash` é o HEAD da cópia do card; o primeiro agente de Review recebe o handoff de Doing; os arquivos de uma fase aparecem na seguinte (quickstart cenários 2, 3, 6, 14).

### Tests for User Story 1 ⚠️

> Escrever primeiro e confirmar que falham

- [X] T017 [P] [US1] Testes de `ensure_card_worktree` em `runner/tests/test_job_worktrees.py` com repositório git temporário e um remoto local: cria a worktree com branch novo a partir de `origin/<base>` → `<base>` → `HEAD`; reaproveita se o HEAD já é o branch; usa `origin/<branch>` quando só o remoto existe (FR-002, R13); recria após `rm -rf` da pasta, com `prune` antes do `add` (FR-006)
- [X] T018 [P] [US1] Testes de branch em checkout em `runner/tests/test_job_worktrees.py`: branch em checkout no clone limpo → detach, linha `⚠ Clone … foi desanexado` no log e sucesso; clone com mudanças → erro com a mensagem do R14; branch em outra worktree do usuário → erro citando o caminho (FR-007, FR-008)
- [X] T019 [P] [US1] Testes de `ensure_delivery_worktree` em `runner/tests/test_job_worktrees.py`: cria em detached HEAD de `origin/<base>`; na segunda chamada faz fetch e checkout detached **sem** `--force`, mantendo arquivos não rastreados e alterações rastreadas sem conflito; conflito ou fetch falho viram aviso no log e a fase segue na versão atual (R15)
- [X] T020 [P] [US1] Testes em `runner/tests/test_executor.py`: `cwd` do agente, `ensure_pull_request` e `head_commit` usam a worktree; o clone não muda de branch nem de status (SC-001); `commit_hash` = HEAD da worktree; dois jobs simultâneos com agente somente leitura só revertem a própria worktree; falha de worktree gera `JOB_FINISHED` `failed` sem `AGENT_RUN_STARTED` (FR-009); a primeira linha de sistema do job traz o caminho da worktree (FR-041); o Discover continua fora do `SlotLimiter` (FR-011)

### Implementation for User Story 1

- [X] T021 [US1] Implementar `JobWorktrees` em `runner/agentic_runner/job_worktrees.py`: construtor `(data_dir, origin_repo, project_id)`; `card_path(card_id)` e `delivery_path(delivery_id)`; `origin_lock: asyncio.Lock`; `lock(path)` com `dict[Path, asyncio.Lock]`; `prune()` sob o `origin_lock`
- [X] T022 [US1] Implementar `JobWorktrees.ensure_card_worktree(card_id, branch, base, log)` em `runner/agentic_runner/job_worktrees.py` seguindo R13, com as chamadas de git no clone sob o `origin_lock` e o tratamento do R14 usando `checked_out_at`, `is_clean` e `detach`; registrar no log o caminho da worktree
- [X] T023 [US1] Implementar `JobWorktrees.ensure_delivery_worktree(delivery_id, base, log)` em `runner/agentic_runner/job_worktrees.py` seguindo R15 (fetch sob o `origin_lock`; falha de fetch ou conflito viram aviso, como no `DiscoverWorktree`)
- [X] T024 [US1] Em `runner/agentic_runner/executor.py`: remover `_repo_lock`; criar `self.worktrees = JobWorktrees(self.data_dir, self.repo_path, project_id)` quando o `project_id` é definido pelo `RUNNER_REGISTERED` (R21; ajustar `runner/agentic_runner/client.py` para chamar um setter do executor); fazer `_run_agent`, `_run_step` e `_run_steps` receberem `cwd` explícito, usado também no `workspace_guard.snapshot/restore` e no `format_denials` (hoje usam `self.repo_path`)
- [X] T025 [US1] Reescrever `Executor.run_card_job` em `runner/agentic_runner/executor.py` na ordem do contrato: `async with self.slots` → `async with worktrees.lock(path)` → `ensure_card_worktree` → `JOB_STARTED` → `ensure_pull_request(path)` se `"ensure_pull_request" in job["actions"]` → `_run_steps(job, build_card_prompt…, log, handoff_finisher(job), cwd=path)` → `head_commit(path)`. Manter intactos `build_card_prompt` (seção de handoff no passo 0, instrução no último passo) e `handoff_finisher` (027)
- [X] T026 [US1] Reescrever `Executor.run_stage_job` em `runner/agentic_runner/executor.py` do mesmo jeito, com `ensure_delivery_worktree(job["base_branch"])`
- [X] T027 [US1] Remover de `runner/agentic_runner/executor.py` o uso de `git.checkout_branch` e `git.is_repo` no clone pelos jobs; remover `checkout_branch` de `runner/agentic_runner/tools/git.py` se não tiver outro uso
- [X] T028 [US1] Em `runner/agentic_runner/cli.py`: rodar `git worktree prune` no clone ao subir (FR-040) e ajustar a ajuda de `--repo` ("clone usado só como origem; os jobs rodam em worktrees próprias") e de `--data-dir` (guarda as worktrees dos jobs)
- [X] T029 [US1] Em `backend/app/services/orchestrator.py`: incluir `base_branch = project.default_branch` no `StageDispatch` de `run_stage` (`setup_command = None` por enquanto, também no `JobDispatch`); cobrir em `backend/tests/test_ws_protocol_v6.py`
- [X] T030 [US1] Rodar como gate de regressão `backend/tests/test_handoff_dispatch.py`, `backend/tests/test_card_handoffs.py`, `backend/tests/test_board_dispatch.py` e `runner/tests/test_executor_handoff.py`, ajustando só fixtures que dependam de `_repo_lock` ou do `cwd` no clone, sem mudar nenhuma expectativa de handoff ou de quadro (FR-010, SC-010)

**Checkpoint**: jobs isolados em worktrees; handoff e quadros iguais. O runner já aplica o `max_parallel` do registro (T015), mas o backend ainda despacha sem olhar vagas (chega na US2/US3)

---

## Phase 4: User Story 2 — Vários jobs em paralelo, com limite por projeto (Priority: P1)

**Goal**: `max_parallel` (1–8, padrão 2) editável na API, no MCP e na UI; o backend escolhe um runner com vaga e reenvia o limite com `RUNNER_CONFIG` quando ele muda.

**Independent Test**: mudar o limite para 3 com o runner online → aplicado sem reiniciar; 0 e 9 → 422. Com dois runners e limite 2, quatro jobs rodam juntos. Um turno de Discover começa com todas as vagas ocupadas (quickstart 11, 12, 13).

### Tests for User Story 2 ⚠️

- [X] T031 [P] [US2] Testes em `backend/tests/test_projects.py`: `GET` devolve `max_parallel` e `worktree_setup_command`; `PATCH` aceita 1..8 e recusa 0, 9 e `null` com 422; setup em branco vira `null` e acima de 2000 caracteres → 422; ao mudar `max_parallel`, cada runner conectado do projeto recebe `RUNNER_CONFIG`
- [X] T032 [P] [US2] Teste em `backend/tests/test_ws_protocol_v6.py`: com dois runners e `max_parallel = 2`, os despachos vão para o runner com menos `slot_jobs` e param em 4; um turno de Discover é despachado mesmo com as 4 vagas ocupadas (SC-005)
- [X] T033 [P] [US2] Teste em `runner/tests/test_client.py`: `RUNNER_CONFIG` chama `slots.set_limit` sem reconectar
- [X] T034 [P] [US2] Teste em `runner/tests/test_executor.py`: com limite 2, dois jobs de card em worktrees diferentes rodam ao mesmo tempo e um terceiro espera no `SlotLimiter` até um terminar

### Implementation for User Story 2

- [X] T035 [P] [US2] Em `backend/app/schemas/project.py`: `ProjectRead.max_parallel: int` e `ProjectRead.worktree_setup_command: str | None`; `ProjectUpdate.max_parallel: int | None = Field(default=None, ge=1, le=8)` com validador que recusa `null` explícito, e `worktree_setup_command: str | None` (até 2000; em branco → `None`)
- [X] T036 [US2] Em `backend/app/services/projects.py` (`update_project`): depois do commit, se `max_parallel` mudou, enviar `RunnerConfig` a cada runner de `orchestrator.connections.runners_for(project.id)`
- [X] T037 [US2] Em `backend/app/services/orchestrator.py`: `_dispatch_card_job` e `run_stage` passam a usar `pick_runner(project_id, project.max_parallel)`; até a fila da US3 existir, sem vaga mantém o comportamento atual de sem runner (`queued` / `NoRunnerError`)
- [X] T038 [US2] Em `runner/agentic_runner/client.py`: tratar `RUNNER_CONFIG` chamando `executor.slots.set_limit(max_parallel)` e registrar o novo limite no log local
- [X] T039 [P] [US2] No MCP: parâmetros opcionais `max_parallel` e `worktree_setup_command` em `update_project` de `mcp-server/agentic_mcp/tools/config.py`, com as descrições de contracts/api-and-events.md; incluir os dois campos em `PROJECT_FIELDS` de `mcp-server/agentic_mcp/tools/read.py`; teste em `mcp-server/tests/` seguindo os testes de projeto existentes
- [X] T040 [P] [US2] Em `frontend/src/types/api.ts`: `Project.max_parallel: number` e `Project.worktree_setup_command: string | null`
- [X] T041 [US2] Em `frontend/src/components/projects/ProjectSettingsForm.tsx`: seção "Execução no runner" com o campo numérico "Jobs em paralelo por runner" (min 1, max 8, ajuda e erro 422 inline, Styled Components), salvo pelo mesmo PATCH (contracts/ui.md)
- [X] T042 [P] [US2] Teste em `frontend/src/components/projects/ProjectSettingsForm.test.tsx`: o campo envia `max_parallel` no PATCH e mostra o erro 422

**Checkpoint**: o limite vem do projeto e chega aos runners; jobs rodam em paralelo até o limite

---

## Phase 5: User Story 3 — Fila "Aguardando vaga" visível (Priority: P2)

**Goal**: sem vaga, cards (de todos os quadros) e fases entram em `waiting_slot` numa fila FIFO única por projeto, drenada quando um job termina, um runner conecta ou o limite aumenta; o auto-avanço herda a vaga; a UI mostra a posição em tempo real.

**Independent Test**: limite 2, três cards movidos (dois no quadro padrão, um no segundo) → dois rodando e o terceiro "Aguardando vaga (1º)", que começa sozinho. Sem runner, o card fica "Aguardando runner" sem posição. Com limite 1, um card com auto-avanço herda a vaga (quickstart 1, 5, 15, 17).

### Tests for User Story 3 ⚠️

- [X] T043 [P] [US3] Testes em `backend/tests/test_slot_queue.py` (despacho de card): sem vaga → `waiting_slot` com `queued_at`; sem runner → `queued` com `queued_at`; com fila não vazia, um card movido à mão entra no fim da fila mesmo havendo vaga; `JOB_FINISHED` despacha o mais antigo; cards de quadros diferentes e fases intercalados em FIFO; dois `JOB_FINISHED` simultâneos não despacham o mesmo item duas vezes nem passam do limite (R10); `move_card` e `archive_card` tiram o card da fila; `retry_card` recusa `waiting_slot`; aumentar `max_parallel` drena a fila; ao conectar um runner, `queued` e `waiting_slot` saem numa só passada por `queued_at` (R19)
- [X] T044 [P] [US3] Testes de auto-avanço e handoff em `backend/tests/test_slot_queue.py`: com limite 1 e um item esperando, o card que termina numa coluna com `auto_advance` herda a vaga e é despachado antes do item que esperava, que continua 1º (R22); o handoff produzido é gravado antes do auto-avanço (027); um card que esperou vaga numa coluna consumidora recebe o handoff mais recente no momento do despacho, e falha com `HANDOFF_UNAVAILABLE` sem entrar na fila quando não há handoff (R23)
- [X] T045 [P] [US3] Testes de fase em `backend/tests/test_slot_queue.py`: `run_stage` sem vaga → `waiting_slot`; de novo → `ConflictError("Phase is waiting for a free slot")`; sem runner → `NoRunnerError`; o despacho a partir da fila recalcula `steps` e `context` (R18); fase em `waiting_slot` aparece em `active_work`
- [X] T046 [P] [US3] Teste do endpoint `GET /api/v1/projects/{id}/slot-queue` e do evento `SLOT_QUEUE` em `backend/tests/test_slot_queue.py`: só itens `waiting_slot`, posições globais ao projeto começando em 1, `board_id` nos itens de card
- [X] T047 [P] [US3] Testes de frontend: `frontend/src/hooks/useSlotQueue.test.ts` (carga inicial e atualização via `SLOT_QUEUE`) e casos de `waiting_slot` em `frontend/src/components/kanban/Card.test.tsx` ("Aguardando vaga (1º)" e tooltip)

### Implementation for User Story 3

- [X] T048 [US3] Em `backend/app/services/orchestrator.py`: `_slot_locks` e `_slot_lock(project_id)` (`asyncio.Lock` por projeto) envolvendo toda decisão "tem vaga → despacha"; o despacho interno usado pelo `drain_queue` não readquire o lock (R10)
- [X] T049 [US3] Em `backend/app/services/orchestrator.py`: `_dispatch_card_job(…, inherit_slot: bool = False)` — mantém a checagem de handoff da 027 antes de tudo; sob o lock: sem runner → `queued`; sem vaga, ou fila não vazia e `not inherit_slot` → `waiting_slot` (nos dois casos `queued_at = now()` e `resume_step_index` preservado); com vaga → `RUNNING`, `queued_at = None`, `ActiveJob(kind=CARD)`; propagar `inherit_slot` por `move_card` e `trigger_column`
- [X] T050 [US3] Em `backend/app/services/orchestrator.py`: extrair `_dispatch_stage(session, delivery, stage)`, que recalcula `steps` e `context` (R18) e grava `ActiveJob(kind=STAGE)`; `run_stage` sob o lock — fase já em `waiting_slot` → `ConflictError("Phase is waiting for a free slot")`; sem runner → `NoRunnerError`; sem vaga ou fila não vazia → `waiting_slot` com `queued_at`; senão `_dispatch_stage`
- [X] T051 [US3] Em `backend/app/services/orchestrator.py`: `drain_queue(project_id)` — sob o lock, busca a fila (cards `queued`/`waiting_slot` não arquivados com `active_card_filter()`, de todos os quadros, mais fases `waiting_slot` de entregas não arquivadas; `ORDER BY queued_at, id`) e despacha enquanto houver vaga (card: `trigger_column`, que respeita `resume_step_index` e o handoff do momento; fase: `_dispatch_stage`); termina com `broadcast_slot_queue`
- [X] T052 [US3] Em `backend/app/services/orchestrator.py`: em `handle_job_finished`, chamar `move_card(..., inherit_slot=True)` no auto-avanço e `drain_queue` no fim (depois do auto-avanço e do handoff); chamar `drain_queue` no fim de `handle_stage_finished`; reescrever `on_runner_online` para chamar `drain_queue` (removendo o loop atual por `updated_at`); `move_card` e `archive_card` zeram `queued_at` e chamam `broadcast_slot_queue` quando o card estava em `waiting_slot`
- [X] T053 [US3] Em `backend/app/services/orchestrator.py`: `slot_queue(session, project_id) -> SlotQueueRead` e `broadcast_slot_queue(project_id)` enviando `SlotQueueEvent` (contracts/api-and-events.md)
- [X] T054 [US3] Em `backend/app/services/projects.py`: chamar `orchestrator.drain_queue(project_id)` depois do `RUNNER_CONFIG` quando `max_parallel` mudou
- [X] T055 [P] [US3] Em `backend/app/api/v1/projects.py`: `GET /projects/{project_id}/slot-queue` com `response_model=SlotQueueRead` e a mesma permissão de leitura do projeto
- [X] T056 [P] [US3] Em `backend/app/services/delivery_archive.py`: `ACTIVE_CARD_STATUSES` inclui `CardStatus.WAITING_SLOT`, e fase em `StageStatus.WAITING_SLOT` entra em `active_work`; cobrir em `backend/tests/test_delivery_archive.py`
- [X] T057 [P] [US3] Em `mcp-server/agentic_mcp/server.py`: as instruções explicam o status `waiting_slot` ("aguardando vaga", começa sozinho) e mantêm `queued` como "sem runner online"
- [X] T058 [P] [US3] Em `frontend/src/types/api.ts`: `CardStatus` e `StageStatus` ganham `'waiting_slot'`; tipos `SlotQueueItem` e `SlotQueueEvent`; incluir `SLOT_QUEUE` na união de eventos usada por `frontend/src/hooks/useWebSocket.ts`
- [X] T059 [US3] Criar `frontend/src/hooks/useSlotQueue.ts`: carrega `GET /projects/{id}/slot-queue`, assina `SLOT_QUEUE` pelo `useWebSocket`, expõe `positionOfCard(cardId)` e `positionOfStage(deliveryId, phase)`
- [X] T060 [US3] Em `frontend/src/components/kanban/StatusBadge.tsx`: `LABELS.waiting_slot = 'Aguardando vaga'`, texto "Aguardando vaga (Nº)" com posição, cor `theme.colors.warning` sem pulso e tooltip do R7; passar a posição de `frontend/src/components/kanban/Board.tsx` para `Card.tsx` via `useSlotQueue`
- [X] T061 [P] [US3] Em `frontend/src/components/terminal/LogViewer.tsx`: `waiting_slot` fora de `RETRYABLE`; cobrir em `frontend/src/components/terminal/LogViewer.test.tsx`
- [X] T062 [US3] Em `frontend/src/components/delivery/StageEditor.tsx` e `frontend/src/components/delivery/PhaseStepper.tsx`: com `waiting_slot`, bloquear o editor como em `running`, desabilitar "Executar agentes" e mostrar "Aguardando vaga — posição N na fila"; mesmo estado no stepper

**Checkpoint**: fila FIFO por projeto com posição visível; auto-avanço herda a vaga; handoff e quadros iguais

---

## Phase 6: User Story 4 — Comando de setup da cópia de trabalho (Priority: P2)

**Goal**: comando opcional por projeto, executado dentro da worktree antes dos agentes, com saída no log; falha ou timeout deixa o job FAILED e a worktree não preparada; comando alterado roda de novo no próximo job.

**Independent Test**: setup `exit 1` → card FAILED com o log do setup e sem agentes; trocar para `echo ok` e *Tentar novamente* → setup e agentes rodam; alterar o setup → roda uma vez no próximo job (quickstart 7, 8).

### Tests for User Story 4 ⚠️

- [X] T063 [P] [US4] Testes em `runner/tests/test_job_worktrees.py`: marcador `<id>.state.json` fora da worktree; sem comando → `prepared = true`, `setup_hash = null`; setup com sucesso grava o hash; falha grava `prepared = false`; hash diferente faz rodar de novo; worktree preparada com o mesmo hash não roda o setup; timeout mata o processo e marca não preparada (R6); `AGENTIC_WORKTREE` e `AGENTIC_ORIGIN_REPO` disponíveis (R17)
- [X] T064 [P] [US4] Teste em `runner/tests/test_executor.py`: setup falho → `JOB_FINISHED` `failed` com `"Setup da worktree falhou (código 1); veja o log"` e nenhum `AGENT_RUN_STARTED`; o `LOG_STREAM` do setup usa `system` no cabeçalho e `stdout`/`stderr` na saída; cancelar o job durante o setup interrompe o processo (FR-035)
- [X] T065 [P] [US4] Teste em `backend/tests/test_ws_protocol_v6.py`: `JOB_DISPATCH` (inclusive no resume de `restart_step`) e `STAGE_DISPATCH` levam o `setup_command` do projeto

### Implementation for User Story 4

- [X] T066 [US4] Em `runner/agentic_runner/job_worktrees.py`: leitura e escrita do marcador `{"prepared", "setup_hash"}` (R16) e `prepare(path, setup_command, log)` com `run_streaming` em shell, `cwd = path`, env com `AGENTIC_WORKTREE` e `AGENTIC_ORIGIN_REPO`, `asyncio.wait_for(…, SETUP_TIMEOUT_SECONDS = 1800)` e cancelamento propagado (R1, R6, R17)
- [X] T067 [US4] Em `runner/agentic_runner/executor.py`: chamar `worktrees.prepare` em `run_card_job` e `run_stage_job` logo depois do `ensure_*_worktree`, dentro da vaga e fora do `origin_lock`; falha encerra o job antes dos agentes
- [X] T068 [US4] Em `backend/app/services/orchestrator.py`: preencher `setup_command = project.worktree_setup_command` no `JobDispatch` (todos os caminhos de `_dispatch_card_job`) e no `_dispatch_stage`
- [X] T069 [US4] Em `frontend/src/components/projects/ProjectSettingsForm.tsx`: `<textarea>` monoespaçado "Comando de setup da cópia de trabalho" com placeholder e ajuda de contracts/ui.md, salvo pelo mesmo PATCH; cobrir em `frontend/src/components/projects/ProjectSettingsForm.test.tsx`

**Checkpoint**: setup por projeto com reexecução por hash e timeout

---

## Phase 7: User Story 5 — Limpeza das cópias no fim do ciclo (Priority: P3)

**Goal**: o backend avisa o runner com `WORKTREE_RELEASE` quando um card é arquivado ou excluído e quando uma entrega é arquivada ou excluída; ao conectar, `WORKTREE_SYNC` remove o que sobrou com o runner offline (inclusive cards de quadros excluídos).

**Independent Test**: arquivar um card em produção e uma entrega → pastas somem e o branch continua; com o runner parado, arquivar um card e subir o runner → a cópia some; cancelar um job → a cópia fica (quickstart 9, 10, 16).

### Tests for User Story 5 ⚠️

- [X] T070 [P] [US5] Testes em `runner/tests/test_job_worktrees.py`: `release` remove a pasta e o `.state.json` e mantém o branch local; `release` de id inexistente não faz nada; `release` espera o lock de um job em andamento (FR-038); `sync` remove só ids fora das listas, pula worktrees com job rodando, nunca toca `discover/` e roda `prune` no fim
- [X] T071 [P] [US5] Testes em `backend/tests/test_worktree_release.py`: `archive_card` e `delete_card` enviam `WORKTREE_RELEASE kind=card` a todos os runners do projeto; `archive_delivery` e `delete_delivery` enviam `kind=delivery` mais um `card` por card da entrega; `cancel_card`, `stop_step` e `move_card(force=True)` **não** enviam (R4); ao conectar, o runner recebe `WORKTREE_SYNC` com os cards não arquivados de todos os quadros e as entregas não arquivadas, antes do despacho da fila
- [X] T072 [P] [US5] Teste em `runner/tests/test_client.py`: `WORKTREE_RELEASE` e `WORKTREE_SYNC` viram tarefas em segundo plano que não bloqueiam o loop de mensagens

### Implementation for User Story 5

- [X] T073 [US5] Em `runner/agentic_runner/job_worktrees.py`: `release(kind, id, log)` — espera `lock(path)`, roda `worktree_remove` sob o `origin_lock`, apaga o `.state.json`, falhas só no log local; `sync(cards, deliveries, log)` conforme contracts/runner-protocol.md
- [X] T074 [US5] Em `runner/agentic_runner/client.py` e `runner/agentic_runner/executor.py`: tratar `WORKTREE_RELEASE` e `WORKTREE_SYNC` como tarefas em segundo plano no executor e cancelá-las no `shutdown`
- [X] T075 [US5] Em `backend/app/services/orchestrator.py`: `release_worktree(project_id, kind, id)` e `release_worktrees(project_id, items)` enviando `WorktreeRelease` a todos os runners online do projeto; chamar em `archive_card`
- [X] T076 [P] [US5] Em `backend/app/services/cards.py`: `delete_card` chama `orchestrator.release_worktree(project_id, "card", card_id)` depois do commit
- [X] T077 [P] [US5] Em `backend/app/services/delivery_archive.py`: `archive_delivery` e `delete_delivery` liberam a worktree da entrega e as de cada card dela depois do commit
- [X] T078 [US5] Em `backend/app/api/websocket.py`: depois do `add_runner` e do `RunnerRegistered`, enviar `WorktreeSync` com os ids de cards não arquivados (todos os quadros) e de entregas não arquivadas do projeto, e então chamar `orchestrator.on_runner_online` (que drena a fila)

**Checkpoint**: worktrees removidas no fim do ciclo e reconciliadas na reconexão

---

## Phase 8: Polish & Cross-Cutting Concerns

- [X] T079 [P] Atualizar `runner/README.md` (ou o README do repositório): worktrees por job em `<data_dir>/worktrees`, clone `--repo` só como origem, desanexo automático, protocolo v6 exige `uv sync`, variáveis do setup e timeout de 30 minutos
- [X] T080 [P] Revisar mypy/pyright e TypeScript strict nos arquivos alterados (`backend/`, `runner/`, `mcp-server/`, `frontend/`)
- [X] T081 Rodar os testes automatizados de `specs/028-runner-worktree-jobs/quickstart.md` (backend, runner, frontend, mcp-server), incluindo os de handoff e quadros, e corrigir falhas
- [ ] T082 Executar os cenários manuais 1–18 de `specs/028-runner-worktree-jobs/quickstart.md` e registrar o resultado de cada um
- [ ] T083 Atualizar o graphify do repositório antes de abrir o PR (commit "chore: update graphify") e mirar o PR em `main`

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: sem dependências
- **Foundational (Phase 2)**: depende do Setup e bloqueia todas as histórias
- **US1 (Phase 3)**: depende só da Foundational
- **US2 (Phase 4)**: depende da US1 (paralelismo só é seguro com worktrees isoladas)
- **US3 (Phase 5)**: depende da US2 (`pick_runner` com `max_parallel`)
- **US4 (Phase 6)**: depende da US1; independente de US2/US3 (os campos do projeto vêm de T005 e T035 — se a US2 não estiver pronta, fazer o T035 junto)
- **US5 (Phase 7)**: depende da US1; independente de US2–US4
- **Polish (Phase 8)**: depois das histórias desejadas

### User Story Dependencies

```text
Foundational ─► US1 ─┬─► US2 ─► US3
                     ├─► US4
                     └─► US5
```

### Within Each User Story

- Testes primeiro, falhando
- Runner: `job_worktrees.py` → `executor.py` → `client.py`
- Backend: schemas → services → api/websocket
- Frontend: `types/api.ts` → hook → componentes

### Arquivos com muita disputa (não paralelizar entre si)

- `backend/app/services/orchestrator.py`: T009, T029, T037, T048–T053, T068, T075
- `runner/agentic_runner/executor.py`: T015, T024–T027, T067, T074
- `runner/agentic_runner/job_worktrees.py`: T021–T023, T066, T073
- `runner/agentic_runner/client.py`: T015, T024, T038, T074
- `frontend/src/components/projects/ProjectSettingsForm.tsx`: T041, T069
- `backend/tests/test_ws_protocol_v6.py`: T011, T029, T032, T065

### Parallel Opportunities

- Setup: T001 e T002 juntos
- Foundational: T004, T005, T006, T007 juntos; depois T011, T013, T014, T016 juntos
- US1: T017–T020 (testes) juntos
- Depois da US1, US4 e US5 podem andar em paralelo com a US2, respeitando os arquivos acima
- Em cada história, os testes [P] e as tarefas [P] de backend, MCP e frontend

---

## Parallel Example: User Story 1

```bash
Task: "Testes de ensure_card_worktree em runner/tests/test_job_worktrees.py"
Task: "Testes de branch em checkout em runner/tests/test_job_worktrees.py"
Task: "Testes de ensure_delivery_worktree em runner/tests/test_job_worktrees.py"
Task: "Testes de cwd/guard/commit_hash em runner/tests/test_executor.py"
```

## Parallel Example: User Story 3

```bash
Task: "GET /projects/{id}/slot-queue em backend/app/api/v1/projects.py"
Task: "ACTIVE_CARD_STATUSES e active_work em backend/app/services/delivery_archive.py"
Task: "Instruções do MCP em mcp-server/agentic_mcp/server.py"
Task: "waiting_slot e SLOT_QUEUE em frontend/src/types/api.ts"
Task: "LogViewer sem waiting_slot em RETRYABLE"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1 + Phase 2 (protocolo v6, migração 0015, `SlotLimiter`, helpers de git)
2. Phase 3 (US1): jobs em worktrees, clone intocado, handoff e quadros iguais
3. **PARAR E VALIDAR**: quickstart cenários 2, 3, 4, 6 e 14, mais o gate de regressão T030

### Incremental Delivery

1. US1 → clone protegido e jobs isolados
2. US2 → vários jobs por runner, limite configurável
3. US3 → fila visível, drenagem automática e auto-avanço herdando a vaga
4. US4 → setup de dependências por worktree
5. US5 → disco limpo no fim do ciclo

---

## Notes

- [P] = arquivos diferentes, sem dependência pendente
- Commit por tarefa ou grupo lógico
- Ao abrir o PR, incluir os arquivos do graphify (CLAUDE.md do repositório) e mirar em `main`
