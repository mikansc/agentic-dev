# Contract: Operations Summary endpoint (refinement)

**Feature**: `038-home-shell-refine` | Method: `GET` | Path: `/api/v1/operations/summary`

This feature **extends** the endpoint introduced in feature 037. Auth, query params (`project_id`, `tz`), status codes, and the existing fields (`counts`, `tokens_today`, `recent[]`) are unchanged. One field is added.

## Added response field

```json
{
  "counts": { "running": 3, "queued": 1, "failed": 0 },
  "tokens_today": { "total": 184320, "cost_usd": 1.42 },
  "recent": [ /* unchanged */ ],
  "projects": [
    { "project_id": "0c3c…", "running": 2, "queued": 1, "failed": 0 },
    { "project_id": "a1b2…", "running": 1, "queued": 0, "failed": 0 }
  ]
}
```

## Field rules

- `projects[]` contains one entry per project the caller may access, **including projects with no activity (reported as all zeros)** so the home can render every card without merge logic.
- Permission-scoped exactly like `counts`: a member never sees another project they cannot access.
- Consistency invariant: `sum(projects[].running) == counts.running` (and likewise for `queued`/`failed`) within the caller's scope, at the same instant.
- When `project_id` narrows the request, `projects[]` contains that single project.

## Client usage

- The `OperationsSummary` type gains `projects: ProjectOperations[]`.
- `useOperationsSummary` returns it unchanged; the home joins `projects[]` onto the project list by `project_id`.

## Tests (Constitution V)

Extend `backend/tests/test_operations_summary.py` to cover:
- `projects[]` includes one entry per accessible project with correct per-project counts.
- The sum invariant holds (`sum(projects.running) == counts.running`).
- Permission scoping: a member does not see a project they cannot access in `projects[]`.
- `project_id` narrowing returns a single-element `projects[]`.
- A project with no activity reports an all-zero entry (included, per the rule above).
