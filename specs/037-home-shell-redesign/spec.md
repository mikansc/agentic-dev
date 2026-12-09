# Feature Specification: Home & App Shell Redesign

**Feature Branch**: `037-home-shell-redesign`

**Created**: 2026-12-09

**Status**: Draft

**Input**: User description: "lets plan the result above" (the design critique of the home page and app shell, and its prioritized action plan: operational density first, full scope across all 21 findings)

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Operational status at a glance (Priority: P1)

As a member or administrator returning to the control plane, I want a single, always-visible summary of what my agent fleet is doing right now — jobs running, queued, failed, and tokens spent today — so I can tell "healthy and idle" apart from "broken" without opening each project.

**Why this priority**: The critique's top opportunity and the user's explicit first choice. The product's purpose is to orchestrate agents; without live operational signal the shell is silent at exactly the moment a returner needs reassurance, and an empty board reads as a failure. This is the highest-impact, smallest-surface change.

**Independent Test**: Load any authenticated page and confirm the summary is visible, reflects real state, and updates when a job starts, completes, or fails — without navigating away.

**Acceptance Scenarios**:

1. **Given** the user is signed in, **When** any protected page loads, **Then** a shell-level summary shows counts for running, queued, and failed jobs plus tokens spent today, using the product's semantic status tones.
2. **Given** a job starts, completes, or fails while the user is on the page, **When** the state changes, **Then** the summary updates without a manual refresh.
3. **Given** the user's live connection to the backend drops, **When** the summary cannot refresh, **Then** the connection state is shown clearly and with a text label (not color alone).
4. **Given** there is no activity, **When** the summary renders, **Then** it shows a calm, explicit "healthy idle" state rather than empty or ambiguous zeros.

---

### User Story 2 - A real home for returning users (Priority: P1)

As a user who opens the app, I want a home that shows my projects and what changed since I left, with one obvious way to start a new project, so I am never silently dropped into a project I did not choose.

**Why this priority**: The `/` route currently teleports the user into the most recent project with no feedback and dead-ends on a bare empty box when no projects exist. This is the first screen of every session and the activation moment for a fresh instance.

**Independent Test**: Visit the home route with zero, one, and many projects; confirm the page always presents a clear surface, a primary action, and never redirects without an announced reason.

**Acceptance Scenarios**:

1. **Given** the user has one or more projects, **When** they open the home route, **Then** they see their projects and recent activity, with a primary action to open or create a project.
2. **Given** the user has no projects, **When** they open the home route, **Then** they see a purposeful activation state with a short explanation of the flow and one primary action to create a project or connect a repository.
3. **Given** the system decides to open a specific project automatically, **When** that happens, **Then** the choice is announced and reversible rather than silent.
4. **Given** the projects fail to load, **When** the home renders, **Then** the error is shown with a clear retry action.

---

### User Story 3 - Coherent navigation and project identity (Priority: P2)

As a user, I want to know exactly where I am in the project and in the spec-driven flow, so I can move between sections without re-reading repeated labels or guessing.

**Why this priority**: Project identity is currently repeated three times, the breadcrumb of the flow is absent, an app-level page (Runner) is filed as a per-project section, and the top bar presents six equal-weight controls at once.

**Independent Test**: Navigate between a project's sections, its settings, and app-level pages; confirm one consistent location indicator and a grouped, predictable top bar.

**Acceptance Scenarios**:

1. **Given** the user is inside a project, **When** any project page renders, **Then** a single location indicator shows the project and the current section, and the project name is not repeated elsewhere on the page.
2. **Given** the user opens app-level pages (runner machines, account settings), **When** the navigation renders, **Then** those pages are presented as app-level, not as sections of a project.
3. **Given** the top bar renders, **When** the user looks at it, **Then** global actions are grouped so no single decision point presents more than four competing options.

---

### User Story 4 - Dense, purposeful board and header (Priority: P2)

As a user working a board, I want the board and its header to use their space purposefully — showing each column's agent chain, handoff behavior, and live counts — so an idle board reads as healthy and the next action is obvious.

**Why this priority**: The board's columns are large undifferentiated voids whose agent chain only appears on hover, and the header gives every control the same weight with no focal point.

**Independent Test**: Open a board with zero cards and with several; confirm columns communicate their behavior without hover and the header has one clear focal action.

**Acceptance Scenarios**:

1. **Given** a board renders, **When** the user scans the columns, **Then** each column shows its assigned agent chain and whether it auto-advances, without requiring hover.
2. **Given** a column has no cards, **When** it renders, **Then** it communicates an intentional empty state rather than an indeterminate blank area.
3. **Given** the board header renders, **When** the user looks at it, **Then** there is one clear primary action and the remaining controls (board selector, filters) are visually secondary.

---

### User Story 5 - Expert acceleration (Priority: P3)

As a frequent user, I want keyboard-driven navigation and batch actions, so I can reach a card, a project, or an epic and act on several cards at once without a mouse.

**Why this priority**: A control plane with no command palette, shortcuts, or bulk card actions fails its heaviest users. Lower priority than the shared surfaces because it adds capability rather than fixing a broken one.

**Independent Test**: Using only the keyboard, open a specific card and perform a batch action on multiple cards.

**Acceptance Scenarios**:

1. **Given** the user is anywhere in the shell, **When** they invoke the global command entry, **Then** they can jump to a project, card, or epic by typing.
2. **Given** the user selects multiple cards, **When** they choose a batch action (move, run, cancel), **Then** the action applies to all selected cards and reports the outcome.

---

### User Story 6 - Accessible, resilient, and characterful shell (Priority: P3)

As any user, including one relying on assistive technology or a phone, I want the shell to be operable, to recover gracefully from errors, and to feel like this product rather than a generic admin template.

**Why this priority**: Bundles the remaining notable gaps — icon-only navigation, color-only state, silent live updates, missing help, unguarded destructive actions, missing drafts, mobile thumb reach, and the absence of a product motif.

**Independent Test**: Complete the primary flows keyboard-only and on a phone; trigger a load error; start a destructive action; and confirm recovery, guidance, and a recognizable product identity.

**Acceptance Scenarios**:

1. **Given** navigation is collapsed or shown on a small screen, **When** the user focuses an item, **Then** its name is available to assistive technology and to sighted users.
2. **Given** a live state change occurs, **When** it happens, **Then** it is announced to assistive technology and is never conveyed by color alone.
3. **Given** the user cannot reach the top of the screen easily on a phone, **When** they need the primary action, **Then** it is reachable in the thumb zone.
4. **Given** the user begins an irreversible action, **When** they confirm it, **Then** the irreversibility is explicit and a recovery is offered where feasible.
5. **Given** the user abandons a substantial form, **When** they return to it, **Then** their in-progress input is preserved.
6. **Given** the user needs help, **When** they look for it, **Then** a contextual entry point is available in the shell.

---

### Edge Cases

- Zero projects, zero cards, zero runners, and zero activity on a fresh instance.
- Very large counts (hundreds of queued or failed jobs, large token totals) and long project/epic names.
- Loss and restoration of the live connection while the user is on a page.
- A destructive action (epic archive) when no undo is possible.
- A user with read-only or restricted permissions who lacks access to some operational data.
- Multiple projects when choosing the automatic-open target.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The shell MUST display, on every authenticated page, an always-visible summary of operational status: jobs running, queued, and failed, plus tokens spent today.
- **FR-002**: The operational summary MUST update automatically as live state changes and MUST be permission-scoped — it MUST NOT include counts or items from projects the current user cannot access.
- **FR-003**: The shell MUST present the real-time connection state with both a visual indicator and a text label, never by color alone.
- **FR-004**: The home route MUST present a real surface: the user's projects, recent activity, and a primary action to open or create a project.
- **FR-005**: The home MUST present a purposeful activation state when the user has no projects, including a short explanation of the flow and a primary action.
- **FR-006**: The home MUST NOT redirect the user to a specific project silently; any automatic open MUST be announced and reversible.
- **FR-007**: The home MUST show a recoverable error state with a retry action when project data fails to load.
- **FR-008**: Each project page MUST show a single location indicator identifying the project and the current section; the project name MUST NOT be repeated in redundant labels elsewhere on the page.
- **FR-009**: The location indicator MUST express the user's position in the spec-driven flow (for example, project, section, epic).
- **FR-010**: App-level pages (runner machines, account settings) MUST be presented as app-level navigation, not as sections of a project.
- **FR-011**: The top bar MUST group global actions so that no single decision point presents more than four competing options.
- **FR-012**: Each board column MUST show its assigned agent chain and whether it auto-advances, without requiring hover.
- **FR-013**: Empty board columns MUST communicate an intentional empty state rather than an indeterminate blank area.
- **FR-014**: The board header MUST have exactly one visually primary action, with remaining controls visually secondary.
- **FR-015**: The shell MUST provide a keyboard-invoked global entry to jump to a project, card, or epic.
- **FR-016**: Users MUST be able to select multiple cards and apply a batch action (move, run, cancel) with a reported outcome.
- **FR-017**: Collapsed or small-screen navigation items MUST expose their names to assistive technology and to sighted users on focus.
- **FR-018**: Live state changes in the shell MUST be announced to assistive technology through a single coalesced (polite) region, so frequent count updates do not flood the announcement queue.
- **FR-019**: The primary action on small screens MUST be positioned within the thumb zone.
- **FR-020**: Irreversible actions MUST state their irreversibility explicitly at confirmation; actions that can be reversed MUST offer an undo window, and actions that cannot MUST use a confirmation that names the irreversibility.
- **FR-021**: The card form and the project form MUST preserve in-progress input across navigation and restore it on return.
- **FR-022**: The shell MUST provide a contextual help entry point.
- **FR-023**: The shell MUST present a product wordmark on every authenticated page and one workbench motif, both consistent with the design system and defined in the project's design documentation, replacing the generic placeholder mark.
- **FR-024**: All shell and home changes MUST conform to the project's existing design rules (single primary accent per surface, semantic status colors reserved for system state, fixed type-size ceiling, monospace for keys/refs/branches, no decoration on resting surfaces).

### Key Entities *(include if data involved)*

- **Operational summary**: A read-only, user-scoped aggregate of live activity — jobs running, queued, and failed, and tokens spent today — shown in the shell.
- **Home surface**: The landing view presenting the user's projects, recent activity, and the primary create/open action.
- **Location indicator**: The single element describing the user's current project and section within the spec-driven flow.
- **Board column**: A reactive lane showing its assigned agents, auto-advance behavior, and card count.
- **Card selection**: A transient set of cards on which a batch action can be performed.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A returning user can determine the live state of the fleet (running, queued, failed, tokens today) within 5 seconds of any page load, without navigating away.
- **SC-002**: 100% of users land on the home surface or an announced, reversible project open — zero silent redirects.
- **SC-003**: A brand-new instance with zero projects presents an actionable next step on its first screen; a first-time user can start creating a project in a single action.
- **SC-004**: A user can identify their current project and section from a single location indicator on every project page, with the project name appearing exactly once in the primary page chrome.
- **SC-005**: On a board with no cards, users can describe each column's behavior (agents and auto-advance) without hovering.
- **SC-006**: A keyboard-only user can reach any project, card, or epic and perform a batch action without using a mouse.
- **SC-007**: Live state changes are announced to assistive technology; no shell state is conveyed by color alone.
- **SC-008**: On a phone, the primary action is reachable within the thumb zone on every primary flow.
- **SC-009**: Abandoning a substantial form and returning restores the user's input in 100% of tested cases.
- **SC-010**: The shell passes the project's design-rule review with no new violations (single primary accent, semantic-only status hues, type ceiling, monospace contract, no resting decoration).
- **SC-011**: The home and shell read as authored for this product in a blind review — an evaluator can name the product's purpose from the shell alone (a post-launch outcome check, verified by an independent design review rather than a build task).

## Assumptions

- The shell's operational summary reflects the same real-time data the product already streams to the connected client; no new external data source is introduced.
- "Tokens spent today" uses the instance's existing usage accounting and the signed-in user's permitted scope.
- The design system in the project's design documentation is authoritative; this feature changes composition and density, not the palette, type scale, or motion rules.
- Destructive-action recovery uses an undo window where technically feasible; where irreversible (for example, epic archive), the confirmation itself carries the warning.
- App-level navigation targets already exist; this feature relocates their presentation rather than creating new pages.
- Mobile support targets the existing responsive breakpoints already defined for the shell.
- Priorities P1 (operational summary, home) ship first; P2 and P3 stories follow without blocking the P1 increments.
