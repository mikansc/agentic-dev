---
name: Agentic Dev
description: Self-hosted spec-driven engineering control plane for orchestrating local CLI coding agents, technical epics, and reactive Kanban boards.
colors:
  blueprint-cobalt: "#6c8cff"
  blueprint-cobalt-wash: "rgba(108, 140, 255, 0.14)"
  stream-sky: "#4fb3d9"
  verified-mint: "#3fbf7f"
  caution-ochre: "#e3a940"
  crimson-alert: "#ef5f5f"
  void-ink: "#0a0c10"
  midnight-drafting: "#0d1015"
  workbench-panel: "#151a21"
  elevated-card: "#1c222b"
  drafting-rule: "#272f3a"
  parchment-ice: "#e6e9ef"
  slate-ash: "#8b95a5"
typography:
  headline:
    fontFamily: "'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif"
    fontSize: "20px"
    fontWeight: 700
    lineHeight: 1.3
  title:
    fontFamily: "'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif"
    fontSize: "16px"
    fontWeight: 600
    lineHeight: 1.4
  body:
    fontFamily: "'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.5
  label:
    fontFamily: "'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif"
    fontSize: "12px"
    fontWeight: 500
    lineHeight: 1.4
  mono:
    fontFamily: "'JetBrains Mono', 'SF Mono', Menlo, monospace"
    fontSize: "12px"
    fontWeight: 400
    lineHeight: 1.55
rounded:
  sm: "6px"
  md: "10px"
  lg: "14px"
  pill: "999px"
spacing:
  "1": "4px"
  "2": "8px"
  "3": "12px"
  "4": "16px"
  "5": "20px"
  "6": "24px"
  "8": "32px"
components:
  button-default:
    backgroundColor: "{colors.elevated-card}"
    textColor: "{colors.parchment-ice}"
    rounded: "{rounded.sm}"
    padding: "6px 12px"
  button-primary:
    backgroundColor: "{colors.blueprint-cobalt}"
    textColor: "{colors.midnight-drafting}"
    rounded: "{rounded.sm}"
    padding: "6px 12px"
  button-ghost:
    backgroundColor: "transparent"
    textColor: "{colors.slate-ash}"
    rounded: "{rounded.sm}"
    padding: "6px 12px"
  button-ghost-hover:
    backgroundColor: "transparent"
    textColor: "{colors.parchment-ice}"
  button-danger:
    backgroundColor: "{colors.elevated-card}"
    textColor: "{colors.crimson-alert}"
    rounded: "{rounded.sm}"
    padding: "6px 12px"
  input-field:
    backgroundColor: "{colors.midnight-drafting}"
    textColor: "{colors.parchment-ice}"
    rounded: "{rounded.sm}"
    padding: "8px 10px"
  panel:
    backgroundColor: "{colors.workbench-panel}"
    textColor: "{colors.parchment-ice}"
    rounded: "{rounded.md}"
    padding: "16px"
  kanban-card:
    backgroundColor: "{colors.elevated-card}"
    textColor: "{colors.parchment-ice}"
    rounded: "{rounded.sm}"
    padding: "12px"
  sidebar-item:
    backgroundColor: "transparent"
    textColor: "{colors.slate-ash}"
    rounded: "{rounded.sm}"
    padding: "0 11px"
    height: "36px"
  sidebar-item-active:
    backgroundColor: "{colors.blueprint-cobalt-wash}"
    textColor: "{colors.parchment-ice}"
    rounded: "{rounded.sm}"
    padding: "0 11px"
    height: "36px"
  terminal-screen:
    backgroundColor: "{colors.void-ink}"
    textColor: "{colors.parchment-ice}"
    typography: "{typography.mono}"
    rounded: "{rounded.sm}"
    padding: "12px"
---

# Design System: Agentic Dev

## Overview

**Creative North Star: "The Spec-Driven Workbench"**

Agentic Dev behaves like a nocturnal drafting bench for software engineers orchestrating GitHub repositories, numbered PRDs, versioned ADRs, reactive Kanban boards, and live CLI agent streams. Its posture is technical, dense, calm, and instrumental: cool dark-slate planes step predictably in luminance, `1px` borders divide space with blueprint clarity, and color stays quiet until focus or live runner telemetry demands attention.

The system rejects "AI glow", neon gradients, glassmorphism, resting drop shadows, oversized hero type, and airy marketing whitespace. Styling lives exclusively in React 19 and Styled Components: tokens come from `frontend/src/styles/theme.ts` and `frontend/src/styles/GlobalStyles.ts`, while every UI primitive is exported by the canonical barrel `frontend/src/components/ui/`. All UI copy is in direct Brazilian Portuguese (`pt-BR`).

**Key Characteristics:**
- Five-step dark slate luminance ladder (`Void Ink` to `Elevated Card`) framed by `1px` `Drafting Rule` borders.
- Tactile, high-signal controls with compact metrics and crisp `150ms` border-shift feedback.
- Dual-voice typography pairing `Inter` (`12px–20px`) for UI chrome with `JetBrains Mono` (`10px–13px`) for keys, git refs, specs, and logs.
- Strict color semantics: `Blueprint Cobalt` marks focus and primary action; four telemetry hues report live execution, queue, and stream state.
- Flat-at-rest surfaces across the workspace, reserving one structural shadow exclusively for floating overlays.
- Every UI primitive is exported from the canonical barrel `frontend/src/components/ui/`, with no compatibility re-export shims.

## Colors

A dark blueprint palette defined in `frontend/src/styles/theme.ts` where charcoal-slate neutrals prevent fatigue and cobalt, sky, mint, ochre, and crimson accents fire strictly with functional meaning.

### Primary
- **Blueprint Cobalt** (`{colors.blueprint-cobalt}`): Primary CTA fill, links, `2px` `:focus-visible` outlines, and active/hover `1px` border highlights.
- **Blueprint Cobalt Wash** (`{colors.blueprint-cobalt-wash}`): Translucent tint for `[aria-current='page']` sidebar links, active Kanban drop zones, `QuestionCard` chips, in-progress epic pills, and `::selection`.

### Secondary
- **Stream Sky** (`{colors.stream-sky}`): Active execution — pulsing `Executando` badge and `[system]` chunks in `<Terminal>`.
- **Verified Mint** (`{colors.verified-mint}`): Healthy/completed state — `Concluído`, `Pronto p/ revisão`, completed epics, `Tempo real` pill, and `Recomendada` tags.

### Tertiary
- **Caution Ochre** (`{colors.caution-ochre}`): Queued or recoverable friction — `Aguardando runner/vaga/clone`, `Cancelado`, and merge-conflict notices.
- **Crimson Alert** (`{colors.crimson-alert}`): Faults and destructive actions — `Falhou`, `Runner desconectado`, `<Terminal>` `stderr`, `ErrorText`, and `$variant="danger"` buttons.

### Neutral
- **Void Ink** (`{colors.void-ink}`): Deepest luminance floor, reserved for the recessed `<Terminal>` viewport.
- **Midnight Drafting** (`{colors.midnight-drafting}`): Root `<body>` canvas and sunken fields (`<Input>`, `<TextArea>`).
- **Workbench Panel** (`{colors.workbench-panel}`): Structural surface for `<Navbar>`, `<Sidebar>`, `<Panel>`, `<Column>`, `<Modal>`, and `<QuestionCard>`.
- **Elevated Card** (`{colors.elevated-card}`): Raised interactive plane for default `<Button>`, Kanban `<CardBox>`, pills, `<Toast>`, and hover states.
- **Drafting Rule** (`{colors.drafting-rule}`): `1px solid` hairline dividing panels, headers, columns, cards, fields, and buttons, plus offline dots.
- **Parchment Ice** (`{colors.parchment-ice}`): Primary reading ink for headings, body copy, active nav links, tables, and `stdout`.
- **Slate Ash** (`{colors.slate-ash}`): Secondary ink for `<Label>`, `<th>`, inactive nav links, ghost buttons, `Idle` badges, and git metadata.

### Chart Series
- **Chart Cobalt Ramp** (`theme.chart.series`): Six tonal steps of `Blueprint Cobalt` (`#6c8cff`, `#b8c6ff`, `#4a5fbd`, `#93a8ff`, `#3a4a8f`, `#d6ddff`) encode stacked chart categories by agent; **Slate Ash** (`theme.chart.other`) marks `Outros`. Chart categories are data encodings, so the operational hues stay reserved for live state under **The Semantic Signal Rule**.

### Named Rules
**The Cobalt Focus Rule.** `Blueprint Cobalt` is reserved strictly for the single primary CTA on a surface, links, `:focus-visible` outlines, and active border highlights; resting containers never wear filled accent backgrounds.

**The Semantic Signal Rule.** Operational hues (`Stream Sky`, `Verified Mint`, `Caution Ochre`, `Crimson Alert`) encode live system state — execution, queues, connectivity, conflicts, and stream channels — never decorative tags.

## Typography

**Display Font:** Inter (with `system-ui, -apple-system, 'Segoe UI', sans-serif` fallback)
**Body Font:** Inter (with `system-ui, -apple-system, 'Segoe UI', sans-serif` fallback)
**Label/Mono Font:** JetBrains Mono (with `'SF Mono', Menlo, monospace` fallback)

**Character:** Compact neo-grotesque UI type tuned for dense desktop scanning, paired with a crisp engineering monospace separating identifiers, specs, and logs from chrome.

### Hierarchy
- **Display**: Omitted; `Headline` (`20px`) is the workbench ceiling.
- **Headline** (`700`, `20px`, `1.3`): Top-level `h1` page titles (`RunnerPage`, `ModelsPage`, `TokensPage`, `UsersPage`, `GlobalSettingsPage`, `LoginPage`).
- **Title** (`600–700`, `15px–16px`, `1.4`): Modal headers and settings `h2` sections (`16px`); navbar brand and technical subheadings (`15px`).
- **Body** (`400`, `14px` root / `13px` dense, `1.5`): Document base (`14px`) and dense `13px` copy in tables, card titles (`600`), options, dialogs, and toasts.
- **Label** (`500`, `11px–12px`): `<Label>`, `<Muted>`, and `<th>` at `12px`; `StatusBadge`, column counters, and question chips at `11px`.
- **Mono** (`400`, `10px–13px`, `1.5–1.55`): `<TextArea>` editors (`13px`), `<Terminal>` and `<code>` (`12px`), git branch/PR metadata (`11px`), and card keys like `SPEC-7` (`10px`, `0.02em` tracking).

### Named Rules
**The 20px Ceiling Rule.** Page titles cap at `20px` bold (`h1`) and section/modal headers at `15px–16px`, preserving vertical room for boards, diffs, and streams.

**The Monospace Contract Rule.** Card keys (`SPEC-7`), git branches, PR refs, `<TextArea>` prompt/PRD editors, inline `<code>`, and `<Terminal>` logs always use `JetBrains Mono` (`10px–13px`).

## Layout

Full-viewport grid shell (`html, body, #root { height: 100% }`) in `frontend/src/components/layout/AppShell.tsx`:
- **Navbar:** `52px` min-height, `0 16px` padding, symmetric `minmax(0, 1fr) auto minmax(0, 1fr)` grid keeping the `180px` project switcher, `Novo projeto`, and runner status centered.
- **Body:** `grid-template-columns: auto 1fr` with collapsible `<Sidebar>` (`220px` / `56px`, `150ms ease`) and scrolling `<Main>` (`padding: 20px`, `gap: 16px`).
- **Spacing:** `theme.space(n)` `4px` base (`4px`–`32px`): `6px–8px` control gaps, `12px` card/column padding, `16px` panel/modal padding, `20px` page padding.
- **Kanban & Panes:** `<Board>` scrolls horizontally (`gap: 12px`, `min-height: 60vh`) across `flex: 1 0 220px` columns; Discover/Technical split chat and side cards above `900px`.
- **Breakpoints:** `1100px` (catalog), `900px` (compact navbar & Discover stack), `760px` (tables), `640px` (`1fr` forms), `520px` (narrow navbar), `@media print` (`EpicReport`).

## Elevation & Depth

Depth is stratified and flat at rest across five dark planes: `Void Ink` terminals and `Midnight Drafting` fields recess below `Workbench Panel` containers, while `Elevated Card` buttons and Kanban cards sit one step above behind `1px` `Drafting Rule` borders. One structural shadow separates transient overlays.

### Shadow Vocabulary
- **Overlay Float** (`box-shadow: 0 8px 24px rgba(0, 0, 0, 0.35)`): Reserved exclusively for `<Modal>` dialogs (`z-index: 50` over `rgba(0, 0, 0, 0.55)` backdrop), dropdown menus (`ProjectSwitcher`, `UserMenu`, `LabelsDropdown`, `EpicFilterSelect`), and `<Toast>` banners (`z-index: 60`).

### Named Rules
**The Flat-At-Rest Rule.** Resting surfaces (`Navbar`, `Sidebar`, `Panel`, `Column`, `CardBox`, `QuestionCard`) carry zero `box-shadow`; depth comes strictly from the five dark luminance steps and `1px` `Drafting Rule` borders.

**The Structural Overlay Shadow Rule.** `Overlay Float` (`0 8px 24px rgba(0, 0, 0, 0.35)`) appears only on transient layers floating above document flow (modals, dropdowns, toasts).

## Shapes

- **Controls & Cards (`6px`):** `<Button>`, `<Input>`, `<TextArea>`, `<Sidebar>` links, `<CardBox>`, `<Terminal>`, and `<QuestionCard>` options.
- **Containers (`10px`):** `<Panel>`, Kanban `<Column>`, `<QuestionCard>`, and `<Toast>`.
- **Dialogs (`14px`):** `<Modal>` shells (`min(960px, 100%)`, `max-height: 90vh`).
- **Pills & Dots (`999px` / `50%`):** Capsule pills for `EpicStatusBadge`, `Navbar` realtime status, column counts, and chips; `7px–8px` status dots.
- **Borders:** `1px solid` `Drafting Rule` at rest, shifting to `Blueprint Cobalt` on hover/focus (`Crimson Alert` on danger), plus a `2px solid` `Blueprint Cobalt` `:focus-visible` outline (`2px` offset).

## Components

**Tactile, high-signal controls** — firm `1px` contours, compact height, recessed fields, and crisp `0.15s` transitions. Pages and domains compose these primitives from the canonical barrel `frontend/src/components/ui/` instead of redeclaring local styled components.

### Buttons
- **Shape:** Compact rectangle (`6px` radius, `padding: 6px 12px`, `gap: 6px`, `0.5` disabled opacity in `frontend/src/components/ui/button.tsx`).
- **Primary:** Solid `Blueprint Cobalt` fill/border with dark ink at `font-weight: 600`.
- **Hover / Focus:** Default and danger shift border (`0.15s`) with zero lift; `:focus-visible` uses a `2px` `Blueprint Cobalt` outline.
- **Default / Ghost / Danger:** Default uses `Elevated Card` + `Drafting Rule` (`Blueprint Cobalt` hover); Ghost is transparent (`Slate Ash` → `Parchment Ice`); Danger uses `Crimson Alert` ink and hover border.

### Chips
- **Style:** Dot-led `StatusBadge` (`11px`, `500`, `7px` `currentColor` dot) for card runs; `999px` pills for `EpicStatusBadge` (`12px`, `1px` border, `Blueprint Cobalt Wash` in progress), `Navbar` status, and `QuestionCard` chips.
- **State:** Static at rest; only active `Executando` runs pulse the dot (`1.2s ease-in-out infinite`).

### Cards / Containers
- **Corner Style:** `10px` on `<Panel>` and `<Column>`; `6px` on nested `<CardBox>`.
- **Background:** `Workbench Panel` for panels/columns; `Elevated Card` for cards.
- **Shadow Strategy:** None at rest (**The Flat-At-Rest Rule**); `Overlay Float` on `<Modal>`.
- **Border:** `1px solid` `Drafting Rule` (`Blueprint Cobalt` on `<CardBox>` hover); `<Column>` tints `Blueprint Cobalt Wash` on drag-over.
- **Internal Padding:** `16px` (`<Panel>`, `<Modal>`), `12px` (`<CardBox>`, `<Column>` header), `8px` (column list).

### Inputs / Fields
- **Style:** Recessed `Midnight Drafting` fill (`8px 10px`, `6px` radius, `1px solid` `Drafting Rule`) inside `12px` `Slate Ash` `<Label>` stacks (`gap: 4px`); `<TextArea>` uses `13px` `JetBrains Mono`.
- **Focus:** Shifts `1px` border to `Blueprint Cobalt`.
- **Error / Disabled:** `ErrorText` (`13px` `Crimson Alert`); `opacity: 0.5` disabled.

### Navigation
- **Navbar & Sidebar:** `52px` `Workbench Panel` top bar (`1px` bottom border) + collapsible `220px`/`56px` `<Sidebar>` (`36px` items, `6px` radius, `16px` Lucide icons, `Slate Ash` rest, `Elevated Card` hover, `Blueprint Cobalt Wash` + `Parchment Ice` on `[aria-current='page']`).

### Signature Components
- **Reactive Kanban Task Card (`frontend/src/components/kanban/Card.tsx`):** Draggable `Elevated Card` (`12px` padding, `opacity: 0.4` dragging) with `10px` mono key (`SPEC-7`), `13px` bold title, epic icon, ghost move button, `StatusBadge`, `11px` mono branch/PR rows, and 2-line conflict/error notices.
- **Live Agent Terminal (`frontend/src/components/terminal/Terminal.tsx`):** Sticky-bottom `Void Ink` `<pre>` (`220px`–`50vh`, `12px` `JetBrains Mono`, `6px` radius) coloring `stdout` (`Parchment Ice`), `system` (`Stream Sky`), and `stderr` (`Crimson Alert`).
- **Structured Grilling Question Card (`frontend/src/components/discover/QuestionCard.tsx`):** `Workbench Panel` form (`10px` radius, `12px` padding) with `Blueprint Cobalt Wash` chip, `14px` bold prompt, `6px` options with `1px` `Blueprint Cobalt` chosen border, `Verified Mint` `Recomendada` tag, and `Outro` input.

## Do's and Don'ts

### Do:
- **Do** author all styles via Styled Components consuming `frontend/src/styles/theme.ts` tokens.
- **Do** recess `<Input>` and `<TextArea>` (`Midnight Drafting`) inside `Workbench Panel` containers and raise interactive cards/buttons (`Elevated Card`) above them.
- **Do** use `JetBrains Mono` (`10px–13px`) for card keys, git branches, PR refs, prompt/Markdown editors, inline code, and terminal logs.
- **Do** signal hover, focus, and active states via `1px` `Blueprint Cobalt` borders and `Blueprint Cobalt Wash` tints while honoring `prefers-reduced-motion: reduce`.
- **Do** write all UI labels, statuses, tooltips, empty states, and errors in direct, technical `pt-BR`.

### Don't:
- **Don't** use Tailwind CSS classes or utility stylesheets anywhere in `frontend/`.
- **Don't** add `box-shadow`, `backdrop-filter` blur, or decorative gradients to resting panels, columns, cards, or buttons.
- **Don't** use `Blueprint Cobalt` or semantic telemetry hues as decorative headers or non-status category tags.
- **Don't** exceed the `20px` `Headline` ceiling or loosen the `4px`-grid workbench density into marketing layouts.
- **Don't** animate resting surfaces; continuous motion belongs exclusively to active execution indicators.
