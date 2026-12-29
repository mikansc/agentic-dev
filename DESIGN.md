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

<!-- impeccable:design-map -->
Name: Agentic Dev
Colors: primary: blueprint-cobalt #6c8cff; secondary: stream-sky #4fb3d9; tertiary: caution-ochre #e3a940; neutral: void-ink #0a0c10; primary: blueprint-cobalt-wash rgba(108, 140, 255, 0.14); (+16 more in the sidecar)
Fonts: Inter (headline, title, body, label); JetBrains Mono (mono)
Spacing: 1 4px, 2 8px, 3 12px, 4 16px, 5 20px, 6 24px, 8 32px
Radius: sm 6px, md 10px, lg 14px, pill 999px, full 50%
North Star: "The Spec-Driven Workbench"
Rules:
- The Cobalt Focus Rule. `Blueprint Cobalt` is reserved strictly for the single primary CTA on a surface, links, `:focus-visible` outlines, and active border highlights; resting containers never wear filled accent backgrounds.
- The Semantic Signal Rule. Operational hues (`Stream Sky`, `Verified Mint`, `Caution Ochre`, `Crimson Alert`) encode live system state — execution, queues, connectivity, conflicts, and stream channels — never decorative tags.
- The Category Palette Rule. Card-type identity (`Tarefa`, `Épico`, `Bug`, `Estudo`) uses only the four dedicated categorical hues (`card-type-*`); system state never borrows them and category tags never borrow `Blueprint Cobalt` or the telemetry hues.
- The Agent Tag Palette Rule. Agent tags (`Gerenciar tags`, `AgentTagBadge`) use only the eight fixed categorical hues of `theme.colors.agentTag`: `slate` Ardósia `#cbd5e1`, `violet` Violeta `#d8b4fe`, `indigo` Índigo `#c7d2fe`, `teal` Turquesa `#99f6e4`, `pink` Rosa `#f9a8d4`, `fuchsia` Fúcsia `#f5d0fe`, `coral` Coral `#ffb4a2` and `lime` Lima `#d9f99d`, each over a 10% wash with at least 7:1 text contrast. They never reuse `Blueprint Cobalt`, the telemetry hues or the `card-type-*` hues, and the pill is an `Inter` label with a colored dot, never monospaced, so it reads apart from operational badges.
- The 20px Ceiling Rule. Page titles cap at `20px` bold (`h1`) and section/modal headers at `15px–16px`, preserving vertical room for boards, diffs, and streams.
- The Monospace Contract Rule. Card keys (`SPEC-7`), git branches, PR refs, `<TextArea>` prompt/PRD editors, `<InlineCode>`, `<CodeBlock>`, and `<Terminal>` logs always use `JetBrains Mono` (`10px–13px`).
- The Flat-At-Rest Rule. Resting surfaces (`Navbar`, `Sidebar`, `OpsBar`, `Panel`, `Column`, `CardBox`, `Notice`, `EmptyState`, `QuestionCard`) carry zero `box-shadow`; depth comes strictly from the five dark luminance steps and `1px` `Drafting Rule` borders.
- The Structural Overlay Shadow Rule. `Overlay Float` (`0 8px 24px rgba(0, 0, 0, 0.35)`) appears only on transient layers floating above document flow (modals, popovers, tooltips, toasts).
Elevation:
- Overlay Float: 0 8px 24px rgba(0, 0, 0, 0.35)
Don't:
- Don't use Tailwind CSS classes or utility stylesheets anywhere in `frontend/`.
- Don't add `box-shadow`, `backdrop-filter` blur, or decorative gradients to resting panels, columns, cards, or buttons.
- Don't use `Blueprint Cobalt` or semantic telemetry hues as decorative headers or non-status category tags.
- Don't exceed the `20px` `Headline` ceiling or loosen the `4px`-grid workbench density into marketing layouts.
- Don't animate resting surfaces; continuous motion belongs exclusively to active execution indicators.
Map: frontend/src/styles/theme.ts
Map: frontend/src/styles/GlobalStyles.ts
Map: frontend/src/components/ui/
Map: frontend/src/components/layout/AppShell.tsx
Map: frontend/src/components/layout/Navbar.tsx
Map: frontend/src/components/layout/Sidebar.tsx
Map: frontend/src/components/kanban/Card.tsx
Map: frontend/src/components/terminal/Terminal.tsx
Map: frontend/src/components/discover/QuestionCard.tsx
Map: frontend/src/components/usage/UsageChart.tsx
Map: frontend/
Full: .impeccable/design-full.md (read a section when you need its detail)
