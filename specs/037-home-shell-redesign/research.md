# Phase 0 Research: Home & App Shell Redesign

**Feature**: `037-home-shell-redesign` | **Date**: 2026-12-09

Each section resolves an unknown from the plan's Technical Context. Format: Decision / Rationale / Alternatives considered.

---

## R1 — Data source for the shell operational strip

**Decision**: Compose the strip from three existing-plus-one-new sources: (a) a **new read-only endpoint** `GET /api/v1/operations/summary` for cross-project job counts (running / queued / failed), tokens today, and a short recent-activity list; (b) the **existing** usage aggregation (`GET /api/v1/usage/summary`, which already supports an instance-wide query) as the server-side source that the new endpoint folds in for tokens today; (c) the **existing** `useMyRunners` hook for runner capacity.

**Rationale**: The audit found no cross-project jobs endpoint — only per-card (`/cards/{id}/runs`), per-board, and per-project (`/slot-queue`) reads, plus `Epic.job_state`. Aggregating those client-side would require loading every project's board. A single aggregate endpoint keeps the strip O(1) for the client, matches the constitution's REST+test discipline, and needs no schema change (it reads existing card/epic/usage tables). One endpoint owns the tokens-today metric so the strip cannot disagree with itself.

**Alternatives considered**:
- *Derive counts client-side from all boards* — rejected: N-requests cascade, unbounded, and the shell renders on every page including settings.
- *Scope the strip to the selected project only* — rejected: it fails the spec's "fleet" intent and leaves the home (no selected project) with nothing to show.
- *Reuse the WebSocket to push an aggregate* — rejected for v1: adds protocol surface; the 10s poll cadence of `useMyRunners` is already accepted for live-ish shell state, and board/queue stops are still pushed in real time on the pages that own them.

---

## R2 — Shape of the home surface

**Decision**: Create a **new `HomePage`** component bound to the index route, replacing `HomeRedirect` as the landing surface. It renders (1) the operational strip's full panel, (2) a **project portfolio** from `api.listProjects` cross-referenced with `useRecentProjects`, (3) a **recent activity** list from `GET /operations/summary`'s `recent[]`, and (4) a primary `Novo projeto` action reusing the existing `ProjectForm`/`AllProjectsModal` triggers. Automatic open of the last-used project becomes an **explicit, announced** affordance ("Continuar em <projeto>"), never a silent redirect.

**Rationale**: The route is the most-used surface and currently has zero UI. All the data already exists (`GET /projects`, recents, usage); only recent-activity needs the new endpoint (R1). Reusing `ProjectForm` keeps project creation in one place.

**Alternatives considered**:
- *Keep the redirect and dress up the empty state only* — rejected: it leaves the "silent teleport" (F1) and the disorientation (F3) intact.
- *Make the home a full dashboard duplicating the board* — rejected as scope creep; the portfolio + activity + strip is the minimum that satisfies US2.

---

## R3 — Location indicator (breadcrumb) without a new framework

**Decision**: Add a small `LocationBar` component rendering `Projeto › Seção [› Épico]`, derived from `parseProjectPath` + the loaded project + (where applicable) the epic in context. `ProjectLayout` stops rendering the raw `<h1>{project.name}</h1>` and renders `LocationBar` instead; the section title moves into page headers via the existing `PageHeader`.

**Rationale**: There is no breadcrumb component today; the only location cues are the sidebar `aria-current` and the navbar `ProjectSwitcher`, which is why the project name is repeated three times. A single component removes the redundancy and encodes the spec-driven flow. `routes/paths.ts` already exposes every helper needed (`parseProjectPath`, `SECTION_LABELS`, `epicPath`).

**Alternatives considered**:
- *Reuse `PageHeader` alone as the location* — rejected: `PageHeader` carries no hierarchy and would not stop the triple repetition.
- *Add a routing/breadcrumb library* — rejected: violates the stack's minimal-dependency spirit and the data is already local.

---

## R4 — App-level navigation (Runner) relocation

**Decision**: Move `Runner` out of the per-project sidebar list into app-level chrome (the grouped top bar / account area, next to the existing runner status control). `ProjectSidebar` drops the injected Runner item; `SettingsSidebar` and `RunnerStatusButton` already treat it as app-level.

**Rationale**: `RUNNER_PATH` is `/runner` (outside any project) and `AppShell` already special-cases it as app-level; listing it as the 4th project section mismatches the real-world model (F5).

**Alternatives considered**:
- *Leave it in the project sidebar* — rejected: it is the clearest "Match system / real world" defect in the audit.

---

## R5 — Command palette and global keyboard layer (net-new, no dependency)

**Decision**: Build a global keyboard layer as a shell-level effect: **Cmd/Ctrl-K** opens a `CommandPalette` built on the existing `Popover`/`DropdownMenu` primitives (roving focus, arrow/Home/End nav, Escape dismiss via `usePopoverDismiss`). The palette indexes projects (`api.listProjects`), the current project's cards, and epics (`queryKeys.epics`) and navigates with `react-router`. Register additional accelerators: `/` focus search where present, `n` new card on the board, `g` then section to jump. All accelerators are inert while a text input/textarea/contenteditable has focus.

**Rationale**: The only global `keydown` listener today is the modal focus trap; no palette or `useHotkeys` exists. Reusing `DropdownMenu` avoids a new dependency and inherits the accessibility already implemented there.

**Alternatives considered**:
- *Adopt a third-party command-palette package* — rejected: a direct dependency for one component when the primitives already cover focus management.
- *Keyboard shortcuts without a palette* — rejected: shortcuts alone fail the "jump by typing" acceptance scenario.

---

## R6 — Batch card actions (selection + action bar)

**Decision**: Add a `useCardSelection` hook and a `BatchActionBar` on the board. Selection is entered explicitly (checkbox affordance / `x` on a focused card); the bar offers **move**, **run**, and **cancel** on the selected set. Each action reuses existing per-card API methods (`api.runCard`, `api.cancelCard`, and the board move call used by drag-and-drop). **Batch move requires a confirmation that names the agent dispatch**, per Constitution II, and preserves the target column's `auto_advance`.

**Rationale**: No multi-select or bulk pattern exists in the app. Reusing the single-card endpoints keeps the server contract unchanged and the optimistic-update/rollback behavior already implemented for single actions.

**Alternatives considered**:
- *New bulk endpoints* — rejected: the per-card calls already exist, are idempotent enough, and batching server-side adds dispatch-ordering complexity for no user-visible gain.
- *Silent batch move* — rejected: it dispatches agents; the constitution requires explicit, named consequences.

---

## R7 — Accessibility for live shell state

**Decision**: Extend the app's existing conventions: the operational strip is a `role="status"` region (polite) so count changes are announced; connection and runner state keep a text label at every breakpoint and are never color-only; collapsed/small-screen nav items expose their name via `aria-label` **and** a visible-on-focus label (not a `title`-only tooltip); the location indicator uses a real `nav`/list structure. Empty/degraded states reuse `Notice`.

**Rationale**: `role="status"` is already used in ~138 places (LoadingState, Notice, save indicators), and explicit `aria-live` appears in a few forms — so the pattern is established. The audit flagged color-only runner/connection dots at ≤900px and `title`-only labels as Sam's failures (F9, F19).

**Alternatives considered**:
- *Assertive `role="alert"` for counts* — rejected as too noisy for a continuously updating number.

---

## R8 — Draft preservation for substantial forms

**Decision**: Persist in-progress input for the card form and project form to `localStorage`, following the existing `services/preferences.ts` pattern (namespaced key, change event), and restore on reopen; clear on successful submit or explicit discard.

**Rationale**: `preferences.ts` already provides the storage/event idiom (used by recents, sidebar-collapsed, panel settings). No server change; the feature is user-local.

**Alternatives considered**:
- *Server-side drafts* — rejected as over-scope and a schema change.
- *`sessionStorage`* — rejected: the value of a draft is surviving a browser restart or crash, which only `localStorage` gives.

---

## R9 — Density without breaking the design system

**Decision**: Increase density strictly through **composition**: reduce the board's `min-height`, surface the column agent chain/auto-advance inline in the column header, give the board header one primary action and demote the rest, add per-column counts, and add the operational strip — all using existing tokens (`theme.colors`, `theme.space`, `StatusDotBadge` tones), the existing type ceiling (20px), and the monospace contract for keys/refs. No new colors, no decoration on resting surfaces, no new shadows/gradients.

**Rationale**: FR-024/SC-010 make design-system conformance a requirement; the audit confirmed the system is respected but under-used. The fix is composition, not enforcement, so it must not introduce violations.

**Alternatives considered**:
- *Illustrative micro-charts or hero headers on the shell* — rejected: violates Flat-At-Rest and the type ceiling; the product's restraint is a commitment, not a gap.
