# Contract: Operations Summary endpoint

**Feature**: `037-home-shell-redesign` | Method: `GET` | Path: `/api/v1/operations/summary`

Read-only aggregate powering the shell operational strip and the home's recent-activity list.
Registered as a new router in `backend/app/api/v1/operations.py` and exported from `app/api/v1/__init__.py`, alongside the existing routers.

## Authentication & authorization

- Requires an authenticated session (same middleware as every `/api/v1` route).
- Response is **permission-scoped**: only projects the caller may access contribute to counts or items. A member sees the projects they can see; an administrator sees the instance.
- No request body.

## Query parameters

| Param | Type | Required | Notes |
|-------|------|----------|-------|
| `project_id` | uuid | no | When present, scope the summary to one project (used on project pages). Omitted = instance-wide for the caller's scope. |

## Response `200 application/json`

```json
{
  "counts": { "running": 3, "queued": 1, "failed": 0 },
  "tokens_today": { "total": 184320, "cost_usd": 1.42 },
  "recent": [
    {
      "id": "b0f1…",
      "project_id": "0c3c…",
      "project_name": "E2E",
      "kind": "card",
      "state": "running",
      "title": "Add login endpoint",
      "updated_at": "2026-12-09T14:18:02Z"
    }
  ]
}
```

## Field rules

- `counts.*` — non-negative integers. Empty instance ⇒ all zero.
- `tokens_today.total` — non-negative integer; window is local midnight→now in the caller's timezone (reuse the `usage/summary` `tz` handling).
- `tokens_today.cost_usd` — non-negative number; estimated, same semantics as existing usage.
- `recent[]` — newest first, capped (target 8). Each item's `state` is a **summary vocabulary** mapped from existing card/epic states, not the raw status: `running` ← card `running` / epic `job_state=running`; `queued` ← card `queued` \| `waiting_slot` \| `waiting_clone` / epic `job_state` `queued`\|`waiting_clone`; `failed` ← card `failed` \| `runner_disconnected`; `success` ← card `success`; `cancelled` ← card `cancelled`; `ready_for_review` ← card `ready_for_review`. Card `idle` items are excluded from `recent[]` (no recent change). The mapping MUST be applied server-side so every client sees the same vocabulary.
- Counts and items MUST remain internally consistent with what the linked project pages show for the same instant.

## Errors

| Status | When |
|--------|------|
| `401` | No valid session |
| `422` | `project_id` malformed |
| `404` | `project_id` given but not visible to the caller (do not leak existence) |

## Client usage

- `services/api.ts`: `getOperationsSummary(projectId?)`.
- `hooks/useOperationsSummary.ts`: React Query `queryKey: ['operations','summary', projectId ?? 'all']`, `refetchInterval` aligned with `useMyRunners` (10s).
- Tokens-today is owned by **this endpoint** so the strip cannot show a number that disagrees with itself; it is computed from the same usage data the Consumo page reads. `GET /api/v1/usage/summary` remains the source for the Consumo page only. No separate instance-usage client hook is introduced.

## Tests (Constitution V)

`backend/tests/test_operations_summary.py` MUST cover: empty instance ⇒ zeros; permission scoping (member cannot see other projects' counts); `project_id` scoping; the 404-on-invisible-project rule; and that a running/queued/failed card is reflected in the matching count.
