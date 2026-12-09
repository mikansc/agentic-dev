# Implementation Plan: Home & Shell Refinement

**Branch**: `038-home-shell-refine` | **Date**: 2026-12-09 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/038-home-shell-refine/spec.md`

**Note**: This template is filled in by the `/speckit-plan` command; its definition describes the execution workflow.

## Summary

Refine the redesigned home and shell without introducing a new visual world: make the home a **lean launcher** (single instance telemetry, one primary action, a compact per-project fleet signal), turn the command palette into a real **command surface** (curated actions + focus trap + active-option announcement), and remove the remaining identity/consistency/design-rule defects (board name shown once, one "choose one" pattern, distinguishable connection vs runner labels, neutral "Recente", pt-BR status labels, quieter live region, denser/disclosed chrome, correct touch targets, UI-library composition). One small **backend extension** — per-project job counts on the existing operations summary — feeds the home cards; everything else is frontend.

## Technical Context

**Language/Version**: TypeScript 5.9 (React 19) on the frontend; Python 3.12+ (FastAPI) for one read-only endpoint extension.

**Primary Dependencies**: React 19, styled-components 6, react-router 8, @tanstack/react-query 5, lucide-react; backend FastAPI + SQLAlchemy 2.0 (async) + Pydantic v2. No new dependencies.

**Storage**: PostgreSQL via existing async SQLAlchemy. No schema change; the endpoint extension is a read-only aggregate over existing tables.

**Testing**: Vitest + @testing-library/react (jsdom) for UI; pytest (async) for the endpoint extension (Constitution V). Strict TypeScript; mypy/pyright on the backend.

**Target Platform**: Web browser, desktop-first with the shell's existing responsive breakpoints.

**Project Type**: Web application (frontend + backend).

**Performance Goals**: Palette interaction stays instant (index built from existing query caches); the board keeps its current responsiveness; the home renders in one paint after `GET /projects` + the operations summary (no per-project request storm — the per-project counts come in the single summary response).

**Constraints**: Design system hard limits from DESIGN.md (single primary accent per surface; semantic hues reserved for state; 20px title ceiling; monospace for keys/refs/branches; no resting decoration; pt-BR copy). Constitution IV (no Tailwind; styled-components only). Constitution V (REST endpoint coverage + strict typing).

**Scale/Scope**: Touches the home (`HomePage`, `ProjectCard`), the shell (`AppShell`, `CommandPalette`, `useCommandPalette`, `ShellContext`), the board header (`BoardPage`, `BoardSelector`, `EpicFilterSelect`, `ProjectSwitcher`), the kanban (`Column`, `StatusBadge`, `Card`, `BatchActionBar`, `useCardSelection`), the operations summary (schema/service/endpoint + hook), plus one new shared `SelectMenu` UI primitive. Roughly 10 modified files and ~4 new.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

- **I. Cloud Control Plane & Local Runner Security (NON-NEGOTIABLE)** — PASS. No change to the runner protocol or security surface; the endpoint extension is a read-only aggregate.
- **II. Event-Driven Reactive Kanban** — PASS. Batch **move** keeps its confirmation naming the agent dispatch; the palette's move/run/cancel reuses the same selection and confirmation path.
- **III. Epic Lifecycle & Spec-Driven Workflow** — PASS. The location indicator is unchanged; no lifecycle behavior is altered.
- **IV. Strict Technology Stack Constraints** — PASS. React 19 + TypeScript + styled-components; no Tailwind; `@dnd-kit` untouched.
- **V. Test-First & Real-Time Observability** — ACTION REQUIRED. Extending `GET /api/v1/operations/summary` MUST ship with pytest coverage; UI changes ship with Vitest coverage; the quieter live region MUST reflect the same events, not diverge.

**Verdict**: PASS — no unjustified violations. Complexity Tracking left empty.

## Project Structure

### Documentation (this feature)

```text
specs/038-home-shell-refine/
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
│   ├── schemas/operations.py       # extend: per-project counts (ProjectOperations)
│   ├── services/operations.py      # extend: aggregate per project
│   └── api/v1/operations.py        # unchanged route; new response field
└── tests/
    └── test_operations_summary.py  # extend: per-project counts + scoping

frontend/
└── src/
    ├── components/
    │   ├── home/
    │   │   └── RecentActivity.tsx        # unchanged; backdrop for the home layout
    │   ├── operations/
    │   │   └── OperationsStrip.tsx       # announce-only-on-change; all-zero suppression
    │   ├── projects/
    │   │   ├── ProjectCard.tsx           # neutral recency marker + per-project status chip
    │   │   └── ProjectStatusChip.tsx     # NEW: compact running/queued/failed per project
    │   ├── layout/
    │   │   ├── CommandPalette.tsx        # NEW actions, focus trap, aria-activedescendant
    │   │   ├── AppShell.tsx              # wire palette actions/selection, consistent connection
    │   │   └── ShellContext.tsx          # expose command contributions (selection-aware actions)
    │   ├── kanban/
    │   │   ├── StatusBadge.tsx           # pt-BR status vocabulary ("Ocioso")
    │   │   ├── BoardSelector.tsx         # board name only + default chip (no repetition)
    │   │   ├── EpicFilterSelect.tsx      # adopt the shared select menu
    │   │   ├── BatchActionBar.tsx        # select-all affordance
    │   │   └── Board.tsx                 # select-all wiring; touch-target sizing
    │   └── ui/
    │       └── select-menu.tsx           # NEW: one "choose one" primitive (DropdownMenu-based)
    ├── hooks/
    │   ├── useOperationsSummary.ts       # typed per-project data
    │   └── useCardSelection.ts           # selectAll/range helpers
    ├── pages/
    │   └── HomePage.tsx                  # compose from the ui barrel (no redeclared primitives)
    └── types/
        └── api.ts                        # add ProjectOperations + `projects` to OperationsSummary (no new call)
```

**Structure Decision**: Web application (frontend + backend). Frontend work stays under `frontend/src` following the existing `components/<domain>`, `hooks/`, `pages/`, `types/` layout and gains one shared UI primitive (`components/ui/select-menu.tsx`). The single backend touch is the existing operations summary (schema + service + test).

## Complexity Tracking

> **Fill ONLY if Constitution Check has violations that must be justified**

None — Constitution Check passes with no unjustified violations.
