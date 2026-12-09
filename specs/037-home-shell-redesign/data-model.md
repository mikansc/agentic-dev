# Phase 1 Data Model: Home & App Shell Redesign

**Feature**: `037-home-shell-redesign` | **Date**: 2026-12-09

This feature introduces **no database schema changes**. The entities below are either read-only projections returned by the new endpoint, or client-side state. Field names are language-neutral; the concrete TypeScript/JSON shapes are in `contracts/`.

---

## Server-side read projections

### OperationsSummary

The instance's live operating picture for the signed-in user, scoped to the projects they may access.

| Field | Type | Rules | Source |
|-------|------|-------|--------|
| `counts.running` | integer ≥ 0 | count of agent runs currently executing | derived from card runs / epic `job_state` |
| `counts.queued` | integer ≥ 0 | count of runs waiting for a slot or clone | derived from `slot_queue` + epic `job_state=queued` |
| `counts.failed` | integer ≥ 0 | count of runs in a failed state not yet retried/cleared | derived from card status / run status |
| `tokens_today.total` | integer ≥ 0 | tokens consumed since local midnight in the caller's tz | existing usage aggregation |
| `tokens_today.cost_usd` | number ≥ 0 | estimated cost for the same window | existing usage aggregation |
| `recent[]` | list of ActivityItem | newest first, capped (e.g. 8) | derived from runs/board/epic updates |

Validation: all counts are non-negative integers; the response is permission-scoped — a user MUST NOT see counts or items for projects they cannot access. Empty instance yields all-zero counts and an empty `recent[]`.

State transitions: none — this is a read projection. Freshness is bounded by the client's poll/refetch cadence.

### ActivityItem

One recent change surfaced on the home and, optionally, in the strip.

| Field | Type | Rules |
|-------|------|-------|
| `id` | string | stable identifier of the underlying run/card/epic |
| `project_id` | string | project the item belongs to (used to build a link) |
| `project_name` | string | display name for context |
| `kind` | enum `card` \| `epic` | what kind of work item changed |
| `state` | enum `running` \| `queued` \| `failed` \| `ready_for_review` \| `success` \| `cancelled` | mirrors existing card/epic states |
| `title` | string | human label (card title / epic title) |
| `updated_at` | ISO-8601 timestamp | ordering key, newest first |

---

## Client-side entities

### HomeProject (portfolio tile)

Derived, not persisted.

| Field | Type | Rules |
|-------|------|-------|
| `project` | Project | existing `GET /projects` shape |
| `is_recent` | boolean | true when present in `useRecentProjects` |
| `is_last_used` | boolean | the target of the announced "continue" affordance |
| `repo_url` | string | from `Project` |

### CardSelection (board multi-select)

Ephemeral UI state owned by `useCardSelection`.

| Field | Type | Rules |
|-------|------|-------|
| `selectedIds` | Set<string> | card ids on the current board |
| `active` | boolean | selection mode on/off |
| `count` | integer | derived = `selectedIds.size` |
| `pivotId` | string \| null | anchor for shift-range selection |

Validation: selection resets when the board or project changes; ids not on the current board are dropped. Batch **move** requires confirmation (Constitution II); **run**/**cancel** do not.

### CommandPaletteItem (palette index)

Ephemeral, built from live query caches.

| Field | Type | Rules |
|-------|------|-------|
| `id` | string | unique per item |
| `kind` | enum `project` \| `card` \| `epic` \| `navigation` | grouping/filtering |
| `label` | string | primary text |
| `hint` | string \| null | secondary text (project name, epic, key) |
| `to` | string | route built from `routes/paths.ts` helpers |

### DraftRecord (form draft)

Persisted user-locally.

| Field | Type | Rules |
|-------|------|-------|
| `key` | string | namespaced, e.g. `draft:card:<projectId>` |
| `value` | object | serialized form fields |
| `saved_at` | ISO-8601 timestamp | for display/ordering |

Validation: cleared on successful submit or explicit discard; restored only into the matching form.

---

## Relationships

- `OperationsSummary.counts` aggregates many card runs / epics across `Project`s the user may access.
- `ActivityItem.project_id` → `Project.id`; the home links each item to `projectPath(project_id, section)`.
- `HomeProject.project.id` → `Project.id`; `is_recent` derived from `useRecentProjects`.
- `CardSelection` references `TaskCard.id`s within the active `Board`.
- `CommandPaletteItem.to` references routes produced by `routes/paths.ts`.
- `DraftRecord` is keyed by the form's owning scope (project or card).
