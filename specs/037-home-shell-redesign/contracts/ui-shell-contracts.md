# Contract: UI surfaces and components

**Feature**: `037-home-shell-redesign` | These are application-level contracts (props/behavior/accessibility), not a wire protocol.

---

## HomePage

**Route**: index (`/`) of the authenticated shell.

**Reads**: `api.listProjects`, `useRecentProjects`, `useOperationsSummary` (instance-wide).

**Renders**:
1. `OperationsStrip` (full variant).
2. Project portfolio — one `ProjectCard` per accessible project; recents first; a primary `Novo projeto` action.
3. `RecentActivity` — from `OperationsSummary.recent`; each item links via `projectPath`.
4. Announced "continue" affordance for the last-used project (`Continuar em <projeto>`), never a silent redirect.

**States**: loading (skeleton/`LoadingState`), empty (activation state with explanation + primary action), error (`Notice` + retry).

**Accessibility**: exactly one page `h1`; the portfolio is a list; the recent-activity region is `role="status"` only if it updates live, otherwise a plain list.

---

## OperationsStrip

**Props**: `{ variant?: 'bar' | 'panel'; projectId?: string }`.

**Content**: `counts.running`, `counts.queued`, `counts.failed`, `tokens_today.total` (+ cost), and a connection indicator (`connected` from shell status). Each count is a labeled figure with its value.

**Behavior**: refreshes on the `useOperationsSummary` interval; updates without navigation.

**Accessibility**: the numeric group is a `role="status"` (polite) region so changes are announced; every indicator has a text label at all breakpoints — no color-only state; tones use `StatusDotBadge`/`Badge` semantic tones (`info`, `warning`, `danger`, `success`, `neutral`).

**Design system**: no resting shadows/gradients; cobalt never fills a resting container — the strip is a surface panel with semantic dots only.

---

## LocationBar

**Props**: `{ project: Project; section: Section; epic?: { id: string; title: string } }`.

**Renders**: `Projeto › Seção [› Épico]`; the project segment links to the project's default section; the current segment is non-interactive and marked `aria-current="page"`. Rendered **once** per project page, replacing the raw `h1` in `ProjectLayout`. The project name MUST NOT be repeated in the page chrome elsewhere.

**Accessibility**: `nav` with an ordered list; the current node carries `aria-current`.

---

## CommandPalette

**Trigger**: global `keydown` — Cmd/Ctrl-K opens; Escape closes; focus returns to the trigger/invoker.

**Index**: projects (`api.listProjects`), the current project's cards, epics (`queryKeys.epics`), and static navigation (`routes/paths.ts`). Filtering is case/diacritic-insensitive (reuse `normalize`).

**Behavior**: arrow/Home/End navigation and Enter-to-navigate; mounted at the shell so it is available on every page. Accelerators: `/` focuses search where a field exists; `n` opens new-card on the board; `g`+section jumps. All accelerators are inert while a text field/contenteditable has focus.

**Accessibility**: `role="dialog"` with a combobox/listbox, focus trapped while open, restored on close. Reuses `Popover`/`DropdownMenu` focus management.

---

## BatchActionBar (board)

**Props**: `{ selection: CardSelection; onMove(targetColumnId); onRun(); onCancel(); onClear() }`.

**Behavior**:
- Offers **move**, **run**, **cancel** for the selected cards.
- **Move requires a confirmation that names the agent dispatch** (Constitution II) and preserves the target column's `auto_advance`.
- Reports the outcome (success/failure counts) via the existing `Toast`/`Notice` mechanisms.

**Accessibility**: the bar appears as a `role="toolbar"`; selection count is announced; each action is keyboard-reachable.

---

## Column (header change)

Each column header shows, inline and without hover: the column's assigned agent chain and whether it auto-advances, plus the card count. Empty columns render an intentional empty message (not a blank void). Existing drag-and-drop (`@dnd-kit`) is unchanged.

---

## Form drafts

`CardFormDialog` and `ProjectForm` persist in-progress input via a namespaced `localStorage` key following `services/preferences.ts`; a draft is restored on reopen and cleared on successful submit or explicit discard. Restored drafts are announced to assistive technology via the form's existing status region.
