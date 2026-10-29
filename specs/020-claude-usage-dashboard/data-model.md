# Data Model: Dashboard de Consumo do Claude

**Feature**: 020-claude-usage-dashboard | **Date**: 2026-10-29

Migração `0011_usage_records` (Alembic). Duas tabelas novas, sem alteração em tabelas existentes e sem backfill (Q8). `downgrade` remove as duas.

## Enums novos (`app/models/enums.py`)

| Enum | Valores | Uso |
|---|---|---|
| `UsageState` | `complete`, `partial`, `none` | Estado do consumo da execução (FR-002) |
| `UsageSource` | `card`, `stage`, `discover` | Origem da execução (filtro "origem") |

## `usage_records` (modelo `UsageRecord`)

Uma linha por execução finalizada (run de agente de card ou fase, ou turno do Discover). Criada no tratamento de `AGENT_RUN_FINISHED` / `DISCOVER_FINISHED`, inclusive sem dados (`state = none`).

| Campo | Tipo | Nulo | Descrição |
|---|---|---|---|
| `id` | UUID PK | não | |
| `agent_run_id` | FK `agent_runs.id` `ON DELETE CASCADE`, **unique** | sim | Execução de card/fase |
| `discover_turn_id` | FK `discover_turns.id` `ON DELETE CASCADE`, **unique** | sim | Turno do Discover |
| `project_id` | FK `projects.id` `ON DELETE CASCADE`, index | não | Desnormalizado para filtro (Q12: some com o projeto) |
| `source` | `UsageSource` | não | `card` se a run tem `card_id`, `stage` se tem `delivery_id`, `discover` para turno |
| `agent_id` | FK `agents.id` `ON DELETE SET NULL` | sim | Nulo depois de excluir o agente (Q11) |
| `agent_name` | `String(200)` | não | Do `agent_snapshot.name` |
| `agent_version` | `Integer` | sim | Do `agent_snapshot.version` (custo por versão, Q14) |
| `run_status` | `String(20)` | não | `success`/`failed`/`cancelled` (filtro de status) |
| `occurred_at` | `DateTime(tz)`, index | não | Início da execução (`started_at` da run/turno; fallback `finished_at`) |
| `state` | `UsageState` | não | `complete`/`partial`/`none` |
| `input_tokens` | `BigInteger` | não, default 0 | |
| `output_tokens` | `BigInteger` | não, default 0 | |
| `cache_read_tokens` | `BigInteger` | não, default 0 | |
| `cache_write_tokens` | `BigInteger` | não, default 0 | |
| `cost_usd` | `Numeric(14, 6)` | sim | Só preenchido quando `state = complete` (FR-004) |
| `duration_ms` | `Integer` | sim | Do `result` |
| `num_turns` | `Integer` | sim | Do `result` |
| `created_at`, `updated_at` | mixin `Timestamps` | | |

Restrições e índices:

- `CHECK ((agent_run_id IS NULL) <> (discover_turn_id IS NULL))` (`run_xor_turn`).
- `CHECK (state = 'complete' OR cost_usd IS NULL)` (`cost_only_when_complete`).
- Índice composto `(occurred_at, project_id)` para a busca por período e projeto.

Validações (serviço `usage.record_usage`):

- Tokens negativos ou não inteiros são tratados como 0. Um custo negativo vira nulo e o estado é rebaixado para `partial` (dado inválido não pode quebrar a run, FR-005).
- Idempotência: um segundo `*_FINISHED` para a mesma execução não cria outro registro (unique em `agent_run_id`/`discover_turn_id`; o handler já ignora runs não `pending`/`running`).

## `usage_record_models` (modelo `UsageRecordModel`)

Consumo de uma execução atribuído a um modelo (FR-003, FR-013).

| Campo | Tipo | Nulo | Descrição |
|---|---|---|---|
| `id` | UUID PK | não | |
| `usage_record_id` | FK `usage_records.id` `ON DELETE CASCADE`, index | não | |
| `model` | `String(200)` | não | Identificador do modelo como o CLI informa (ex.: `claude-opus-5-5`) |
| `input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_write_tokens` | `BigInteger` | não, default 0 | |
| `cost_usd` | `Numeric(14, 6)` | sim | `costUSD` do `modelUsage`; nulo em `partial` |

`UNIQUE (usage_record_id, model)`.

## Relacionamentos

```text
projects 1 ──< usage_records >── 0..1 agent_runs     (CASCADE)
                    │       └── 0..1 discover_turns   (CASCADE)
                    │       └── 0..1 agents           (SET NULL)
                    └──< usage_record_models          (CASCADE)
```

- `AgentRun.usage` e `DiscoverTurn.usage`: `relationship(uselist=False)`, carregado com `selectinload` em `list_runs` e no broadcast.

## Ciclo de vida

```text
run pending/running ──AGENT_RUN_FINISHED──▶ run success|failed|cancelled
                                            └─▶ usage_records (state = complete | partial | none)
run skipped ─────────────────────────────▶ (sem registro)
```

Runs anteriores à migração não têm registro e ficam fora de todos os números (Q8). `data_since` é o menor `occurred_at` com `state ≠ none`.

## Payload do runner → `RunUsage`

Formato normalizado pelo runner (contrato em [contracts/runner-protocol.md](contracts/runner-protocol.md)) e aceito em `AgentRunFinished.usage` e `DiscoverFinished.usage`:

| Campo | Tipo |
|---|---|
| `state` | `"complete" \| "partial"` (ausência de `usage` = `none`) |
| `input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_write_tokens` | `int ≥ 0` |
| `cost_usd` | `float \| null` |
| `duration_ms`, `num_turns` | `int \| null` |
| `models` | `list[{model, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, cost_usd}]` |
