---

description: "Task list for Home & App Shell Redesign"
---

# Tasks: Home & App Shell Redesign

**Input**: Design documents from `/specs/037-home-shell-redesign/`

**Prerequisites**: plan.md (required), spec.md (required for user stories), research.md, data-model.md, contracts/

**Tests**: Included. This repository's constitution (Principle V) requires automated coverage for every REST endpoint and strict typing, and every UI component in the codebase ships with a `*.test.tsx`. Test tasks are marked and should be written to fail before their implementation task.

**Organization**: Tasks are grouped by user story to enable independent implementation and testing of each story.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (e.g., US1, US2, US3)
- Include exact file paths in descriptions

## Path Conventions

- **Web app**: `backend/app/`, `backend/tests/`, `frontend/src/`

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Scaffolding shared by the operational summary feature.

- [X] T001 Create the backend operations router module scaffold and placeholder registration in `backend/app/api/v1/operations.py` and `backend/app/api/v1/__init__.py`
- [X] T002 [P] Add `OperationsSummary`, `OperationsCounts`, `TokensToday`, and `ActivityItem` types to `frontend/src/types/api.ts`
- [X] T003 [P] Add the `operationsSummary(projectId?)` query-key builder to `frontend/src/hooks/useWebSocket.ts`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: The read-only aggregate endpoint and its client, required by both US1 (strip) and US2 (recent activity).

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

- [X] T004 [P] Implement the permission-scoped aggregate service in `backend/app/services/operations.py` (counts running/queued/failed from card runs + `slot_queue` + epic `job_state`; tokens today from the existing usage aggregation; `recent[]` state mapping per `contracts/operations-summary.md`)
- [X] T005 [P] Write pytest coverage in `backend/tests/test_operations_summary.py` covering empty instance, permission scoping, `project_id` scoping, 404-on-invisible-project, the state mapping, and a running/queued/failed card reflected in the matching count (must fail before T006)
- [X] T006 Implement `GET /api/v1/operations/summary` in `backend/app/api/v1/operations.py` and register the router in `backend/app/api/v1/__init__.py` (depends on T004, T005)
- [X] T007 [P] Add `api.getOperationsSummary(projectId?)` in `frontend/src/services/api.ts` (depends on T002)
- [X] T008 [P] Create `frontend/src/hooks/useOperationsSummary.ts` (React Query, 10s `refetchInterval`) (depends on T003, T007)

**Checkpoint**: Foundation ready - user story implementation can now begin

---

## Phase 3: User Story 1 - Operational status at a glance (Priority: P1) 🎯 MVP

**Goal**: An always-visible shell strip showing jobs running / queued / failed and tokens today, with a labeled connection state.

**Independent Test**: Load any authenticated page and confirm the strip shows real counts that update as jobs change, and that the connection state is readable without relying on color.

### Tests for User Story 1

- [X] T009 [P] [US1] Write `frontend/src/components/operations/OperationsStrip.test.tsx` (renders the four figures with labels; exposes a single consolidated `role="status"` region; handles zero state) — must fail before T010

### Implementation for User Story 1

- [X] T010 [US1] Implement `frontend/src/components/operations/OperationsStrip.tsx` using `theme` tokens and semantic `StatusDotBadge`/`Badge` tones; one coalesced polite live region; honor the design rules (no resting shadow/gradient, no filled cobalt) (depends on T008)
- [X] T011 [US1] Mount the strip in `frontend/src/components/layout/AppShell.tsx` and pass `status`/summary through to the shell chrome
- [X] T012 [US1] Integrate the strip and fold the connection indicator into it in `frontend/src/components/layout/Navbar.tsx` (resolves F14; keep a text label at all breakpoints)

**Checkpoint**: User Story 1 is fully functional and testable on its own

---

## Phase 4: User Story 2 - A real home for returning users (Priority: P1)

**Goal**: Replace the silent `/` redirect with a real surface: project portfolio, recent activity, an announced "continue" affordance, and a purposeful empty state.

**Independent Test**: Visit `/` with zero, one, and many projects; confirm a clear surface, a primary action, recent activity, and that no redirect happens silently.

### Tests for User Story 2

- [X] T013 [P] [US2] Write `frontend/src/pages/HomePage.test.tsx` (portfolio, empty activation state, error + retry, announced continue action; no silent redirect) — must fail before T018
- [X] T014 [P] [US2] Write `frontend/src/components/projects/ProjectCard.test.tsx` (renders name/repo, marks recents, exposes the open action) — must fail before T016
- [X] T015 [P] [US2] Write `frontend/src/components/home/RecentActivity.test.tsx` (lists items newest-first, links each via `projectPath`, empty state) — must fail before T017

### Implementation for User Story 2

- [X] T016 [P] [US2] Create `frontend/src/components/projects/ProjectCard.tsx` (portfolio tile; recents-first affinities)
- [X] T017 [P] [US2] Create `frontend/src/components/home/RecentActivity.tsx` linking each `ActivityItem` via `projectPath` (depends on T008)
- [X] T018 [US2] Implement `frontend/src/pages/HomePage.tsx` (portfolio + recent activity + primary `Novo projeto` + announced `Continuar em …`) (depends on T016, T017, T008)
- [X] T019 [US2] Point the index route to `HomePage` and remove the silent redirect from `frontend/src/routes/AppRoutes.tsx`; delete `frontend/src/pages/HomeRedirect.tsx`

**Checkpoint**: US1 and US2 both work independently

---

## Phase 5: User Story 3 - Coherent navigation and project identity (Priority: P2)

**Goal**: One location indicator replacing three repeated project labels; app-level Runner; grouped top-bar actions.

**Independent Test**: Move between a project's sections, settings, and app-level pages; confirm a single location indicator and a grouped top bar.

### Tests for User Story 3

- [X] T020 [P] [US3] Write `frontend/src/components/layout/LocationBar.test.tsx` (project › section [› epic]; `aria-current` on the current node) — must fail before T021

### Implementation for User Story 3

- [X] T021 [US3] Implement `frontend/src/components/layout/LocationBar.tsx` from `parseProjectPath` + `SECTION_LABELS` + epic context
- [X] T022 [US3] Replace the raw project `<h1>` with `LocationBar` in `frontend/src/components/layout/ProjectLayout.tsx`
- [X] T023 [P] [US3] Remove the injected `Runner` item from the project section list in `frontend/src/components/layout/Sidebar.tsx`
- [X] T024 [US3] Group top-bar actions (≤4 per decision point) and host the app-level Runner entry in `frontend/src/components/layout/Navbar.tsx`
- [X] T025 [US3] Verify and adjust app-level navigation presentation in `frontend/src/components/layout/SettingsLayout.tsx`

**Checkpoint**: US1–US3 all work independently

---

## Phase 6: User Story 4 - Dense, purposeful board and header (Priority: P2)

**Goal**: Columns disclose their agent chain and auto-advance without hover; the header has one focal action.

**Independent Test**: Open a board with zero and with several cards; confirm columns communicate their behavior and the header has one clear primary action.

### Tests for User Story 4

- [X] T026 [P] [US4] Extend `frontend/src/components/kanban/Column.test.tsx` for the inline agent-chain/auto-advance header and the intentional empty state — must fail before T027

### Implementation for User Story 4

- [X] T027 [US4] Render the agent chain + auto-advance inline and add the empty state in `frontend/src/components/kanban/Column.tsx`
- [X] T028 [US4] Reduce the board `min-height` and its empty-space handling in `frontend/src/components/kanban/Board.tsx`
- [X] T029 [US4] Establish one focal action and give the epic filter its own row in `frontend/src/pages/BoardPage.tsx`

**Checkpoint**: US1–US4 all work independently

---

## Phase 7: User Story 5 - Expert acceleration (Priority: P3)

**Goal**: A keyboard command palette and batch card actions.

**Independent Test**: Using only the keyboard, jump to a project/card/epic and perform a batch action on several cards.

### Implementation for User Story 5

- [X] T030 [P] [US5] Write `frontend/src/components/layout/CommandPalette.test.tsx` (Cmd/Ctrl-K opens; arrow/Enter navigates; Escape restores focus; inert while typing in a field) — must fail before T032
- [X] T031 [P] [US5] Create `frontend/src/hooks/useCommandPalette.ts` (global key layer: Cmd/Ctrl-K, `/`, `n`, `g`+section; inert in text fields)
- [X] T032 [US5] Implement `frontend/src/components/layout/CommandPalette.tsx` on the existing `Popover`/`DropdownMenu` primitives, indexing projects/cards/epics/navigation (depends on T031)
- [X] T033 [US5] Mount `CommandPalette` in `frontend/src/components/layout/AppShell.tsx`
- [X] T034 [P] [US5] Create `frontend/src/hooks/useCardSelection.ts` (selection mode, `selectedIds`, reset on board/project change)
- [X] T035 [P] [US5] Write `frontend/src/components/kanban/BatchActionBar.test.tsx` (run/cancel without confirm; move requires the dispatch confirmation) — must fail before T036
- [X] T036 [US5] Implement `frontend/src/components/kanban/BatchActionBar.tsx` reusing `api.runCard`/`api.cancelCard`/board move, with the Constitution II dispatch confirmation preserving `auto_advance` (depends on T034)
- [X] T037 [US5] Wire selection entry and batch actions into `frontend/src/components/kanban/Board.tsx`

**Checkpoint**: US1–US5 all work independently

---

## Phase 8: User Story 6 - Accessible, resilient, and characterful shell (Priority: P3)

**Goal**: Close the remaining accessibility, recovery, mobile, help, and identity gaps.

**Independent Test**: Complete the primary flows keyboard-only and on a phone; trigger a load error; start a destructive action; confirm recovery, guidance, and a recognizable product identity.

### Implementation for User Story 6

- [X] T038 [P] [US6] Add visible-on-focus labels and `aria-label`s for collapsed/mobile items in `frontend/src/components/layout/Sidebar.tsx` (resolves F9/F17)
- [X] T039 [US6] Announce connection/runner live state with text alternatives (no color-only state) in `frontend/src/components/layout/Navbar.tsx` and `frontend/src/components/operations/OperationsStrip.tsx`
- [X] T040 [US6] Position the primary action within the thumb zone on small screens in `frontend/src/pages/BoardPage.tsx` and `frontend/src/components/kanban/Board.tsx`
- [X] T041 [P] [US6] Persist and restore in-progress drafts for `CardFormDialog` and `ProjectForm` via `frontend/src/services/preferences.ts`
- [X] T042 [US6] Strengthen the irreversible archive confirmation in `frontend/src/components/epic/ArchiveDialog.tsx`
- [X] T043 [US6] Add a contextual help entry in `frontend/src/components/auth/UserMenu.tsx`
- [X] T044 [US6] Add the product wordmark/motif (per FR-023) in `frontend/src/components/layout/Navbar.tsx`

**Checkpoint**: All user stories are independently functional

---

## Phase 9: Polish & Cross-Cutting Concerns

**Purpose**: Verification and conformance across user stories.

- [X] T045 [P] Run frontend typecheck and tests (`cd frontend && npm run typecheck && npm test`)
- [X] T046 [P] Run backend tests for the new endpoint (`cd backend && pytest tests/test_operations_summary.py -q`)
- [X] T047 [P] Run the backend type check (mypy / pyright) on `backend/app` including the new `operations.py` service/router (Constitution V: strict typing on the backend)
- [X] T048 Design-rule conformance sweep: no Tailwind, no resting shadows/gradients, type ≤ 20px, monospace for keys/refs/branches, no filled cobalt at rest (FR-024 / SC-010)
- [X] T049 Run the `quickstart.md` validation scenarios S1–S6 and confirm every failure signal is absent
- [X] T050 [P] Update `README.md`/`docs/` for the new home and shell behavior, including the `/api/v1/operations/summary` endpoint

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies - can start immediately
- **Foundational (Phase 2)**: Depends on Setup - BLOCKS all user stories (the endpoint is shared by US1 and US2)
- **User Stories (Phase 3+)**: All depend on Foundational completion
  - US1 and US2 can proceed in parallel after Phase 2 (the MVP pair)
  - US3 and US4 can proceed once Phase 2 is done
  - US5 depends on US4's board work (shared `Board.tsx`)
  - US6 touches files from US1/US3 and is best sequenced last
- **Polish (Phase 9)**: Depends on all desired user stories

### User Story Dependencies

- **US1 (P1)**: After Foundational - no dependency on other stories
- **US2 (P1)**: After Foundational - shares only the endpoint with US1; independently testable
- **US3 (P2)**: After Foundational - independent (navigation chrome)
- **US4 (P2)**: After Foundational - independent (board internals)
- **US5 (P3)**: After US4 (tested board wiring), otherwise independent
- **US6 (P3)**: After US1/US3 (shares Navbar/Sidebar); otherwise independent

### Shared-file serialization (avoid cross-story conflicts)

- `frontend/src/components/layout/Navbar.tsx` is edited by **T012 (US1), T024 (US3), T039 (US6), T044 (US6)** — apply in phase order, never in parallel.
- `frontend/src/components/kanban/Board.tsx` is edited by **T028 (US4), T037 (US5), T040 (US6)** — apply in phase order; US5 starts only after US4's Board change lands.
- `frontend/src/pages/BoardPage.tsx` is edited by **T029 (US4) and T040 (US6)** — sequence US4 → US6.

### Within Each User Story

- Tests MUST be written and FAIL before implementation
- Backend service → endpoint → client type → client method → hook
- Core component → integration into the shell
- Story complete before moving to the next priority

### Parallel Opportunities

- T002 and T003 (different files) run in parallel
- T004, T005, T007, T008 run in parallel where dependencies allow
- After Foundational: US1 (T009–T012), US2 (T013–T019), US3 (T020–T025), US4 (T026–T029) can be staffed in parallel
- Within US2: all three tests (T013–T015) run in parallel; the two leaf components (T016, T017) run in parallel
- Within US5: T030/T031 and T034/T035 are parallel-safe pairs
- Polish: T045, T046, T047, T050 run in parallel

---

## Parallel Example: User Story 2

```bash
# All US2 tests first, in parallel
Task: "Write frontend/src/pages/HomePage.test.tsx"
Task: "Write frontend/src/components/projects/ProjectCard.test.tsx"
Task: "Write frontend/src/components/home/RecentActivity.test.tsx"

# Then the two leaf components in parallel
Task: "Create frontend/src/components/projects/ProjectCard.tsx"
Task: "Create frontend/src/components/home/RecentActivity.tsx"
```

## Parallel Example: Foundational

```bash
Task: "Implement backend/app/services/operations.py"
Task: "Write backend/tests/test_operations_summary.py"
Task: "Add api.getOperationsSummary in frontend/src/services/api.ts"
Task: "Create frontend/src/hooks/useOperationsSummary.ts"
```

---

## Implementation Strategy

### MVP First (User Stories 1 + 2)

1. Complete Phase 1: Setup
2. Complete Phase 2: Foundational (CRITICAL - blocks all stories)
3. Complete Phase 3 (US1) and Phase 4 (US2)
4. **STOP and VALIDATE**: Confirm S1 and S2 in `quickstart.md`
5. Deploy/demo - this delivers the critique's two P0 findings

### Incremental Delivery

1. Setup + Foundational → Foundation ready
2. US1 → the operational strip → demo
3. US2 → the real home → demo
4. US3 → navigation & identity → demo
5. US4 → board density → demo
6. US5 → palette + batch actions → demo
7. US6 → accessibility/resilience/identity → demo

### Parallel Team Strategy

1. Team completes Setup + Foundational together
2. Then: Developer A = US1+US2 (MVP), Developer B = US3, Developer C = US4
3. US5 follows US4; US6 follows US1/US3

---

## Notes

- [P] tasks = different files, no dependencies
- [Story] label maps task to a specific user story for traceability
- Batch card **move** MUST name the agent dispatch before applying (Constitution II)
- Design rules are hard limits, not preferences (FR-024 / SC-010)
- Commit after each task or logical group
- Stop at any checkpoint to validate a story independently
