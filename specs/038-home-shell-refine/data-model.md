# Phase 1 Data Model: Home & Shell Refinement

**Feature**: `038-home-shell-refine` | **Date**: 2026-12-09

No database schema change. The only server-side change is one **added field** on an existing read projection; the rest are client-side state shapes. Field names are language-neutral; concrete TS/JSON shapes live in `contracts/`.

---

## Server-side read projections

### OperationsSummary (extended)

The instance's operating picture, plus a per-project breakdown for the home cards.

| Field | Type | Rules |
|-------|------|-------|
| `counts.running` / `queued` / `failed` | integer ≥ 0 | instance-wide, permission-scoped (unchanged) |
| `tokens_today.total` / `cost_usd` | integer ≥ 0 / number ≥ 0 | unchanged |
| `recent[]` | list of ActivityItem | unchanged |
| **`projects[]`** | list of **ProjectOperations** | **NEW** — one entry per project the caller can access, same rules as the instance counts |

### ProjectOperations (new)

| Field | Type | Rules |
|-------|------|-------|
| `project_id` | string (uuid) | the project |
| `running` | integer ≥ 0 | jobs executing in that project |
| `queued` | integer ≥ 0 | jobs waiting (slot/clone) in that project |
| `failed` | integer ≥ 0 | jobs in a failed state in that project |

Validation: permission-scoped (no entry for a project the caller cannot access); a project with no activity yields all zeros; the sum of `projects[].running` equals `counts.running` for accessible projects (consistency with the instance total).

State transitions: none — a read projection.

---

## Client-side entities

### ProjectStatusChip

Derived from `ProjectOperations`; rendered on a home project card.

| Field | Type | Rules |
|-------|------|-------|
| `running` / `queued` / `failed` | integer ≥ 0 | from the summary's `projects[]` for that project |
| `allZero` | boolean | derived — chip is hidden or muted when everything is zero and nothing is active |

### CommandAction

A palette entry that performs work (as opposed to navigation).

| Field | Type | Rules |
|-------|------|-------|
| `id` | string | stable per action |
| `kind` | enum `navigation` \| `action` | `action` entries are contributed by the shell/board |
| `label` | string | pt-BR, verb-first (e.g., "Novo projeto", "Executar seleção") |
| `hint` | string \| null | secondary text |
| `run` | function | invoked on choose; navigation actions instead carry a `to` |
| `enabled` | boolean | false when preconditions are unmet (e.g., move with no selection) |

Rules: board-contributed actions (mover/executar/cancelar) are present only while a selection exists; batch **move** still routes through the existing dispatch confirmation.

### SelectMenuOption

A single option for the shared "choose one" primitive.

| Field | Type | Rules |
|-------|------|-------|
| `value` | string | the option key |
| `label` | string | primary text (the board name, not `name (padrão)`) |
| `description` | string \| null | secondary text (e.g., "padrão") |
| `disabled` | boolean | optional |

### CardSelection (extended)

| Field | Type | Rules |
|-------|------|-------|
| `selectedIds` | set of string | unchanged |
| `selectAll(ids)` | function | **NEW** — selects every visible card |
| `selectRange(pivotId, id, ids)` | function | **NEW** (where feasible) — shift-range select |

---

## Relationships

- `ProjectOperations.project_id` → `Project.id`; joined onto the home's `ProjectCard` by id.
- `OperationsSummary.projects[]` is a breakdown of `counts`; `sum(projects.running) == counts.running` within the caller's scope.
- `CommandAction` from the board references the current `CardSelection`.
- `SelectMenuOption` is consumed by `BoardSelector`, `EpicFilterSelect`, and `ProjectSwitcher`.
