---

description: "Task list for Home & Shell Refinement"
---

# Tasks: Home & Shell Refinement

**Input**: Design documents from `/specs/038-home-shell-refine/`

**Prerequisites**: plan.md (required), spec.md (required for user stories), research.md, data-model.md, contracts/

**Tests**: Included. The constitution (Principle V) requires coverage for the extended endpoint and strict typing, and the repository ships a `*.test.tsx` for every component. Test tasks are marked and should be written to fail before their implementation task.

**Organization**: Tasks are grouped by user story to enable independent implementation and testing of each story.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (e.g., US1, US2, US3)
- Include exact file paths in descriptions

## Path Conventions

- **Web app**: `backend/app/`, `backend/tests/`, `frontend/src/`

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Type/schema shapes for the extended operations summary.

- [X] T001 [P] Add the `ProjectOperations` type and the `projects` field to `frontend/src/types/api.ts`
- [X] T002 [P] Add the `ProjectOperations` schema and the `projects` field to `backend/app/schemas/operations.py`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Per-project job counts in the summary — required by US1 (home chips).

**⚠️ CRITICAL**: US1 cannot show per-project status until this is complete

- [X] T003 Write the pytest additions in `backend/tests/test_operations_summary.py`: `projects[]` per project, the sum invariant (`sum(projects.running) == counts.running`), permission scoping, `project_id` narrowing, and an all-zero entry for a project with no activity (must fail before T004)
- [X] T004 Implement per-project aggregation in `backend/app/services/operations.py` (group the existing counts by `project_id`, permission-scoped) to satisfy T003

**Checkpoint**: Foundation ready - US1 can render per-project status

---

## Phase 3: User Story 1 - A lean, fleet-aware home (Priority: P1) 🎯 MVP

**Goal**: Home is a clean launcher: instance telemetry once, one primary action, each project card showing its live status, and a consistent connection indicator.

**Independent Test**: Open `/`; confirm the ops telemetry renders once, there is a single primary action, and each project card shows running/queued/failed.

### Tests for User Story 1

- [X] T005 [P] [US1] Write `frontend/src/components/projects/ProjectStatusChip.test.tsx` (counts with labels; zero state muted; never color-only) — must fail before T006
- [X] T006 [US1] Create `frontend/src/components/projects/ProjectStatusChip.tsx` using semantic `StatusDotBadge`/`Badge` tones (depends on T001, T004)
- [X] T007 [P] [US1] Extend `frontend/src/components/projects/ProjectCard.test.tsx`: neutral "Recente" marker + the status chip — must fail before T008
- [X] T008 [US1] Update `frontend/src/components/projects/ProjectCard.tsx`: neutral `Badge` "Recente" and the `ProjectStatusChip`
- [X] T009 [P] [US1] Extend `frontend/src/pages/HomePage.test.tsx`: ops telemetry appears once, exactly one primary action, a chip per project — must fail before T010
- [X] T010 [US1] Rewrite `frontend/src/pages/HomePage.tsx` as a lean launcher: remove the duplicate `<OperationsStrip panel />`, keep one primary action, compose header/sections from the `ui/` barrel, render per-project chips (depends on T006, T008)
- [X] T011 [P] [US1] Extend `frontend/src/components/layout/Navbar.test.tsx`: the "Novo projeto" control is absent on the home route — must fail before T012
- [X] T012 [US1] Suppress the navbar "Novo projeto" on the home route in `frontend/src/components/layout/Navbar.tsx`
- [X] T013 [P] [US1] Write the home connection-state test (in `frontend/src/pages/HomePage.test.tsx`): the home shows a connection indicator sourced from the summary poll (research R15), consistent with the board — must fail before T014

### Implementation for User Story 1

- [X] T014 [US1] Provide the home connection indicator from the summary poll (R15) in `frontend/src/components/layout/AppShell.tsx` and `frontend/src/pages/HomePage.tsx`

**Checkpoint**: User Story 1 is functional and testable on its own

---

## Phase 4: User Story 2 - A command palette that commands (Priority: P2)

**Goal**: The palette keeps navigation and adds actions, traps focus, and announces the active option.

**Independent Test**: Keyboard-only, run a creation action and a batch action; focus never leaves the palette; the active option is announced.

### Implementation for User Story 2

- [X] T015 [US2] Add a command registry to `frontend/src/components/layout/ShellContext.tsx` (`commands` + `registerCommands(ownerId, actions)` returning an unregister)
- [X] T016 [P] [US2] Extend `frontend/src/components/layout/CommandPalette.test.tsx`: an action runs on Enter, Tab stays inside, `aria-activedescendant` tracks the active option, Escape restores focus — must fail before T017
- [X] T017 [US2] Implement the contributed actions, focus trap, and `aria-activedescendant` in `frontend/src/components/layout/CommandPalette.tsx` (depends on T015)
- [X] T018 [US2] Register selection-aware commands (executar/cancelar/mover seleção) in `frontend/src/components/kanban/Board.tsx` (keeps the dispatch confirmation on move)
- [X] T019 [US2] Wire the registry into the palette and provide global commands (novo projeto; novo card in a project) in `frontend/src/components/layout/AppShell.tsx`

**Checkpoint**: US1 and US2 both work independently

---

## Phase 5: User Story 3 - Consistent navigation and identity (Priority: P2)

**Goal**: One "choose one" pattern; the board name shown once; connection vs runner labels distinguishable.

**Independent Test**: Open a board; the project name appears once; the selector/filter/switcher behave identically by keyboard and pointer; connection and runner labels differ.

### Tests for User Story 3

- [X] T020 [P] [US3] Write `frontend/src/components/ui/select-menu.test.tsx` (trigger/menu keyboard model, Escape restores focus, optional search) — must fail before T021
- [X] T021 [US3] Implement `frontend/src/components/ui/select-menu.tsx` on the existing `Popover`/`DropdownMenu` primitives and export it from `frontend/src/components/ui/index.ts`
- [X] T022 [P] [US3] Extend `frontend/src/components/kanban/BoardSelector.test.tsx`: board name only, "padrão" separate, keyboard/pointer parity — must fail before T023

### Implementation for User Story 3

- [X] T023 [US3] Adopt `SelectMenu` in `frontend/src/components/kanban/BoardSelector.tsx` (board name only; the default marker is a separate element; full name in `title`)
- [X] T024 [US3] Adopt `SelectMenu` in `frontend/src/components/kanban/EpicFilterSelect.tsx` (searchable)
- [X] T025 [US3] Adopt `SelectMenu` in `frontend/src/components/projects/ProjectSwitcher.tsx`
- [X] T026 [P] [US3] Extend `frontend/src/components/operations/OperationsStrip.test.tsx` for distinct connection vs runner labels — must fail before T027
- [X] T027 [US3] Make the connection ("Ao vivo") and runner-machines labels distinguishable in `frontend/src/components/operations/OperationsStrip.tsx` and `frontend/src/components/projects/RunnerStatusButton.tsx`

**Checkpoint**: US1–US3 all work independently

---

## Phase 6: User Story 4 - Design-rule and language conformance (Priority: P3)

**Goal**: pt-BR labels, no cobalt category tag, quieter live region, readable micro-text.

**Independent Test**: No English user-facing string; the live region does not re-announce on a refresh; pipeline labels ≥11px.

### Implementation for User Story 4

- [X] T028 [P] [US4] Extend `frontend/src/components/kanban/StatusBadge.test.tsx` for the pt-BR `idle` label — must fail before T029
- [X] T029 [US4] Change the `idle` label to "Ocioso" in `frontend/src/components/kanban/StatusBadge.tsx`
- [X] T030 [P] [US4] Extend `frontend/src/components/kanban/Column.test.tsx` and raise the pipeline labels from `2xs` to `xs` in `frontend/src/components/kanban/Column.tsx`
- [X] T031 [US4] Make `frontend/src/components/operations/OperationsStrip.tsx` announce only meaningful change (compare previous values; reserve polite announcements for transitions) and update its test

**Checkpoint**: US1–US4 all work independently

---

## Phase 7: User Story 5 - Density, disclosure, and ergonomics (Priority: P3)

**Goal**: Reduce non-actionable clutter, fix touch targets, and add select-all to batch selection.

**Independent Test**: Zero activity is quiet; controls meet the touch floor on a phone; select-all works.

### Implementation for User Story 5

- [X] T032 [US5] Suppress/mute all-zero telemetry and demote non-actionable helper text in `frontend/src/components/operations/OperationsStrip.tsx` and `frontend/src/pages/BoardPage.tsx`
- [X] T033 [US5] Enlarge interactive controls to the touch-target floor (≥44×44 px) at ≤640px in `frontend/src/components/kanban/Board.tsx` (selection toggle) and `frontend/src/components/kanban/Card.tsx` (checkbox)
- [X] T034 [P] [US5] Extend `frontend/src/hooks/useCardSelection.ts` with `selectAll` and range selection + a unit test `frontend/src/hooks/useCardSelection.test.ts`
- [X] T035 [US5] Add the select-all affordance to `frontend/src/components/kanban/BatchActionBar.tsx` and its test (depends on T034)

**Checkpoint**: US1–US5 all work independently

---

## Phase 8: User Story 6 - Composition from the UI library (Priority: P3)

**Goal**: Remove legacy import paths from touched files.

**Independent Test**: Touched files import the canonical UI library.

### Implementation for User Story 6

- [X] T036 [US6] Replace the legacy `styles/ui` imports with `../ui` in `frontend/src/pages/BoardPage.tsx` and `frontend/src/components/kanban/Card.tsx`

**Checkpoint**: All user stories are independently functional

---

## Phase 9: Polish & Cross-Cutting Concerns

**Purpose**: Verification and conformance across user stories.

- [X] T037 [P] Run frontend typecheck and tests (`cd frontend && npm run typecheck && npm test`)
- [X] T038 [P] Run the backend summary tests (`cd backend && pytest tests/test_operations_summary.py -q`)
- [X] T039 [P] Run the backend type check (mypy / pyright) on `backend/app`
- [X] T040 Design-rule conformance sweep: no Tailwind, no resting shadows/gradients, type ≤ 20px, no cobalt category tags, no English user-facing strings (FR-019 / SC-011), and an independent design-rule review note
- [X] T041 Run the `quickstart.md` scenarios S1–S6 and confirm every failure signal is absent
- [X] T042 [P] Update `README.md` for the per-project status on the home and the palette actions

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies - can start immediately
- **Foundational (Phase 2)**: Depends on Setup; BLOCKS US1 (per-project counts)
- **User Stories (Phase 3+)**: US2/US3 are independent of the foundational backend once types exist; US1 needs Phase 2
- **Polish (Phase 9)**: Depends on all desired user stories

### User Story Dependencies

- **US1 (P1)**: After Foundational (T003/T004)
- **US2 (P2)**: Independent (shell + board command registry)
- **US3 (P2)**: Independent (board header + a new UI primitive)
- **US4 (P3)**: Touches `StatusBadge`, `Column`, `OperationsStrip` — sequence after US1/US3 for `OperationsStrip`
- **US5 (P3)**: Touches `OperationsStrip`, `Board`, `Card`, `BatchActionBar` — sequence after US1/US4 for `OperationsStrip`
- **US6 (P3)**: Independent

### Shared-file serialization (avoid cross-story conflicts)

- `frontend/src/components/operations/OperationsStrip.tsx` is edited by **T027 (US3), T031 (US4), T032 (US5)** — apply in phase order.
- `frontend/src/components/layout/AppShell.tsx` is edited by **T014 (US1), T019 (US2)** — sequence.
- `frontend/src/components/kanban/Board.tsx` is edited by **T018 (US2), T033 (US5)** — sequence.
- `frontend/src/pages/BoardPage.tsx` is edited by **T032 (US5), T036 (US6)** — sequence.
- `frontend/src/components/projects/ProjectCard.tsx` is edited by **T008 (US1)** only.

### Within Each User Story

- Tests MUST be written and FAIL before implementation
- Backend service change (T004) satisfies its failing test (T003)
- Core component → integration into the shell
- Story complete before moving to the next priority

### Parallel Opportunities

- T001 and T002 run in parallel
- After Foundational: US2 (T015–T019) and US3 (T020–T027) can be staffed in parallel
- Within US1: the test tasks (T005, T007, T009, T011, T013) run in parallel; the leaf components (T006, T008) can follow
- Within US3: T020 and T022 run in parallel
- Polish: T037, T038, T039, T042 run in parallel

---

## Parallel Example: User Story 1

```bash
# Tests first, in parallel
Task: "Write frontend/src/components/projects/ProjectStatusChip.test.tsx"
Task: "Extend frontend/src/components/projects/ProjectCard.test.tsx"
Task: "Extend frontend/src/pages/HomePage.test.tsx"
Task: "Extend frontend/src/components/layout/Navbar.test.tsx"
```

## Parallel Example: Foundational

```bash
Task: "Write backend/tests/test_operations_summary.py additions"
Task: "Add ProjectOperations to frontend/src/types/api.ts"
Task: "Add ProjectOperations to backend/app/schemas/operations.py"
```

---

## Implementation Strategy

### MVP First (User Story 1)

1. Complete Phase 1: Setup
2. Complete Phase 2: Foundational (per-project counts)
3. Complete Phase 3: US1 (lean, fleet-aware home)
4. **STOP and VALIDATE**: Confirm S1 in `quickstart.md`
5. Deploy/demo - this resolves the critique's top finding

### Incremental Delivery

1. Setup + Foundational → Foundation ready
2. US1 → lean home → demo
3. US2 → palette commands → demo
4. US3 → consistent navigation & identity → demo
5. US4 → design-rule & language → demo
6. US5 → density & ergonomics → demo
7. US6 → composition cleanup → demo

### Parallel Team Strategy

1. Team completes Setup + Foundational together
2. Then: Developer A = US1, Developer B = US2, Developer C = US3
3. US4/US5 follow US1/US3; US6 is small and can land anytime

---

## Notes

- [P] tasks = different files, no dependencies
- [Story] label maps task to a specific user story for traceability
- Batch card **move** MUST keep naming the agent dispatch (Constitution II)
- Design rules are hard limits, not preferences (FR-019 / SC-011)
- Commit after each task or logical group
- Stop at any checkpoint to validate a story independently
