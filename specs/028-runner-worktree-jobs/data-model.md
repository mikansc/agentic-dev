# Data model — 028 Execução de jobs do runner em worktrees isoladas

Migração Alembic: `backend/alembic/versions/0015_runner_worktrees.py` (`revision = "0015"`, `down_revision = "0014"`, research R20).

## Backend (PostgreSQL)

### `projects` (alterada)

| Coluna | Tipo | Regra |
|---|---|---|
| `max_parallel` | `INTEGER NOT NULL DEFAULT 2` | `CHECK (max_parallel BETWEEN 1 AND 8)`; o Pydantic valida `Field(ge=1, le=8)` → 422 (FR-012, FR-013) |
| `worktree_setup_command` | `TEXT NULL` | até 2000 caracteres; em branco é gravado como `NULL` (sem setup, FR-030) |

- O `server_default` `2` preenche os projetos existentes.
- Exposto em `ProjectRead`, `ProjectUpdate` e no MCP (`get_project` / `update_project`).

### `task_cards` (alterada)

| Coluna | Tipo | Regra |
|---|---|---|
| `queued_at` | `TIMESTAMPTZ NULL`, índice `(project_id, queued_at)` | preenchida quando o card entra em `queued` ou `waiting_slot`; volta a `NULL` em qualquer outro status |

### `delivery_stage_data` (alterada)

| Coluna | Tipo | Regra |
|---|---|---|
| `queued_at` | `TIMESTAMPTZ NULL` | preenchida quando a fase entra em `waiting_slot`; volta a `NULL` ao despachar ou terminar |

### Enums (`app/models/enums.py`)

- `CardStatus.WAITING_SLOT = "waiting_slot"`: há runner online, mas nenhum com vaga (FR-018).
- `StageStatus.WAITING_SLOT = "waiting_slot"` (FR-019).
- Os dois são gravados como `VARCHAR(32)` (`str_enum`): não há DDL de enum.
- Novo `JobKind(StrEnum)`: `card | stage | discover`. Só em memória, para o `ActiveJob`.

### Transições de status

**Card** (qualquer quadro)

```
move / retry / restart / auto-avanço ──► _dispatch_card_job
   coluna consome handoff e não há handoff ──► FAILED (HANDOFF_UNAVAILABLE, 027; antes da vaga)
   sem runner online ───────────────────────► QUEUED        (queued_at = now)
   runner(s) sem vaga, ou fila não vazia* ──► WAITING_SLOT  (queued_at = now)
   runner com vaga ─────────────────────────► RUNNING       (queued_at = NULL)

QUEUED | WAITING_SLOT ──drain_queue──► RUNNING (ou FAILED pelo handoff, como acima)
WAITING_SLOT ──move_card / archive_card──► sai da fila (queued_at = NULL)
```

\* Exceto o auto-avanço, que herda a vaga liberada (research R22).

- `cancel_card` continua só para `RUNNING`; mover o card tira da fila (FR-025).
- `retry_card` não aceita `WAITING_SLOT` (não está em `RETRYABLE`, FR-026).
- `WAITING_SLOT` entra em `ACTIVE_CARD_STATUSES` (bloqueia edição, exclusão do card e arquivamento/exclusão da entrega, FR-027).

**Fase**

```
run_stage ──sem runner──► NoRunnerError (inalterado)
          ──sem vaga ou fila não vazia──► WAITING_SLOT (queued_at = now)
          ──com vaga──► RUNNING
WAITING_SLOT ──run_stage──► ConflictError("Phase is waiting for a free slot")
WAITING_SLOT ──drain_queue──► RUNNING ──STAGE_FINISHED──► DRAFT | FAILED
```

- `WAITING_SLOT` entra em `active_work` da entrega (FR-027).

### Fila (derivada, sem tabela)

A fila de um projeto é a união, ordenada por `queued_at` e depois `id`:

- `task_cards` com `status IN (queued, waiting_slot)`, não arquivados e de entrega ativa ou avulsos (`active_card_filter()`), de **todos os quadros**;
- `delivery_stage_data` com `status = waiting_slot` e entrega não arquivada.

A posição (FR-024) conta só os itens `waiting_slot`, começando em 1. Cards `queued` esperam runner, não vaga, e não recebem posição.

## Backend (memória)

### `ActiveJob` (`services/connection_manager.py`)

```python
@dataclass(frozen=True)
class ActiveJob:
    kind: JobKind
    task_id: uuid.UUID | None  # só para kind == card
```

- `RunnerConnection.active_jobs: dict[uuid.UUID, ActiveJob]`.
- `RunnerConnection.slot_jobs -> int`: jobs `card` + `stage`.
- `ConnectionManager.pick_runner(project_id, max_parallel: int | None = None)`:
  - `None` (Discover): runner com menos `active_jobs`, como hoje;
  - com valor: entre os runners com `slot_jobs < max_parallel`, o de menor `slot_jobs`; `None` se nenhum tem vaga.
- `ConnectionManager.has_runner(project_id) -> bool`.

### `Orchestrator`

- `_slot_locks: dict[uuid.UUID, asyncio.Lock]` e `_slot_lock(project_id)` (research R10).

## Runner (disco local)

```
<data_dir>/worktrees/<project_id>/
├── discover/                     # inalterado (feature 019)
├── cards/
│   ├── <card_id>/                # worktree no branch do card (FR-001)
│   └── <card_id>.state.json      # {"prepared": bool, "setup_hash": str|null}
└── deliveries/
    ├── <delivery_id>/            # worktree em detached HEAD de origin/<base> (FR-003)
    └── <delivery_id>.state.json
```

- `project_id` vem do `RUNNER_REGISTERED` (research R21).
- **Vida útil**: criada no primeiro job; removida por `WORKTREE_RELEASE`, por `WORKTREE_SYNC` (id fora das listas) ou à mão (é recriada, FR-006).

## Runner (memória)

- `JobWorktrees` (novo `runner/agentic_runner/job_worktrees.py`): `origin_lock`, `_locks: dict[Path, asyncio.Lock]`, `card_path`, `delivery_path`, `ensure_card_worktree`, `ensure_delivery_worktree`, `prepare`, `release`, `sync`, `prune`.
- `SlotLimiter` (novo `runner/agentic_runner/slots.py`): `limit` (inicial 1), `active`, `asyncio.Condition`.
- `Executor`: sai `_repo_lock`; entram `slots: SlotLimiter` e `worktrees: JobWorktrees` (criado quando o `project_id` é conhecido).
