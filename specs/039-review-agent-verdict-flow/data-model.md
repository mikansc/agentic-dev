# Data Model: Agent Verdict Signal

## AgentRun (existing table `agent_runs`) - changes

| Field | Type | Null | Default | Description |
|---|---|---|---|---|
| `outcome` | enum `AgentRunOutcome` (`success`, `error`), stored as a short string | yes | `NULL` | Result of the run as seen by the platform. Set when the run finishes with `success` or `failed`. |
| `outcome_reason` | text | yes | `NULL` | Reason for `error`: the declared verdict reason, or the run's error text for a technical failure. Absent for `success` without a declared reason. |

Existing fields untouched: `status` (`pending|running|success|failed|cancelled|skipped`), `error`, `warnings`, `output`, `produced_handoff`.

### Derivation rules (applied in `handle_agent_run_finished`)

| Reported by runner | Run `status` | Stored `outcome` | Stored `outcome_reason` |
|---|---|---|---|
| verdict `error` + reason | `failed` | `error` | the declared reason |
| verdict `error`, no reason | `failed` | `error` | "Agent declared error without a reason" |
| verdict `success` (+ optional reason) | `success` | `success` | declared reason or `NULL` |
| no verdict, finished ok | `success` | `success` | `NULL` |
| no verdict, technical failure | `failed` | `error` | the run's `error` text |
| cancelled / never ran | `cancelled` / `skipped` | `NULL` | `NULL` |
| pre-`0039` rows, runs closed by runner loss or restart recovery | any | `NULL` | `NULL` |

A declared `success` verdict on a run that the runner reports as `failed` (technical failure after the verdict) is stored as `error`; status wins over the declaration.

### Validation

- `outcome` is one of `success`, `error`, or `NULL`.
- `outcome_reason` is at most 500 characters and has secrets redacted (runner truncates and redacts; the backend truncates again as a guard).

### State transitions

```
pending ──► running ──► success   (outcome=success)
                    └─► failed    (outcome=error; declared or technical)
pending ──► skipped              (outcome NULL)   // chain stopped before it ran
running ──► cancelled            (outcome NULL)
```

## Agent verdict (wire-only, not persisted as an entity)

| Field | Type | Required | Notes |
|---|---|---|---|
| `status` | `"success"` \| `"error"` | yes | Anything else makes the block invalid (warning `agent_status_invalid`). |
| `reason` | string | no | Trimmed, max 500 chars, redacted of secrets. |

## Review finding (lives on the PR, not in the database)

| Field | Values |
|---|---|
| severity | `crítica`, `alta`, `média`, `baixa` |
| location | `path:line` or snippet |
| category | Inconsistência, Má prática, Code smell, Segurança, Testes |
| state | open, resolved (reply "resolved in <sha>" or marker on the thread) |

## Review pass

A pass is the single run of Mapper → Fixer → Judge in one execution of the Review column. It has no table; its trace is the card's runs (`job_id`) plus the Judge's marked summary comment on the PR.
