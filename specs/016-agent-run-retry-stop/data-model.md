# Data Model: Reiniciar e Parar a Execução de um Agente no Card

**Feature**: 016-agent-run-retry-stop | **Date**: 2026-10-27

## Alterações de esquema

### `task_cards` (modelo `TaskCard`)

| Campo | Tipo | Nulo | Novo? | Descrição |
|---|---|---|---|---|
| `resume_step_index` | `INTEGER` | sim | **novo** | Passo da cadeia a partir do qual o próximo despacho começa. Só é preenchido quando um reinício fica na fila (`status = queued`). `NULL` = cadeia inteira (comportamento atual). |

Migração `0009_card_resume_step` (Alembic, `batch_alter_table` para o SQLite dos testes): `add_column` nullable, sem default, sem backfill. `downgrade` remove a coluna. Cards existentes ficam com `NULL` e se comportam como hoje.

Regras do campo:

- Gravado em `restart` quando não há runner (`status → queued`).
- Zerado (`NULL`) ao despachar um job, em `move_card`, em `retry_card` (cadeia inteira) e em `cancel_card`.
- Lido por `trigger_column` (chamado por `on_runner_online`).

### `agent_runs` (modelo `AgentRun`) — sem mudança

Um reinício cria **novas** linhas (novo `job_id`) só para os passos `N..fim`, com o `step_index` original da cadeia. As linhas antigas não são alteradas (FR-010). `chained_input` do passo `N` registra o artefato recebido; `agent_snapshot.version` registra a versão usada (FR-009).

### `agent_run_logs` — sem mudança

Logs continuam por `job_id`; o job do reinício tem seus próprios logs.

## Entidades derivadas (sem tabela)

### Visão da cadeia do card (`CardChainRead`)

Calculada em `services/card_chain.py` a partir de `PipelineStep` (cadeia atual da coluna do card) + `AgentRun` mais recente de cada passo.

```text
CardChainRead
├── card_id: UUID
├── column: KanbanColumn
├── card_status: CardStatus
├── current_job_id: UUID | null
├── resume_step_index: int | null
└── steps: list[ChainStepRead]

ChainStepRead
├── step_index: int
├── agent_id: UUID
├── agent: AgentSummary            # name, model, skills, can_write (configuração atual)
├── agent_version: int             # versão atual do agente no catálogo
├── chain_previous: bool
├── latest_run: AgentRunRead | null   # run mais recente do passo para este agente, nesta coluna
├── status: AgentRunStatus | "not_run"   # latest_run.status ou "not_run" se não houver run válido
├── can_restart: bool
├── can_stop: bool
├── can_run: bool                          # elegibilidade do Play (executar só este passo)
├── restart_blocked_reason: str | null   # código de R10 quando can_restart = false (para tooltip/MCP)
└── run_blocked_reason: str | null       # código de erro quando can_run = false (para tooltip/MCP)
```

"Run mais recente do passo": `AgentRun` com `card_id = card.id`, `scope = column`, `target = card.column`, `step_index = i`, maior `created_at`. Se o `agent_id` desse run é diferente do agente atual do passo, `latest_run = null` e `status = "not_run"`.

### Regras (R5)

```text
card_restartable = card.type != epic
                   and not card.is_archived
                   and card.status in {failed, cancelled, runner_disconnected, queued, success, ready_for_review}

can_stop(i)    = card.status == running
                 and latest_run(i).job_id == card.current_job_id
                 and latest_run(i).status == running

can_restart(i) = card_restartable
                 and for all j < i: latest_run(j) is not null and latest_run(j).status == success

run_blocker(card) = epic_card_agent_forbidden   if card.type == epic
                  | card_not_restartable          if card.is_archived
                  | card_busy                     if card.status in {running, queued, waiting_slot, waiting_clone}
                  | None

can_run(i) = run_blocker(card) is None
             and (latest_run(i) is null or latest_run(i).status in {skipped, cancelled})
```

`restart_blocked_reason` (primeira regra que falha, na precedência Épico → arquivado → `running` → demais status): `epic_card_agent_forbidden` (Épico), `card_not_restartable` (arquivado/`idle`), `card_busy` (`running`), `previous_step_not_done`.

`run_blocked_reason` (primeira regra que falha, bloqueio do card antes do bloqueio do passo): `epic_card_agent_forbidden` (Épico) → `card_not_restartable` (arquivado) → `card_busy` (status ativo `running`, `queued`, `waiting_slot` ou `waiting_clone`); depois `step_not_runnable` quando o run mais recente válido do passo está em `success`, `failed`, `running` ou `pending`. Passos `not_run`, `skipped` ou `cancelled` podem rodar (`can_run = true`), independentemente dos passos anteriores. A mesma regra (`run_blocker`/`run_blocked_reason` em `services/card_chain.py`) é usada na validação do `POST .../run`, na ordem card → `chain_changed` → bloqueio do passo.

## Transições de estado

### Card

```text
                restart(N), runner online                   JOB_FINISHED success → (auto_advance? move : ready_for_review)
failed ┐        ──────────────────────────────▶ running ──▶ JOB_FINISHED failed  → failed
cancelled │                                       │         JOB_FINISHED cancelled → cancelled
runner_disconnected │  restart(N), sem runner     │  stop(i)
success   │ ─────────────────────▶ queued ────────┘ (runner conecta: despacha a partir de resume_step_index)
ready_for_review ┘                    │
queued ┘                              └─ revalidação falha no despacho → failed (last_error explica)

running ── stop(i) ──▶ cancelled
```

### AgentRun (job do reinício)

Igual ao fluxo automático: `pending → running → success | failed | cancelled`; `pending → skipped` quando o job é cancelado ou um passo anterior falha. Em `stop(i)`: run `i` `running → cancelled`, runs `> i` `pending → skipped`.

## Mensagens (protocolo runner v3)

### `JOB_DISPATCH` (Cloud → Runner)

| Campo | Mudança |
|---|---|
| `steps` | Pode começar em `step_index > 0` (passos `N..fim`). |
| `previous_output` | **novo**, `str \| null`, default `null`. Saída do último run com sucesso do passo `N-1`; `null` quando `N = 0` ou o passo `N` não encadeia. |

### `RUNNER_REGISTER`

`RUNNER_PROTOCOL_VERSION` sobe de 2 para 3; registro com `protocol_version < 3` é recusado (close 4426).

Nenhuma mensagem nova Runner → Cloud ou Cloud → Navegador.

## Tipos TypeScript (`frontend/src/types/api.ts`)

```ts
export type ChainStepStatus = AgentRunStatus | 'not_run';

export interface ChainStep {
  step_index: number;
  agent_id: string;
  agent: AgentSummary;
  agent_version: number;
  chain_previous: boolean;
  latest_run: AgentRun | null;
  status: ChainStepStatus;
  can_restart: boolean;
  can_stop: boolean;
  restart_blocked_reason: string | null;
}

export interface CardChain {
  card_id: string;
  column: KanbanColumn;
  card_status: CardStatus;
  current_job_id: string | null;
  resume_step_index: number | null;
  steps: ChainStep[];
}
```

`TaskCard` ganha `resume_step_index: number | null` (exposto em `TaskCardRead`).
