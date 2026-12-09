# Implementation Plan: Home & App Shell Redesign

**Branch**: `037-home-shell-redesign` | **Date**: 2026-12-09 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/037-home-shell-redesign/spec.md`

**Note**: This template is filled in by the `/speckit-plan` command; its definition describes the execution workflow.

## Summary

Turn the app shell into the product's "mission control" and replace the silent `/` redirect with a real home. The shell gains an always-visible operational strip (jobs running / queued / failed + tokens today), one location indicator replacing three repeated project labels, grouped top-bar actions, denser board columns that disclose their agent chain, and a keyboard-driven command palette with batch card actions. The home becomes a project portfolio with recent activity and deliberate empty states. Approach: reuse the existing React Query cache and WebSocket normalization for live state, reuse the UI primitive library, and add exactly one read-only backend aggregate endpoint for cross-project job counts (instance-wide usage already exists). No schema changes; strict design-system conformance (FR-024).

## Technical Context

**Language/Version**: TypeScript 5.9 (React 19) on the frontend; Python 3.12+ (FastAPI) for one new read-only endpoint.

**Primary Dependencies**: React 19, styled-components 6, react-router 8, @tanstack/react-query 5, lucide-react, @dnd-kit; backend FastAPI, SQLAlchemy 2.0 (async), Pydantic v2.

**Storage**: PostgreSQL via existing async SQLAlchemy. No schema migration; the new endpoint is a read-only aggregate over existing tables.

**Testing**: Vitest + @testing-library/react (jsdom) for UI; pytest (async) for the new endpoint (Constitution V). Strict TypeScript; mypy/pyright on the backend.

**Target Platform**: Web browser, desktop-first with the shell's existing responsive breakpoints (navbar narrow/compact; sidebar collapse).

**Project Type**: Web application (frontend + backend).

**Performance Goals**: Operational strip refreshes on the existing live cadence (runners poll at 10s; board/queue state already pushed over WebSocket) — no new socket. Home renders in one paint from `GET /projects` + the operations summary; no waterfall that blocks the fold.

**Constraints**: Constitution IV — no Tailwind, styled-components only, `@dnd-kit` for DnD. Constitution V — the new REST endpoint needs pytest coverage and strict typing. Design system constraints from DESIGN.md (single primary accent per surface; semantic hues reserved for system state; 20px title ceiling; monospace for keys/refs/branches; no resting decoration) are hard limits (FR-024).

**Scale/Scope**: Touches the shell (`AppShell`, `Navbar`, `Sidebar`, `ProjectLayout`, `SettingsLayout`), the home route, the board header/columns, plus new components for the operational strip, location indicator, command palette, and card batch selection. One new backend router. Bounded to ~6 new frontend components and ~10 modified files.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

- **I. Cloud Control Plane & Local Runner Security (NON-NEGOTIABLE)** — PASS. The strip reads existing server-side state; it opens no inbound connection and does not touch the reverse-connection protocol. The new endpoint is a read-only, permission-scoped aggregate.
- **II. Event-Driven Reactive Kanban** — PASS with a named guardrail. Batch card actions that **move** cards across columns dispatch that column's agents, so batch move MUST carry an explicit confirmation that names the dispatch, and MUST preserve `auto_advance` semantics. Non-mutating batch actions (run/cancel selected) are exempt.
- **III. Epic Lifecycle & Spec-Driven Workflow** — PASS. The location indicator *expresses* the lifecycle (project → section → epic); it does not change any lifecycle rule. No PRD/decision/approval behavior is altered.
- **IV. Strict Technology Stack Constraints** — PASS. React 19 + TypeScript + styled-components; no Tailwind; `@dnd-kit` retained for board DnD.
- **V. Test-First & Real-Time Observability** — ACTION REQUIRED. The new REST endpoint MUST ship with pytest coverage; the UI changes MUST ship with Vitest coverage; the live strip MUST reflect the same server events already streamed (no divergent source of truth).

**Verdict**: PASS — no unjustified violations. Complexity Tracking left empty.

## Project Structure

### Documentation (this feature)

```text
specs/037-home-shell-redesign/
├── plan.md              # This file (/speckit-plan command output)
├── research.md          # Phase 0 output (/speckit-plan command)
├── data-model.md        # Phase 1 output (/speckit-plan command)
├── quickstart.md        # Phase 1 output (/speckit-plan command)
├── contracts/           # Phase 1 output (/speckit-plan command)
│   ├── operations-summary.md
│   └── ui-shell-contracts.md
├── checklists/
│   └── requirements.md
└── tasks.md             # Phase 2 output (/speckit-tasks command - NOT created by /speckit-plan)
```

### Source Code (repository root)

```text
backend/
├── app/
│   └── api/v1/
│       ├── operations.py            # NEW: GET /operations/summary (read-only aggregate)
│       └── __init__.py              # register the new router
└── tests/
    └── test_operations_summary.py   # NEW: pytest coverage (Constitution V)

frontend/
└── src/
    ├── components/
    │   ├── layout/
    │   │   ├── AppShell.tsx          # render the operational strip + command palette host
    │   │   ├── Navbar.tsx            # grouped actions, product wordmark, connection folded in
    │   │   ├── Sidebar.tsx           # Runner moves out of project sections
    │   │   ├── ProjectLayout.tsx     # replace h1 with the single location indicator
    │   │   ├── LocationBar.tsx       # NEW: breadcrumb-style location indicator
    │   │   └── CommandPalette.tsx    # NEW: Cmd/Ctrl-K entry
    │   ├── operations/
    │   │   ├── OperationsStrip.tsx   # NEW: running/queued/failed + tokens today
    │   │   └── OperationsStrip.test.tsx
    │   ├── projects/
    │   │   └── ProjectCard.tsx       # NEW: portfolio tile for the home
    │   ├── kanban/
    │   │   ├── Board.tsx             # batch selection state + batch action bar
    │   │   ├── Column.tsx            # header shows agent chain + auto-advance inline
    │   │   └── BatchActionBar.tsx    # NEW: confirm move (dispatch) / run / cancel
    │   └── home/
    │       └── RecentActivity.tsx    # NEW: recent runs list on the home
    ├── hooks/
    │   ├── useOperationsSummary.ts   # NEW: query the aggregate endpoint (jobs + tokens today)
    │   ├── useCommandPalette.ts      # NEW: global key handler
    │   └── useCardSelection.ts       # NEW: multi-select state for the board
    ├── pages/
    │   └── HomePage.tsx              # NEW: the real home (replaces HomeRedirect as the index element)
    ├── routes/
    │   └── AppRoutes.tsx             # index route → HomePage
    └── services/
        └── api.ts                    # add api.getOperationsSummary
```

**Structure Decision**: Web application (frontend + backend). Frontend work lives under `frontend/src` following the existing `components/<domain>`, `hooks/`, `pages/`, `routes/`, `services/` layout; the single backend addition is one router under `backend/app/api/v1/` with its test in `backend/tests/`. No new top-level modules.

## Complexity Tracking

> **Fill ONLY if Constitution Check has violations that must be justified**

None — Constitution Check passes with no unjustified violations.
