# Feature Specification: Home & Shell Refinement

**Feature Branch**: `038-home-shell-refine`

**Created**: 2026-12-09

**Status**: Draft

**Input**: User description: "run /speckit-specify to this new critique" (the post-redesign design critique of the home and app shell, scoring 27/40, and its 18 findings with the chosen direction: fix the home first, keep it a lean launcher, and give the command palette real actions plus accessibility).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - A lean, fleet-aware home (Priority: P1)

As a user, I want the home to be a clean launcher that shows each project's live state and exactly one way to start, so I am not shown the same telemetry twice, two competing "create" buttons, or project cards that tell me nothing about the fleet.

**Why this priority**: The redesign made the home the most cluttered surface — it repeats the shell's operational strip as a panel, duplicates the primary action, and shows project cards with no operational signal. This is the chosen first fix and the clearest remaining gap.

**Independent Test**: Open the home and confirm: the instance telemetry appears once, there is a single primary action, and each project card shows its live state (jobs running/queued/failed).

**Acceptance Scenarios**:

1. **Given** the user opens the home, **When** it renders, **Then** the instance-level operational telemetry appears exactly once (in the shell), not repeated on the page.
2. **Given** the home renders, **When** the user looks for the primary action, **Then** exactly one primary "create/open" action is present (no duplicate).
3. **Given** the user has projects, **When** they scan the home, **Then** each project card shows a compact live status (running / queued / failed) for that project.
4. **Given** the shell shows a connection state on the board, **When** the user is on the home, **Then** the connection state is shown consistently (or omitted consistently on both).

---

### User Story 2 - A command palette that commands (Priority: P2)

As a frequent user, I want the keyboard palette to perform actions — not only navigate — and to keep keyboard focus while open, so the fastest surface is also a capable one.

**Why this priority**: The palette is named "comandos" but only navigates, and it does not trap focus or announce the active option. It is the second highest-value fix.

**Independent Test**: Open the palette with the keyboard and, without a mouse, trigger a creation action and a batch action on the current selection; confirm focus never leaves the palette and the active option is announced.

**Acceptance Scenarios**:

1. **Given** the palette is open, **When** the user types, **Then** results include navigation targets and a curated action set (create card/project; move/run/cancel the current selection).
2. **Given** the palette is open, **When** the user presses Tab, **Then** focus remains within the palette.
3. **Given** the palette is open, **When** the active result changes, **Then** the change is announced to assistive technology.
4. **Given** the palette's capability set, **When** the user reads its label and placeholder, **Then** they accurately describe what it can do.

---

### User Story 3 - Consistent navigation and identity (Priority: P2)

As a user, I want the board header and shell to name things once, use one "choose one" pattern, and distinguish the live connection from my runner machines, so the interface stops repeating itself and stops confusing two different states.

**Why this priority**: The board still names the project and section three times, mixes three pick-one affordances, and shows two green/amber statuses that a newcomer cannot tell apart.

**Independent Test**: Open a board and confirm the project name appears at most once in the primary chrome, the pick-one controls behave identically by keyboard and pointer, and the connection state is labeled distinctly from the runner state.

**Acceptance Scenarios**:

1. **Given** the user is on a board, **When** they read the header, **Then** the board selector shows the board name only and the default-board marker is a separate element.
2. **Given** the header has "choose one" controls, **When** the user operates them by keyboard and by pointer, **Then** they behave the same way.
3. **Given** both the connection state and the runner-machines state are visible, **When** the user reads them, **Then** each is distinguishable by its label, not only by color.

---

### User Story 4 - Design-rule and language conformance (Priority: P3)

As a user, I want the interface to obey the product's own design rules and speak one language, so accents mean state, resting surfaces stay quiet, and nothing reads as machine-translated.

**Why this priority**: A few small violations remain: cobalt used as a category tag, an English status label, a noisy live region, and a micro-text below the readable floor.

**Independent Test**: Review the shell and board against the design rules and confirm: no cobalt category tags, no English user-facing strings, the live region announces only real changes, and no functional text below the readable floor.

**Acceptance Scenarios**:

1. **Given** the home shows a recent-project marker, **When** it renders, **Then** the marker uses a neutral treatment, not the reserved primary accent.
2. **Given** a resting card shows its status, **When** the user reads it, **Then** the label is in the product's language (no English).
3. **Given** the shell's live region is present, **When** values do not change between refreshes, **Then** nothing is re-announced.
4. **Given** a column shows its pipeline labels, **When** the user reads them, **Then** the text is not below the readable floor.

---

### User Story 5 - Density, disclosure, and ergonomics (Priority: P3)

As a user, I want non-actionable clutter hidden, touch targets that fit a thumb, and a batch-selection entry that scales, so the shell stays calm and usable on a phone and for many cards.

**Why this priority**: All-zero telemetry and always-on helper text add noise; several controls are below the touch-target floor; batch selection lacks a select-all.

**Independent Test**: On a phone, operate the primary controls and a batch selection; confirm targets are large enough and a select-all exists; confirm all-zero/advisory content is reduced.

**Acceptance Scenarios**:

1. **Given** there is no activity, **When** the shell renders, **Then** all-zero telemetry and non-actionable helper text are reduced or hidden.
2. **Given** the user is on a small screen, **When** they tap the interactive controls, **Then** each meets the minimum touch-target size.
3. **Given** the user enters batch mode, **When** they want to act on many cards, **Then** they can select all (and, where feasible, a range) beyond toggling card by card.

---

### User Story 6 - Consistent composition from the UI library (Priority: P3)

As a maintainer, I want the new surfaces composed from the shared UI library, so the design system stays the single source and the codebase does not drift.

**Why this priority**: The home redeclares layout primitives and some components import a legacy style path instead of the canonical UI barrel.

**Independent Test**: Confirm the home uses the shared layout primitives and that touched files import from the canonical UI library.

**Acceptance Scenarios**:

1. **Given** the home page, **When** it lays out its sections, **Then** it composes the shared UI library primitives rather than redeclaring them.
2. **Given** a touched component, **When** it imports UI primitives, **Then** it uses the canonical UI library entry, not a legacy path.

---

### Edge Cases

- A fresh instance with zero projects, zero activity, and an offline runner.
- Many projects on the home and many cards in batch mode.
- The palette opened while a text field has focus, and while a batch selection exists (no selection to act on).
- A board with the maximum number of columns (target-column choice).
- Very long project, board, and epic names in the header.
- Reduced-motion and zoomed layouts on small screens.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The instance-level operational telemetry MUST appear exactly once in the shell; the home MUST NOT repeat it.
- **FR-002**: The home MUST present exactly one primary create/open action; global creation actions MUST NOT be duplicated on the home.
- **FR-003**: Each project shown on the home MUST display its live status (jobs running / queued / failed) so the fleet is legible without opening the project.
- **FR-004**: The live connection state MUST be shown consistently across surfaces — no surface may show it while another omits it.
- **FR-005**: The command palette MUST keep navigation and MUST add a curated action set: create a card/project, and move/run/cancel the current selection.
- **FR-006**: The palette's label and placeholder MUST accurately describe its capabilities.
- **FR-007**: The palette MUST trap keyboard focus while open and MUST announce the active result to assistive technology.
- **FR-008**: The board selector MUST show the board name only; the default-board marker MUST be a separate element that does not repeat the project/section name.
- **FR-009**: The board header's "choose one" controls MUST use one consistent interaction pattern for keyboard and pointer.
- **FR-010**: The live connection state and the runner-machines state MUST be distinguishable by label, not by color alone.
- **FR-011**: The reserved primary accent MUST NOT be used as a non-status category tag; the recent-project marker MUST use a neutral treatment.
- **FR-012**: All user-facing labels in the shell and board MUST be in the product's language (no English status strings such as "Idle").
- **FR-013**: The shell's live region MUST announce only meaningful changes — a change in a count or in the connection state between refreshes — and MUST NOT re-announce unchanged values on a refresh cycle.
- **FR-014**: Functional micro-text MUST NOT render below the minimum readable size.
- **FR-015**: Non-actionable content (all-zero telemetry, always-on helper text) MUST be reduced or hidden.
- **FR-016**: Interactive controls MUST meet the minimum touch-target size (at least 44×44 px) on small screens.
- **FR-017**: Batch selection MUST offer a select-all (and, where feasible, range selection) beyond per-card toggles.
- **FR-018**: New and touched UI MUST be composed from the shared UI library (no redeclared primitives, no legacy import paths).
- **FR-019**: All changes MUST conform to the project's design rules (single primary accent per surface, semantic hues reserved for state, the type-size ceiling, the monospace contract, no decoration on resting surfaces).

### Key Entities *(include if data involved)*

- **Operational summary**: The instance- and per-project view of live jobs (running / queued / failed) and tokens spent today.
- **Project status chip (home)**: A compact, live per-project status shown on a project card.
- **Command action**: A named, invocable action offered by the palette (create; move/run/cancel selection).
- **Location indicator**: The single element naming the current project and section.
- **Card selection**: The set of cards on which a batch action applies.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On the home, the instance operational telemetry appears exactly once.
- **SC-002**: The home shows exactly one primary action.
- **SC-003**: A user can determine a project's live state (running / queued / failed) from its home card without opening the project.
- **SC-004**: A keyboard-only user can trigger the palette's creation and batch actions, and focus never leaves the palette while it is open.
- **SC-005**: On any board, the project name appears at most once in the primary page chrome.
- **SC-006**: No user-facing string in the shell or board is English.
- **SC-007**: The board header's "choose one" controls behave identically for keyboard and pointer input.
- **SC-008**: The shell's live region does not re-announce unchanged values across a refresh cycle.
- **SC-009**: No functional text in the shell or board renders below the readable floor.
- **SC-010**: Every interactive control on small screens meets the touch-target floor (at least 44×44 px).
- **SC-011**: The design-rule review (run independently, e.g., by re-running the design critique) passes with no new violations.

## Assumptions

- The home remains a **lean launcher** (portfolio + recent activity), not a full dashboard.
- The palette keeps navigation and adds a **small curated** action set; it does not become a full action registry.
- The per-project status on the home reuses the existing operational-summary data; no new external data source and no schema change.
- The product's copy language is pt-BR; no internationalization framework is introduced.
- The small-screen breakpoint follows the shell's existing responsive breakpoints.
- The design system documentation is authoritative; this work changes composition and copy, not the palette, type scale, or motion rules.
