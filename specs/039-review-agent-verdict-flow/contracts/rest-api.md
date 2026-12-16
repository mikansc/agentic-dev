# Contract: REST API

Additive only; no new endpoint.

## `AgentRunRead` (response model)

| Field | Type | Notes |
|---|---|---|
| `outcome` | `"success"` \| `"error"` \| `null` | New |
| `outcome_reason` | `string` \| `null` | New |

Returned by:

- `GET /cards/{card_id}/runs` → `list[AgentRunRead]`
- `GET /cards/{card_id}/chain` → each step's `latest_run`
- WebSocket broadcast `AgentRunUpdated` (embeds `AgentRunRead`)

Example (stopped chain):

```json
[
  {"id": "…", "step_index": 0, "agent": "[downstream][OR] PR writer", "status": "success", "outcome": "success", "outcome_reason": null},
  {"id": "…", "step_index": 1, "agent": "[review] Mapper",            "status": "success", "outcome": "success", "outcome_reason": null},
  {"id": "…", "step_index": 2, "agent": "[review] Fixer",             "status": "success", "outcome": "success", "outcome_reason": null},
  {"id": "…", "step_index": 3, "agent": "[review] Judge",             "status": "failed",  "outcome": "error",   "outcome_reason": "2 high findings open (R3, R5)"}
]
```

Skipped steps: `status="skipped"`, `outcome=null`.

## Card

`card.status = "failed"` and `card.last_error = <reason>` (unchanged fields, new source). `retry_card` and `restart_card_agent` apply as for any failed card.

## Migration

`0039_agent_run_outcome` adds two nullable columns; downgrade drops them. Old rows stay `NULL`; the API returns `null` without error (FR-011).
