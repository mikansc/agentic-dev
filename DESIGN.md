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

<!-- impeccable:design-map -->
Name: Agentic Dev
Colors: primary: blueprint-cobalt #6c8cff; secondary: stream-sky #4fb3d9; tertiary: caution-ochre #e3a940; neutral: void-ink #0a0c10; primary: blueprint-cobalt-wash rgba(108, 140, 255, 0.14) (+8 more in the sidecar)
Fonts: Inter (headline, title, body, label); JetBrains Mono (mono)
Spacing: 1 4px, 2 8px, 3 12px, 4 16px, 5 20px, 6 24px, 8 32px
Radius: sm 6px, md 10px, lg 14px, pill 999px
North Star: "The Spec-Driven Workbench"
Rules:
- The Cobalt Focus Rule. `Blueprint Cobalt` is reserved strictly for the single primary CTA on a surface, links, `:focus-visible` outlines, and active border highlights; resting containers never wear filled accent backgrounds.
- The Semantic Signal Rule. Operational hues (`Stream Sky`, `Verified Mint`, `Caution Ochre`, `Crimson Alert`) encode live system state — execution, queues, connectivity, conflicts, and stream channels — never decorative tags.
- The 20px Ceiling Rule. Page titles cap at `20px` bold (`h1`) and section/modal headers at `15px–16px`, preserving vertical room for boards, diffs, and streams.
- The Monospace Contract Rule. Card keys (`SPEC-7`), git branches, PR refs, `<TextArea>` prompt/PRD editors, inline `<code>`, and `<Terminal>` logs always use `JetBrains Mono` (`10px–13px`).
- (+2 more)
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
Map: frontend/src/styles/ui.ts
Map: frontend/src/components/ui/
Map: frontend/src/components/layout/AppShell.tsx
Map: frontend/src/components/kanban/Card.tsx
Map: frontend/src/components/terminal/Terminal.tsx
Map: frontend/src/components/discover/QuestionCard.tsx
Map: frontend/
Full: .impeccable/design-full.md (read a section when you need its detail)
