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
  card-type-task: "#b8c2d0"
  card-type-task-wash: "rgba(184, 194, 208, 0.14)"
  card-type-epic: "#c4b5fd"
  card-type-epic-wash: "rgba(196, 181, 253, 0.16)"
  card-type-bug: "#f0abfc"
  card-type-bug-wash: "rgba(240, 171, 252, 0.16)"
  card-type-study: "#5eead4"
  card-type-study-wash: "rgba(94, 234, 212, 0.16)"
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
  full: "50%"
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
  badge:
    backgroundColor: "{colors.elevated-card}"
    textColor: "{colors.slate-ash}"
    rounded: "{rounded.pill}"
    padding: "2px 8px"
  card-type-chip:
    backgroundColor: "{colors.card-type-task-wash}"
    textColor: "{colors.card-type-task}"
    rounded: "{rounded.pill}"
    padding: "1px 7px"
  menu-trigger:
    backgroundColor: "{colors.elevated-card}"
    textColor: "{colors.parchment-ice}"
    rounded: "{rounded.sm}"
    padding: "8px 10px"
    height: "36px"
  progress-fill:
    backgroundColor: "{colors.blueprint-cobalt}"
    rounded: "{rounded.pill}"
    height: "6px"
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

The system rejects "AI glow", neon gradients, glassmorphism, resting drop shadows, oversized hero type, and airy marketing whitespace. Styling lives exclusively in React 19 and Styled Components: tokens come from `frontend/src/styles/theme.ts` and `frontend/src/styles/GlobalStyles.ts`, while every UI primitive is exported by the canonical barrel `frontend/src/components/ui/` (17 modules, 21 primitive groups). All UI copy is in direct Brazilian Portuguese (`pt-BR`).

**Key Characteristics:**
- Five-step dark slate luminance ladder (`Void Ink` to `Elevated Card`) framed by `1px` `Drafting Rule` borders.
- Tactile, high-signal controls with compact metrics and crisp `150ms` border-shift feedback.
- Dual-voice typography pairing `Inter` (`11px–20px`) for UI chrome with `JetBrains Mono` (`10px–13px`) for keys, git refs, specs, and logs.
- Strict color semantics: `Blueprint Cobalt` marks focus and primary action; four telemetry hues report live execution, queue, and stream state; four dedicated categorical hues tag card types without borrowing either.
- Flat-at-rest surfaces across the workspace, reserving one structural shadow exclusively for floating overlays.
- Every UI primitive is exported from the canonical barrel `frontend/src/components/ui/`, with no compatibility re-export shims.

## Colors

A dark blueprint palette defined in `frontend/src/styles/theme.ts` where charcoal-slate neutrals prevent fatigue and cobalt, sky, mint, ochre, and crimson accents fire strictly with functional meaning.

### Primary
- **Blueprint Cobalt** (`{colors.blueprint-cobalt}`, `theme.colors.primary`): Primary CTA fill, links, `2px` `:focus-visible` outlines, active/hover `1px` border highlights, and the brand mark tile.
- **Blueprint Cobalt Wash** (`{colors.blueprint-cobalt-wash}`, `theme.colors.primaryMuted`): Translucent tint for `[aria-current='page']` sidebar links, active Kanban drop zones, `Badge`/`QuestionCard` primary chips, `SegmentedControl` active segment, switch-on track, and `::selection`.

### Secondary
- **Stream Sky** (`{colors.stream-sky}`, `theme.colors.info`): Active execution — pulsing `Executando` badge and `system` chunks in `<Terminal>`.
- **Verified Mint** (`{colors.verified-mint}`, `theme.colors.success`): Healthy/completed state — `Concluído`, `Pronto p/ revisão`, completed epics, and `Recomendada` tags.

### Tertiary
- **Caution Ochre** (`{colors.caution-ochre}`, `theme.colors.warning`): Queued or recoverable friction — `Aguardando runner/vaga/clone`, `Cancelado`, and merge-conflict notices.
- **Crimson Alert** (`{colors.crimson-alert}`, `theme.colors.danger`): Faults and destructive actions — `Falhou`, `Runner desconectado`, `<Terminal>` `stderr`, `ErrorText`, `Notice` danger, and `$variant="danger"` buttons.

### Neutral
- **Void Ink** (`{colors.void-ink}`, `theme.colors.terminalBg`): Deepest luminance floor, reserved for the recessed `<Terminal>` and `CodeBlock` viewports.
- **Midnight Drafting** (`{colors.midnight-drafting}`, `theme.colors.bg` / `theme.colors.onPrimary`): Root `<body>` and `SegmentedControl` canvas, sunken fields (`<Input>`, `<TextArea>`), `backdrop` scrim is `rgba(0, 0, 0, 0.55)`.
- **Workbench Panel** (`{colors.workbench-panel}`, `theme.colors.surface`): Structural surface for `<Navbar>`, `<Sidebar>`, `<Panel>`, `<Column>`, `<Modal>`, `<Notice>`, `<EmptyState>`, and `<QuestionCard>`.
- **Elevated Card** (`{colors.elevated-card}`, `theme.colors.surfaceRaised`): Raised interactive plane for default `<Button>`, Kanban `<CardBox>`, `<Badge>` neutral/pills, `<MenuTrigger>`, `<Toast>`/`<Popover>`/`<Tooltip>` surfaces, `<SwitchField>` track, and hover states.
- **Drafting Rule** (`{colors.drafting-rule}`, `theme.colors.border`): `1px solid` hairline dividing panels, headers, columns, cards, fields, buttons, tables, and tabs, plus offline dots.
- **Parchment Ice** (`{colors.parchment-ice}`, `theme.colors.text`): Primary reading ink for headings, body copy, active nav links, tables, and `stdout`.
- **Slate Ash** (`{colors.slate-ash}`, `theme.colors.textMuted`): Secondary ink for `<Label>`, `<th>`, inactive nav links and tabs, ghost buttons, `<Text $tone="muted">`, and git metadata.

### Card Type Categories
- **Task (Tarefa)** (`{colors.card-type-task}` / `{colors.card-type-task-wash}`): Muted periwinkle `#b8c2d0` on a `14%` tint.
- **Epic (Épico)** (`{colors.card-type-epic}` / `{colors.card-type-epic-wash}`): Lilac `#c4b5fd` on a `16%` tint.
- **Bug (Bug)** (`{colors.card-type-bug}` / `{colors.card-type-bug-wash}`): Pink `#f0abfc` on a `16%` tint.
- **Study (Estudo)** (`{colors.card-type-study}` / `{colors.card-type-study-wash}`): Teal `#5eead4` on a `16%` tint.
- These four pairs drive the `CardTypeChip` only (`theme.colors.cardType`). They are deliberately isolated from `Blueprint Cobalt` and the telemetry hues so the light theme can swap just these tokens.

### Chart Series
- **Chart Cobalt Ramp** (`theme.chart.series`): Six tonal steps of `Blueprint Cobalt` (`#6c8cff`, `#b8c6ff`, `#4a5fbd`, `#93a8ff`, `#3a4a8f`, `#d6ddff`) encode stacked chart categories by agent in `<UsageChart>`; **Slate Ash** (`theme.chart.other`) marks `Outros`. Chart categories are data encodings, so the operational hues stay reserved for live state under **The Semantic Signal Rule**.

### Named Rules
**The Cobalt Focus Rule.** `Blueprint Cobalt` is reserved strictly for the single primary CTA on a surface, links, `:focus-visible` outlines, and active border highlights; resting containers never wear filled accent backgrounds.

**The Semantic Signal Rule.** Operational hues (`Stream Sky`, `Verified Mint`, `Caution Ochre`, `Crimson Alert`) encode live system state — execution, queues, connectivity, conflicts, and stream channels — never decorative tags.

**The Category Palette Rule.** Card-type identity (`Tarefa`, `Épico`, `Bug`, `Estudo`) uses only the four dedicated categorical hues (`card-type-*`); system state never borrows them and category tags never borrow `Blueprint Cobalt` or the telemetry hues.

## Typography

**Display Font:** Inter (with `system-ui, -apple-system, 'Segoe UI', sans-serif` fallback)
**Body Font:** Inter (with `system-ui, -apple-system, 'Segoe UI', sans-serif` fallback)
**Label/Mono Font:** JetBrains Mono (with `'SF Mono', Menlo, monospace` fallback)

**Character:** Compact neo-grotesque UI type tuned for dense desktop scanning, paired with a crisp engineering monospace separating identifiers, specs, and logs from chrome.

### Hierarchy
- **Display**: Omitted; `Headline` (`20px`) is the workbench ceiling.
- **Headline** (`700`, `20px`, `1.3`): Top-level `h1` via `PageTitle`/`PageHeader` and Markdown `h1` (`RunnerPage`, `ModelsPage`, `TokensPage`, `UsersPage`, `GlobalSettingsPage`, `LoginPage`).
- **Title** (`600–700`, `15px–16px`, `1.4`): `SectionHeader` `h2` (`16px`) / `h3` (`15px`), modal and settings headers, and the navbar brand (`15px`).
- **Body** (`400`, `14px` root / `13px` dense, `1.5`): Document base (`14px`) and dense `13px` copy via `Text $size="md"` in tables, card titles (`600`), options, dialogs, and toasts. Markdown body reads at `14px`.
- **Label** (`500`, `11px–12px`): `<Label>`, `<Muted>`, `<th>`, `<dt>` at `12px`; `StatusDotBadge`, column counters, and question chips at `11px`.
- **Mono** (`400`, `10px–13px`, `1.5–1.55`): `<TextArea>` editors (`13px`), `<Terminal>`, `<CodeBlock>` and `<InlineCode>` (`12px`), git branch/PR metadata (`11px`), and card keys like `SPEC-7` (`10px`, `0.02em` tracking).

### Named Rules
**The 20px Ceiling Rule.** Page titles cap at `20px` bold (`h1`) and section/modal headers at `15px–16px`, preserving vertical room for boards, diffs, and streams.

**The Monospace Contract Rule.** Card keys (`SPEC-7`), git branches, PR refs, `<TextArea>` prompt/PRD editors, `<InlineCode>`, `<CodeBlock>`, and `<Terminal>` logs always use `JetBrains Mono` (`10px–13px`).

## Layout

Full-viewport grid shell (`html, body, #root { height: 100% }`) in `frontend/src/components/layout/AppShell.tsx`, a three-row grid (`grid-template-rows: auto auto 1fr`):
- **Navbar:** `52px` min-height, `0 16px` padding, symmetric `minmax(0, 1fr) auto minmax(0, 1fr)` grid keeping the `ProjectSwitcher`, `Novo projeto`, runner status, and notes action centered, collapsing to `auto minmax(0, 1fr) auto` below `520px`.
- **Ops bar:** `8px 16px` `Workbench Panel` strip with a bottom `1px` `Drafting Rule` border, pairing the live `<OperationsStrip>` (left) with the templates `IconLink` (right).
- **Body:** `grid-template-columns: auto 1fr` with collapsible `<Sidebar>` (`220px` / `56px`, `150ms ease`) and scrolling `<Main>` (`padding: 20px`, `gap: 16px`).
- **Page container:** `PageContainer` centers content at a `1280px` max width (`margin: 0 auto`) and stacks blocks with `16px` gaps.
- **Spacing:** `theme.space(n)` `4px` base (`4px`–`32px`): `6px–8px` control gaps, `12px` card/column padding, `16px` panel/modal padding, `20px` page padding, `24px` empty-state padding.
- **Kanban & Panes:** `<Board>` scrolls horizontally across `flex: 1 0 220px` columns; Discover/Technical split chat and side cards above `900px`.
- **Breakpoints (`theme.breakpoints`):** `xs 520px` (nav bar), `sm 640px` (forms stack, card checkboxes grow), `md 720px`, `lg 900px` (compact navbar, Discover stack), `xl 1100px` (catalog grid). Helpers `down(bp)` / `up(bp)` emit the media query.

## Elevation & Depth

Depth is stratified and flat at rest across five dark planes: `Void Ink` terminals and `Midnight Drafting` fields recess below `Workbench Panel` containers, while `Elevated Card` buttons and Kanban cards sit one step above behind `1px` `Drafting Rule` borders. One structural shadow separates transient overlays.

### Shadow Vocabulary
- **Overlay Float** (`box-shadow: 0 8px 24px rgba(0, 0, 0, 0.35)`, `theme.shadow`): Reserved exclusively for `<Modal>`/`<Dialog>` (`z-index: 50` over the `rgba(0, 0, 0, 0.55)` backdrop), anchored popovers (`<Popover>`, `ProjectSwitcher`, `UserMenu`, `SelectMenu`), `<Tooltip>` (`z-index: 70`), and `<Toast>` banners (`z-index: 60`).

### Named Rules
**The Flat-At-Rest Rule.** Resting surfaces (`Navbar`, `Sidebar`, `OpsBar`, `Panel`, `Column`, `CardBox`, `Notice`, `EmptyState`, `QuestionCard`) carry zero `box-shadow`; depth comes strictly from the five dark luminance steps and `1px` `Drafting Rule` borders.

**The Structural Overlay Shadow Rule.** `Overlay Float` (`0 8px 24px rgba(0, 0, 0, 0.35)`) appears only on transient layers floating above document flow (modals, popovers, tooltips, toasts).

## Shapes

- **Controls & Cards (`6px`, `radii.sm`):** `<Button>`, `<Input>`, `<TextArea>`, `<Select>`, `<MenuTrigger>`, `<Sidebar>` links, `<CardBox>`, `<Badge>` items in menus, `<Notice>`, `<Tooltip>`, `<TabList>` items, and `<QuestionCard>` options.
- **Containers (`10px`, `radii.md`):** `<Panel>`, Kanban `<Column>`, `<QuestionCard>`, `<InsetCard>`, `<EmptyState>`, and `<Toast>`.
- **Dialogs (`14px`, `radii.lg`):** `<Modal>` / `<Dialog>` shells (`min(440–960px, 100%)`, `max-height: 90vh`).
- **Pills & Circles (`999px` / `50%`):** Capsule `Badge`, `CardTypeChip`, `EpicStatusBadge`, navbar realtime status, column counts; `7px–8px` status dots, `Avatar`, and switch knob use `radii.full`.
- **Borders:** `1px solid` `Drafting Rule` at rest, shifting to `Blueprint Cobalt` on hover/focus (`Crimson Alert` on danger, `Caution Ochre` conflict), with a `2px solid` `Blueprint Cobalt` `:focus-visible` outline (`1px–2px` offset).

## Components

**Tactile, high-signal controls** — firm `1px` contours, compact height, recessed fields, and crisp `0.15s` transitions. Pages compose these primitives from the canonical barrel `frontend/src/components/ui/` instead of redeclaring local styled components.

### Buttons
- **Shape:** Compact rectangle (`6px` radius, `padding: 6px 12px`, `gap: 6px`, `0.5` disabled opacity in `frontend/src/components/ui/button.tsx`); `$size="sm"` shrinks to `4px 8px` / `12px`, `$size="icon"` is a `28×28px` square.
- **Primary:** Solid `Blueprint Cobalt` fill/border with dark ink at `font-weight: 600`.
- **Hover / Focus:** Default and danger shift border (`0.15s`) with zero lift; `:focus-visible` uses a `2px` `Blueprint Cobalt` outline.
- **Default / Ghost / Danger:** Default uses `Elevated Card` + `Drafting Rule` (`Blueprint Cobalt` hover); Ghost is transparent (`Slate Ash` → `Parchment Ice`); Danger uses `Crimson Alert` ink and hover border. `ButtonLink` mirrors `Button`, `IconLink` is a bare icon+text link, `ResetButton` strips native chrome, `CopyButton`/`CopyableCode` add clipboard feedback.

### Badges & Chips
- **StatusDotBadge:** `11px`, `500`, non-domain telemetry badge whose `7px–8px` `currentColor` dot pulses `1.2s ease-in-out infinite` only while `$pulse` is set (neutralized under `prefers-reduced-motion`). Drives `StatusBadge` (`Ocioso`, `Executando`, `Concluído`, `Falhou`, `Aguardando vaga (posição N)`, …).
- **Badge:** `999px` capsule, `sm` `11px` / `md` `12px`. `$variant="subtle"` tints the background (`rgba` tone at `14%`, or `Blueprint Cobalt Wash`/`surfaceRaised`); `$variant="outline"` leaves it transparent with a tonal `1px` contour. `$mono` for keys, `$dot`/`$pulse` for dots, `onRemove` appends an accessible close button. `EpicStatusBadge` maps epic lifecycle onto these tones.
- **CardTypeChip:** `999px` chip, `10px` `600` text on the `card-type-*` tint, carrying `Tarefa`/`Épico`/`Bug`/`Estudo` with the text as the real signal.
- **State:** Static at rest; only active `Executando` runs pulse the dot.

### Cards / Containers
- **Corner Style:** `10px` on `<Panel>`, `<Column>`, `<InsetCard>`, `<EmptyState>`; `6px` on nested `<CardBox>`.
- **Background:** `Workbench Panel` for panels/columns/empty states; `Elevated Card` for cards.
- **Shadow Strategy:** None at rest (**The Flat-At-Rest Rule**); `Overlay Float` on `<Modal>`/`<Popover>`/`<Toast>`.
- **Border:** `1px solid` `Drafting Rule` (`Blueprint Cobalt` on `<CardBox>`/`<InsetCard $interactive>` hover); `<Column>` tints `Blueprint Cobalt Wash` on drag-over; `<EmptyState>` uses a dashed border.
- **Internal Padding:** `16px` (`<Panel>` default, `<Modal>`), `12px` (`<CardBox>`, `<Column>` header, `<Notice>`), `8px` (column list, `<Popover>`).

### Forms & Fields
- **Style:** Recessed `Midnight Drafting` fill (`8px 10px`, `6px` radius, `1px solid` `Drafting Rule`) inside `12px` `Slate Ash` `<Label>` stacks (`gap: 4px`); `<TextArea>` and `$mono` fields use `13px` `JetBrains Mono`. `<Select>` mirrors the field contract; `<SearchInput>` overlays a `14px` search icon and an accessible clear button.
- **Choices:** `CheckboxField`, `RadioField`, and `SwitchField` keep native inputs (`accent-color: primary`); `<SwitchField>` draws a `34×20px` pill track with a `14px` full-circle knob. `ChoiceCard` is a clickable card whose border shifts to `Blueprint Cobalt` (and background to `Blueprint Cobalt Wash` when `$selected`) — never a solid CTA fill.
- **Focus:** Shifts `1px` border to `Blueprint Cobalt`.
- **Error / Disabled:** `ErrorText` (`13px` `Crimson Alert`); `opacity: 0.5` disabled.

### Navigation
- **Navbar & Sidebar:** `52px` `Workbench Panel` top bar (`1px` bottom border) + collapsible `220px`/`56px` `<Sidebar>` (`36px` items, `6px` radius, `16px` icons, `Slate Ash` rest, `Elevated Card` hover, `Blueprint Cobalt Wash` + `Parchment Ice` on `[aria-current='page']`; collapsed items fall back to native tooltips).
- **Tabs:** `TabList` is a `1px` bottom-bordered row; each tab is a `12px` `Slate Ash` label with an inactive `2px` transparent underline that becomes `Blueprint Cobalt` on `[aria-selected='true']`. `RouteTabs` swaps buttons for `<Link>`; both share roving `tabIndex` and arrow/`Home`/`End` navigation.
- **SegmentedControl:** `radius 6px` `Midnight Drafting` track; active segment is `Blueprint Cobalt Wash` + `1px` `Blueprint Cobalt` border — never a solid fill (**The Cobalt Focus Rule**).
- **Menus:** `MenuTrigger` is a `36px` `Elevated Card` button with a chevron; `DropdownMenu`/`SelectMenu` open a `Workbench Panel` `Popover`/`Menu` (`radius 10px`/`6px`, `Overlay Float` shadow, `Blueprint Cobalt Wash` active option, `Check` on the selected value).

### Data Display
- **Table:** `100%` width, `13px`, collapsed borders; `Th` (`12px` `500`, `Slate Ash`, bottom `1px` rule) and `Td` (with `$numeric` tabular figures and `$align`); `SortableTh` adds `aria-sort` and an internal focus-visible button; `PaginationBar` reads `Página X de Y · N itens` with `Anterior`/`Próxima`.
- **DescriptionList:** `<dl>` in `rows` (label/value grid), `grid` (auto-fill `180px`), or `inline` layouts; `<dt>` `12px` muted, `<dd>` primary ink.
- **EmptyState / LoadingState:** dashed `10px` `Workbench Panel` block with `15px` bold title and muted `13px` description; loading announces `role="status"` (`Carregando…`).
- **ProgressBar:** `6px` `999px` track (`Elevated Card`) with a `Blueprint Cobalt` fill and full ARIA range.
- **Avatar / CodeBlock / Disclosure:** `50%` avatars (`24/32/40px`, `UserRound` fallback), `Void Ink` `<pre>` code blocks (`12px` mono, optional `$maxHeight`/`$wrap`), and native `<details>` disclosures at `12px`/`13px`.

### Feedback
- **Notice:** Inline tinted banner (`10%` tone tint, `1px` tone border, or `$dashed`), `13px`, optional icon, right-aligned action and dismiss; `role="alert"` for `danger`, `role="status"` otherwise.
- **Toast:** Fixed bottom-right `Elevated Card` card (`10px` radius, `Overlay Float`, `z-index: 60`), `role="status"`, with a `Blueprint Cobalt` action link and ghost close; persistent until dismissed (feature D7).
- **Tooltip:** Portal-rendered `Elevated Card` bubble (`6px` radius, `Overlay Float`, `z-index: 70`, `12px`, `max-width: 280px`) shown on hover/focus, closed with `Esc`, viewport-aware.

### Markdown
- **Markdown:** `14px`/`1.55` GFM renderer (tables, task lists) with theme headings (`h1` `20px` down to `h4` `14px`), `Blueprint Cobalt` links, muted `3px` `Drafting Rule` blockquotes, `Elevated Card` inline code, and `Void Ink` code blocks. Raw HTML is never rendered.

### Signature Components
- **Reactive Kanban Task Card (`frontend/src/components/kanban/Card.tsx`):** Draggable `Elevated Card` (`12px` padding, `opacity: 0.4` dragging, `Blueprint Cobalt` hover) with a `TopLine` pairing the `10px` mono key (`SPEC-7`) and the `CardTypeChip`, a `13px` bold title, epic `Package` tooltip, ghost move button, `StatusBadge`, `11px` mono branch/PR rows, and 2-line conflict (`Caution Ochre`)/error (`Crimson Alert`) notices.
- **Live Agent Terminal (`frontend/src/components/terminal/Terminal.tsx`):** Sticky-bottom `Void Ink` `<pre>` (`220px`–`50vh`, `12px` `JetBrains Mono`, `6px` radius) coloring `stdout` (`Parchment Ice`), `system` (`Stream Sky`), and `stderr` (`Crimson Alert`).
- **Structured Grilling Question Card (`frontend/src/components/discover/QuestionCard.tsx`):** `Workbench Panel` form (`10px` radius, `12px` padding) with a `Blueprint Cobalt Wash` `primary` header badge, `14px` bold prompt, `RadioField`/`CheckboxField` options whose chosen border is `1px` `Blueprint Cobalt`, a `Verified Mint` `Recomendada` badge, and an `Outro` input; answered state lists choices with bullets.
- **Usage Bar Chart (`frontend/src/components/usage/UsageChart.tsx`):** Recharts stacked bars (`280px` tall) over a `Panel`, colored by `theme.chart.series` (agents) and `theme.chart.other` (`Outros`), with themed grid, axes, `Legend`, and an `Overlay Float` tooltip; metric toggled by a `SegmentedControl`.

## Do's and Don'ts

### Do:
- **Do** author all styles via Styled Components consuming `frontend/src/styles/theme.ts` tokens.
- **Do** recess `<Input>`, `<TextArea>`, and `<Select>` (`Midnight Drafting`) inside `Workbench Panel` containers and raise interactive cards/buttons (`Elevated Card`) above them.
- **Do** use `JetBrains Mono` (`10px–13px`) for card keys, git branches, PR refs, prompt/Markdown editors, inline code, and terminal logs.
- **Do** signal hover, focus, and active states via `1px` `Blueprint Cobalt` borders and `Blueprint Cobalt Wash` tints while honoring `prefers-reduced-motion: reduce`.
- **Do** tag card types only with the `card-type-*` categorical hues, and report system state only with the telemetry hues.
- **Do** write all UI labels, statuses, tooltips, empty states, and errors in direct, technical `pt-BR`.
- **Do** import primitives from the canonical barrel `frontend/src/components/ui/`.

### Don't:
- **Don't** use Tailwind CSS classes or utility stylesheets anywhere in `frontend/`.
- **Don't** add `box-shadow`, `backdrop-filter` blur, or decorative gradients to resting panels, columns, cards, or buttons.
- **Don't** use `Blueprint Cobalt` or semantic telemetry hues as decorative headers or non-status category tags.
- **Don't** exceed the `20px` `Headline` ceiling or loosen the `4px`-grid workbench density into marketing layouts.
- **Don't** animate resting surfaces; continuous motion belongs exclusively to active execution indicators.
