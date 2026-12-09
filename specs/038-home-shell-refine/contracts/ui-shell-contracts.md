# Contract: UI surfaces and components (refinement)

**Feature**: `038-home-shell-refine` | Application-level contracts (props/behavior/accessibility).

---

## HomePage (lean launcher)

**Reads**: `api.listProjects`, `useRecentProjects`, `useOperationsSummary` (instance-wide, now with `projects[]`).

**Renders**: header; **one** primary action; project portfolio (each card carries a `ProjectStatusChip`); recent activity.

**Does NOT render**: the instance operational strip (the shell ops bar owns it). No duplicated create action.

**Composition**: uses the `ui/` barrel (`Stack`/`Row`/`SectionHeader`), not locally redeclared primitives.

**States**: loading, empty (activation with a single primary action), error (retry).

---

## ProjectStatusChip

**Props**: `{ running: number; queued: number; failed: number }`.

**Content**: compact counts, each with its semantic tone (`info` running, `warning` queued, `danger` failed). Zero values are muted or omitted, not shown as four loud zeros.

**Accessibility**: text labels present; never color-only; the chip does not repeat the global strip's verbosity.

---

## CommandPalette (command surface)

**Open**: Cmd/Ctrl-K (unchanged).

**Index**: navigation targets (unchanged) **plus** contributed `CommandAction`s:
- global: "Novo projeto"; "Novo card" when inside a project;
- board: "Executar seleção", "Cancelar seleção", "Mover seleção" — present only while a card selection exists; move renders the board's target columns.

**Behavior**: Enter invokes the active entry (navigate or run); Escape closes; the palette clears/closes after running an action.

**Accessibility**: while open, focus is trapped; the search input keeps DOM focus and sets `aria-activedescendant` to the active option's id; the active option carries `aria-selected`; the container is `role="dialog" aria-modal="true"`.

**Label**: accurately describes capability (navigation + actions).

---

## ShellContext (command registry)

**Adds**: `commands: CommandAction[]` and `registerCommands(ownerId, actions): () => void` (unregister on cleanup).

**Rules**: a component registers commands on mount and unregisters on unmount; the palette merges navigation + all registered commands. Board-contributed commands reference the live selection.

---

## SelectMenu (shared "choose one" primitive)

**Props**: `{ value, options: SelectMenuOption[], onChange, ariaLabel, searchable?, placeholder?, leading? }`.

**Behavior**: a trigger button opening a `Popover` + `DropdownMenu` (roving focus, Arrow/Home/End, Escape restores focus to the trigger, click-outside dismisses); optional in-menu search for long lists.

**Adopted by**: `BoardSelector` (replaces the native `<select>`), `EpicFilterSelect`, `ProjectSwitcher`.

**Accessibility**: trigger is a `button` with `aria-haspopup="menu"` and `aria-expanded`; options are `role="menuitemradio"` with `aria-checked`.

---

## BoardSelector

Renders the board name only; the default-board marker ("padrão") is a separate `description`/`Badge`, not concatenated into the label. When a board's name embeds the project name, render its distinguishing portion with the full name in `title`. The project name appears at most once in the page chrome.

---

## StatusBadge (labels)

`idle` → **"Ocioso"** (pt-BR). All other labels unchanged. No English user-facing string in the shell or board.

---

## OperationsStrip (quieter live region)

Keeps `role="status"` but announces only meaningful changes; unchanged polled values are not announced. All-zero telemetry is reduced/muted when idle. Connection label is distinct from the runner-machines label.

---

## Batch actions (select-all)

`useCardSelection` adds `selectAll(ids)` and, where feasible, `selectRange`. `BatchActionBar` exposes a select-all affordance; interactive controls meet the touch-target floor at ≤640px. Batch **move** still requires the dispatch confirmation.

---

## Column (micro-text)

Pipeline labels render at `xs` (11px), not `2xs` (10px).
