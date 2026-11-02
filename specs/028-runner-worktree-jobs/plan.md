# Implementation Plan: Execução de jobs do runner em worktrees isoladas

**Branch**: `028-runner-worktree-jobs` | **Date**: 2026-11-02 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/028-runner-worktree-jobs/spec.md`

## Summary

Cada job de card passa a rodar numa worktree própria e reaproveitada, com o branch do card em checkout, em qualquer quadro do projeto. Cada job de fase roda numa worktree por entrega, em detached HEAD de `origin/<base>`. O `_repo_lock` global sai e entram:

- um `origin_lock` curto para o git no clone `--repo`, que vira só origem;
- um lock por worktree;
- um `SlotLimiter` redimensionável, que protege o limite no runner.

O backend guarda `max_parallel` (1–8, padrão 2) e `worktree_setup_command` no projeto. `pick_runner` escolhe um runner com vaga, contando só jobs de card e de fase. Sem vaga, cards e fases entram em `waiting_slot`, numa fila FIFO única por projeto (todos os quadros), derivada de `queued_at` e drenada quando um job termina, um runner conecta ou o limite aumenta. O auto-avanço herda a vaga do card que acabou de terminar. As posições chegam à UI pelo evento `SLOT_QUEUE`.

O protocolo sobe de **v5 para v6** (a v5 é da 027) com `RUNNER_CONFIG`, `WORKTREE_SYNC` e `WORKTREE_RELEASE`. A migração é a **`0015`** (a 0013 e a 0014 são da 026 e da 027). O handoff (027) e os quadros (026) continuam passando pelo mesmo caminho de despacho. Veja [research.md](research.md) e [ADR-0018](adr-0018-runner-job-worktrees.md).

## Technical Context

**Language/Version**: Python 3.12+ (backend, runner, mcp-server) e TypeScript strict / React 19 (frontend).

**Primary Dependencies**:

- backend: FastAPI, SQLAlchemy 2.0 async, Alembic, Pydantic v2;
- runner: Typer, websockets, asyncio subprocess, git ≥ 2.17 (`worktree remove`);
- frontend: Styled Components;
- mcp-server: FastMCP.

**Storage**: PostgreSQL, migração `0015_runner_worktrees` (colunas em `projects`, `task_cards`, `delivery_stage_data`). No runner, diretórios e arquivos `*.state.json` em `<data_dir>/worktrees/<project_id>/`.

**Testing**: pytest (backend, runner, mcp-server) e Vitest + Testing Library (frontend). Os testes do runner usam repositórios git temporários reais, como `runner/tests/test_discover_worktree.py`. Protocolo em `backend/tests/test_ws_protocol_v6.py`, no modelo de `test_ws_protocol_v5.py`.

**Target Platform**: control plane na nuvem (Linux) e runner na máquina do desenvolvedor (macOS/Linux).

**Project Type**: aplicação web com daemon local (backend + frontend + runner CLI + servidor MCP).

**Performance Goals**: um item em espera começa em até 5 s depois que a vaga libera (SC-003; na prática, na mesma iteração do `JOB_FINISHED`). Reaproveitar uma worktree de card custa um `git rev-parse`, sem `fetch`.

**Constraints**:

- o clone `--repo` nunca muda, exceto pelo desanexo automático (FR-007);
- o Discover nunca espera vaga;
- o despacho tem um lock por projeto (backend num só processo);
- o comportamento de handoff e de quadros não muda (SC-010).

**Scale/Scope**: até 8 jobs por runner e alguns runners por projeto. A fila tem algumas dezenas de itens.

Nenhum NEEDS CLARIFICATION: as questões em aberto da 025 viraram requisitos na spec 028 (research R1–R8), e as incógnitas de integração estão em R20–R25.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Avaliação | Status |
|---|---|---|
| I. Cloud Control Plane & Local Runner Security | Git, setup e agentes rodam só no runner. As mensagens novas (`RUNNER_CONFIG`, `WORKTREE_*`) usam a WSS que o runner já abriu para fora. Nenhuma porta ou conexão de entrada. O `setup_command` é definido pelo dono do projeto e roda localmente, como já acontece com `step.command`. | ✅ |
| II. Event-Driven Reactive Kanban | A coluna do quadro continua disparando seus agentes; a espera por vaga só adia o dispatch. O `auto_advance` continua movendo para a próxima coluna do mesmo quadro (e herda a vaga, R22). Cards arquivados na coluna final liberam a worktree. Vários quadros por projeto seguem como na 026. | ✅ |
| III. Delivery Phasing | As fases continuam executadas e aprovadas em ordem; só ganham o status de espera. A configuração de fases não muda. | ✅ |
| IV. Stack | Python/FastAPI/SQLAlchemy/Alembic/Pydantic v2; runner em Typer + websockets + subprocess; UI em Styled Components, sem Tailwind. Nenhuma dependência nova. | ✅ |
| V. Test-First & Observability | pytest para as mensagens v6, `PATCH /projects`, `GET /slot-queue` e a fila. A saída do setup vai pelo `LOG_STREAM` em tempo real; a fila pelo `SLOT_QUEUE`. TypeScript strict e mypy/pyright nos arquivos alterados. | ✅ |
| Governance (ADR) | Mudança de protocolo (v6) e de esquema (`0015`) registradas no [ADR-0018](adr-0018-runner-job-worktrees.md). | ✅ |

**Re-check pós-design**: o design não muda nenhum item acima. Não há violações; *Complexity Tracking* fica vazio.

## Project Structure

### Documentation (this feature)

```text
specs/028-runner-worktree-jobs/
├── spec.md
├── plan.md                          # este arquivo
├── research.md                      # R1–R25
├── data-model.md
├── quickstart.md
├── adr-0018-runner-job-worktrees.md
├── checklists/requirements.md
├── contracts/
│   ├── runner-protocol.md           # v6
│   ├── api-and-events.md            # REST, MCP, SLOT_QUEUE
│   └── ui.md
└── tasks.md                         # /speckit-tasks
```

### Source Code (repository root)

```text
runner/agentic_runner/
├── job_worktrees.py        # NOVO: JobWorktrees (ensure_card/ensure_delivery, prepare, release, sync,
│                           #       prune, origin_lock, lock por worktree, marcador .state.json)
├── slots.py                # NOVO: SlotLimiter redimensionável
├── executor.py             # sem _repo_lock; run_card_job/run_stage_job em slots + worktree;
│                           # _run_step/WorkspaceGuard/format_denials com cwd da worktree; handoff_finisher intacto
├── client.py               # PROTOCOL_VERSION=6; max_parallel; RUNNER_CONFIG, WORKTREE_SYNC, WORKTREE_RELEASE
├── cli.py                  # prune ao subir; textos de --repo e --data-dir
└── tools/git.py            # worktree_add/remove/prune, branch_exists, checked_out_at, is_clean, detach, current_branch
runner/tests/
├── test_job_worktrees.py   # NOVO
├── test_slots.py           # NOVO
├── test_executor.py        # paralelismo, guard isolado, setup falho, commit_hash da worktree
├── test_executor_handoff.py # inalterado (regressão 027)
└── test_client.py          # mensagens v6

backend/
├── alembic/versions/0015_runner_worktrees.py        # NOVO (down_revision "0014")
├── app/models/enums.py              # WAITING_SLOT (card, stage), JobKind
├── app/models/project.py            # max_parallel, worktree_setup_command
├── app/models/task_card.py          # queued_at
├── app/models/delivery.py           # DeliveryStageData.queued_at
├── app/schemas/project.py           # ProjectRead/Update (1..8, setup ≤ 2000)
├── app/schemas/ws_messages.py       # v6: RunnerRegistered.max_parallel, RunnerConfig, WorktreeSync,
│                                    #     WorktreeRelease, SlotQueueEvent; setup_command/base_branch nos dispatches
├── app/schemas/slot_queue.py        # NOVO: SlotQueueItem/SlotQueueRead
├── app/services/connection_manager.py  # ActiveJob, slot_jobs, pick_runner(max_parallel), has_runner
├── app/services/orchestrator.py     # _slot_lock, waiting_slot, drain_queue, _dispatch_stage, inherit_slot
│                                    # no auto-avanço, release_worktree(s), broadcast_slot_queue, on_runner_lost por kind
├── app/services/projects.py         # update_project → RUNNER_CONFIG + drain_queue
├── app/services/cards.py            # delete_card → WORKTREE_RELEASE
├── app/services/delivery_archive.py # archive/delete → WORKTREE_RELEASE; waiting_slot em ACTIVE_CARD_STATUSES/active_work
├── app/api/websocket.py             # recusa < v6; RUNNER_REGISTERED.max_parallel; WORKTREE_SYNC; drain ao conectar
└── app/api/v1/projects.py           # GET /projects/{id}/slot-queue
backend/tests/                       # test_ws_protocol_v6.py, test_migration_0015.py, test_slot_queue.py,
                                     # test_worktree_release.py, test_projects.py; handoff/board inalterados

mcp-server/agentic_mcp/tools/config.py   # update_project: max_parallel, worktree_setup_command
mcp-server/agentic_mcp/tools/read.py     # PROJECT_FIELDS com os campos novos
mcp-server/agentic_mcp/server.py         # instruções: status waiting_slot

frontend/src/
├── types/api.ts                     # waiting_slot; Project.max_parallel / worktree_setup_command; SlotQueue*
├── hooks/useSlotQueue.ts            # NOVO
├── components/kanban/StatusBadge.tsx, Card.tsx, Board.tsx
├── components/terminal/LogViewer.tsx
├── components/delivery/StageEditor.tsx, PhaseStepper.tsx
└── components/projects/ProjectSettingsForm.tsx   # seção "Execução no runner"
```

**Structure Decision**: segue o monorepo atual (`backend/`, `frontend/`, `runner/`, `mcp-server/`). No runner, a lógica de worktrees fica num módulo próprio, irmão do `discover_worktree.py`, que não muda. No backend, a fila fica no `Orchestrator`, que já concentra o despacho e o ciclo de vida dos jobs, incluindo o handoff da 027.

## Design notes por área

### Runner

1. **`Executor`**: `self.slots = SlotLimiter()`; `self.worktrees` criado quando `project_id` é conhecido (`RUNNER_REGISTERED`), com `data_dir` e `repo_path`.
2. **`run_card_job`**: `async with self.slots` → `async with worktrees.lock(path)` → `ensure_card_worktree` → `prepare` (setup) → `JOB_STARTED` → `ensure_pull_request(path)` se em `actions` → `_run_steps(..., cwd=path, finish=handoff_finisher(job))` → `head_commit(path)`. O prompt e o finisher de handoff da 027 não mudam.
3. **`_run_agent` / `_run_step`**: recebem `cwd` explícito; `workspace_guard.snapshot/restore` e `format_denials` usam esse `cwd` (hoje usam `self.repo_path`).
4. **`run_stage_job`**: igual, com `ensure_delivery_worktree(job["base_branch"])` (R15).
5. **Ao subir** (`cli.py`): `git worktree prune` no clone (FR-040).
6. **`client._handle`**: `RUNNER_REGISTERED` → `slots.set_limit` e criação do `JobWorktrees`; `RUNNER_CONFIG` → `slots.set_limit`; `WORKTREE_RELEASE` / `WORKTREE_SYNC` → tarefas em segundo plano no executor.
7. **`shutdown`**: cancela também as tarefas de release e sync.

### Backend

1. **`_dispatch_card_job(…, inherit_slot=False)`**: a checagem de handoff da 027 continua primeiro (R23). Depois, sob `_slot_lock(project_id)`:
   - `not has_runner` → `queued` (`queued_at = now`);
   - sem vaga, ou fila não vazia e `not inherit_slot` → `waiting_slot` (`queued_at = now`) e `broadcast_slot_queue`;
   - senão → `RUNNING`, `queued_at = None`, `ActiveJob(kind=CARD)`; o `JobDispatch` ganha `setup_command`.
2. **`handle_job_finished`**: remove o job de `active_jobs`; grava o handoff produzido antes do auto-avanço (como hoje); `move_card(..., inherit_slot=True)` no auto-avanço; no fim, `drain_queue(project_id)`.
3. **`run_stage`**: `stage.status == WAITING_SLOT` → `ConflictError`; sob o lock: sem runner → `NoRunnerError`; sem vaga ou fila não vazia → `waiting_slot`; senão `_dispatch_stage` (recalcula `steps` e `context`, envia `base_branch` e `setup_command`, `ActiveJob(kind=STAGE)`).
4. **`drain_queue(project_id)`**: sob o lock, lê a fila (data-model), e enquanto houver vaga despacha cada item: card → `trigger_column` (respeita `resume_step_index` e o handoff do momento); fase → `_dispatch_stage`. Termina com `broadcast_slot_queue`. Chamado em `handle_job_finished`, `handle_stage_finished`, `on_runner_online` (substitui o loop por `updated_at`) e em `update_project` quando `max_parallel` muda.
5. **`move_card` / `archive_card`**: zeram `queued_at` e transmitem a fila se o card estava esperando. `archive_card` chama `release_worktree(kind="card")`.
6. **`on_runner_lost`**: usa `ActiveJob.kind` (card → `RUNNER_DISCONNECTED`; stage → fase `FAILED`; discover → `_fail_discover_job`).
7. **Websocket**: recusa `< 6`; `RUNNER_REGISTERED.max_parallel`; depois do `add_runner`, `WORKTREE_SYNC` e então `on_runner_online` (que drena).

### Frontend

Veja [contracts/ui.md](contracts/ui.md).

## Riscos

| Risco | Mitigação |
|---|---|
| Disco cheio (uma cópia por card, mais dependências) | Limpeza no fim do ciclo e `WORKTREE_SYNC`. Teto de disco adiado (R3). |
| `git fetch` concorrente com o Discover (que não usa o `origin_lock`) | O Discover já trata falha de fetch como aviso; a worktree de entrega faz o mesmo (R15). |
| Corrida no despacho da fila | `_slot_lock` por projeto (R10), dispatch interno sem readquirir o lock, e testes com dois `JOB_FINISHED` simultâneos. |
| Regressão de handoff (027) ou de quadros (026) ao reescrever o executor e o despacho | O despacho continua passando por `trigger_column` → `_dispatch_card_job`; o finisher e o prompt de handoff não mudam; os testes existentes de handoff e quadros entram como gate (SC-010). |
| Runners antigos | Protocolo v6 obrigatório (R8). README pede `uv sync`. |
| Auto-avanço furando a fila | É intencional e limitado ao card que liberou a vaga (R22); coberto em teste. |

## Complexity Tracking

Nenhuma violação da constituição.
