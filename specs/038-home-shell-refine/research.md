# Phase 0 Research: Home & Shell Refinement

**Feature**: `038-home-shell-refine` | **Date**: 2026-12-09

Each section resolves an unknown from the plan's Technical Context. Format: Decision / Rationale / Alternatives considered.

---

## R1 — Per-project status on the home

**Decision**: Extend the existing `GET /api/v1/operations/summary` with a `projects[]` array of `{ project_id, running, queued, failed }` (permission-scoped, same as the instance counts). The home reads it from the single summary response.

**Rationale**: The home shows every project; a per-project chip must not fan out into N requests. The service already computes the same counts by status; adding a `group by project_id` pass is cheap and keeps the client O(1). No schema change.

**Alternatives considered**:
- *Call the summary once per project* — rejected: N requests on the fold, and it does not scale with many projects.
- *A new `/projects/status` endpoint* — rejected: duplicative; the summary already owns this data.

---

## R2 — The home stays a lean launcher

**Decision**: Remove the duplicated `<OperationsStrip panel />` from `HomePage`. The **shell ops bar is the single instance telemetry**. The home leads with a header, one primary action, the project portfolio (with per-project chips), and recent activity.

**Rationale**: The critique's top finding (F1) and the chosen direction. Repeating the same four figures twice is noise; the shell already owns instance telemetry.

**Alternatives considered**:
- *Keep the panel but make it per-project* — rejected for v1: the per-project signal lives on the cards, which is where it belongs.
- *Remove the ops bar and keep the panel* — rejected: the strip must persist across all surfaces.

---

## R3 — One primary action on the home

**Decision**: Suppress the navbar's "Novo projeto" control while on the home route, so the page owns the single primary. Implemented by route detection in the navbar (or a shell-level flag), not by hiding the page button.

**Rationale**: FR-002 / F2. Two cobalt-adjacent create buttons on one screen dilute the primary.

**Alternatives considered**:
- *Hide the page button and keep the navbar one* — rejected: the empty-state and portfolio live on the page; the page owns the action.

---

## R4 — Palette actions without coupling it to the board

**Decision**: Add a **shell-level command registry** (extend `ShellContext` with `commands` + a `registerCommands` API). The board registers selection-aware actions (mover / executar / cancelar) when a selection exists; the shell registers global actions (novo projeto; novo card when inside a project). The palette renders navigation **plus** available commands.

**Rationale**: The palette is mounted in `AppShell`, but batch actions live in `Board`. A small registry keeps the palette decoupled and lets actions appear only when they are valid (e.g., move needs a selection + a target column). Batch **move** keeps the existing confirmation naming the agent dispatch.

**Alternatives considered**:
- *Palette reads the URL and re-implements board logic* — rejected: duplicates board state and confirmation logic.
- *A global store (Redux/Zustand)* — rejected: a new dependency for one cross-cutting concern.

---

## R5 — Palette accessibility

**Decision**: Trap focus within the palette while open; give each option an id and wire the search input's `aria-activedescendant` to the active option (focus stays in the input, the active row is announced). Clarify the label/placeholder now that it acts.

**Rationale**: FR-007 / F7 — Tab currently escapes behind the overlay and the active option is never announced.

**Alternatives considered**:
- *Move DOM focus to each option* — rejected: worse for a filter-as-you-type combobox; `aria-activedescendant` is the correct pattern.

---

## R6 — One "choose one" pattern

**Decision**: Add a shared `SelectMenu` UI primitive built on the existing `DropdownMenu`/`Popover` (roving focus, arrow/Home/End, Escape, optional search) and adopt it for `BoardSelector`, `EpicFilterSelect`, and `ProjectSwitcher`. Replace the native `<select>` in `BoardSelector`.

**Rationale**: FR-009 / F5 — three different affordances (custom dropdown, native select, popover+search) for the same job. A single primitive gives consistent keyboard/pointer behavior and matches the DS.

**Alternatives considered**:
- *Native `<select>` everywhere* — rejected: loses search and rich option rendering the epic filter needs.
- *Keep three* — rejected: the inconsistency is the finding.

---

## R7 — The board name appears once

**Decision**: `BoardSelector` renders the board name; the "(padrão)" marker becomes a separate `Badge`; when a board's name embeds the project name, render its distinguishing portion and keep the full name in `title`.

**Rationale**: FR-008 / SC-005 / F3. The default board's stored name is `Kanban - <project>`; we de-duplicate at the chrome level rather than changing stored data.

**Alternatives considered**:
- *Change default board names in the backend* — rejected: out of scope and would perturb existing data/tests.

---

## R8 — Distinguishable connection vs runner labels

**Decision**: Use distinct wording and tooltips — a live-socket indicator ("Ao vivo") and a runner-machines indicator ("Seus runners: online/offline"). Never rely on color alone.

**Rationale**: F10 — a newcomer cannot tell a green "Tempo real" from an amber "Runner offline".

**Alternatives considered**:
- *Merge them into one control* — rejected: they are genuinely different states.

---

## R9 — Neutral recency marker

**Decision**: `ProjectCard`'s recency marker uses a neutral `Badge` (`$tone="neutral"`), not `primary`.

**Rationale**: FR-011 / F4 — the Cobalt Focus Rule reserves the primary accent; "Recente" is a category, not state.

---

## R10 — pt-BR status vocabulary

**Decision**: `StatusBadge` `idle` label becomes "Ocioso" (and any other English leak is fixed).

**Rationale**: FR-012 / F8 — the product's copy language is pt-BR.

---

## R11 — A quieter live region

**Decision**: The ops strip keeps `role="status"` but announces only on meaningful change: compare against the previous values and let the live region carry a summarised status rather than a node that re-renders every poll; reserve polite announcements for state transitions (e.g., running→failed, connection drop).

**Rationale**: FR-013 / F17 — a 10s `refetchInterval` on a polite live region can re-announce unchanged values.

**Alternatives considered**:
- *`aria-live="off"` and no announcements* — rejected: sampling accessibility requires the state changes to be announced.

---

## R12 — Readable micro-text

**Decision**: Raise the column pipeline labels (`Column.tsx`) from `2xs` (10px) to `xs` (11px); keep the mono card key at the DS Monospace Contract minimum.

**Rationale**: FR-014 — the detector flagged the new 10px labels below the functional floor.

---

## R13 — Disclosure, touch targets, and select-all

**Decision**: Hide/de-emphasise all-zero telemetry and demote always-on helper text to tooltips when non-actionable; ensure interactive controls meet the touch-target floor at ≤640px; add **select-all** (and shift-range) to `useCardSelection` + `BatchActionBar`.

**Rationale**: FR-015/016/017 / F12/F13/F14.

**Alternatives considered**:
- *Remove helper text entirely* — rejected: some hints are load-bearing; demote, don't delete.

---

## R14 — Compose from the UI library

**Decision**: Rewrite `HomePage`'s layout to use the `ui/` barrel (`Stack`, `Row`, `PageHeader`/`SectionHeader`) instead of redeclared primitives, and switch the touched legacy imports (`BoardPage`, `Card`) off `styles/ui` to `../ui`.

**Rationale**: FR-018 / F15/F16 — the design system is the single source; legacy paths drift.

**Alternatives considered**:
- *Leave the shims* — rejected: they are exactly the drift the finding names.

---

## R15 — The home's connection state

**Decision**: Source the home's connection state from the **operations summary poll** itself: when the summary query is fetching/erroring it is treated as "reconnecting", and a successful refetch is "live". The shell's `status.connected` (the project WebSocket, set by `ProjectLayout`/`SettingsLayout`) stays the board's live-socket indicator. On the board both are shown; on the home only the summary-derived state is shown, so no surface shows connection while another omits it.

**Rationale**: FR-004 / F11. The home has no project WebSocket, so reusing `status` there is impossible; the summary already refetches on a 10s cadence and its query state faithfully reflects reachability of the backend.

**Alternatives considered**:
- *Open a shell-level WebSocket for the home* — rejected: a second socket for one indicator.
- *Remove the connection indicator from all surfaces* — rejected: it is load-bearing on the board.
