# Quickstart: Home & Shell Refinement

**Feature**: `038-home-shell-refine` | Validation guide (run scenarios that prove the feature end-to-end).

Prerequisites, contracts and data shapes live in [data-model.md](./data-model.md) and [contracts/](./contracts/). Implementation details belong in `tasks.md`.

---

## Prerequisites

- Backend on `:8000`, frontend dev server on `:5173` (Vite proxies `/api`, `/ws`, `/_mock`).
- Local mock GitHub login enabled (`AGENTIC_MOCK_GITHUB=true` in `backend/.env`).
- At least two projects with boards and a card, plus (for live checks) a runner.

## Automated checks

```bash
# Backend — the extended summary (Constitution V)
cd backend && pytest tests/test_operations_summary.py -q

# Frontend — components and interaction
cd frontend && npm test
cd frontend && npm run typecheck
```

- **Expected**: the summary test covers `projects[]` + the sum invariant + scoping; new/updated Vitest suites for `HomePage`, `ProjectCard`/`ProjectStatusChip`, `CommandPalette`, `SelectMenu`, `StatusBadge`, `BatchActionBar`, `OperationsStrip` are green; typecheck clean.
- **Design-rule check**: no Tailwind; styled-components only; no resting shadows/gradients; type ≤ 20px; no English user-facing strings.

## Manual validation scenarios

Authenticate first: open `http://localhost:5173/api/v1/auth/github/login` (or click **Entrar com GitHub** on `/login`).

### S1 — Lean home (US1)
1. Open `/`.
2. **Expect**: instance telemetry appears **once** (the shell ops bar) — no second panel on the page.
3. **Expect**: exactly one primary create/open action.
4. **Expect**: each project card shows a compact live status (running / queued / failed); the connection state is present (or absent) consistently with the board.

### S2 — Palette commands (US2)
1. Press Cmd/Ctrl-K; type a project name; Enter → navigates.
2. Reopen; run "Novo projeto" → the project form opens.
3. On a board, select 2+ cards, reopen the palette.
4. **Expect**: "Executar seleção" / "Cancelar seleção" / "Mover seleção" appear; running one performs the action (move still asks for the dispatch confirmation).
5. Tab inside the palette → **expect** focus stays inside; the active option is announced by a screen reader.

### S3 — Navigation & identity (US3)
1. Open a board. **Expect**: the project name appears **once** in the primary chrome; the board selector shows the board name only, with "padrão" as a separate marker.
2. Operate the board selector, epic filter, and project switcher by keyboard and pointer. **Expect** identical behavior (one pattern).
3. **Expect**: the connection indicator ("Ao vivo") and the runner indicator ("Seus runners: …") are distinguishable by label.

### S4 — Design-rule & language (US4)
1. On the home, **expect** the recency marker to be neutral (no cobalt category tag).
2. On a resting card, **expect** the status label in pt-BR ("Ocioso", not "Idle").
3. Leave the app open one minute; **expect** the live region does not re-announce unchanged values.
4. On a board, **expect** column pipeline labels not below the readable floor.

### S5 — Density & ergonomics (US5)
1. With zero activity, **expect** all-zero telemetry muting/hiding and non-actionable helper text demoted.
2. At phone width, **expect** interactive controls meet the touch-target floor.
3. In batch mode, **expect** a select-all affordance (and shift-range where feasible).

### S6 — Composition (US6)
1. **Expect** the home composed from the shared UI primitives, and touched files importing the canonical UI library.

## Failure signals (must not ship)

- Instance telemetry rendered twice on the home.
- Two primary create actions on the home.
- A home project card with no live status.
- Cmd/Ctrl-K that still only navigates, or that lets Tab escape behind the overlay.
- Any English user-facing string; any cobalt category tag.
- A batch move without its dispatch confirmation.

## Next step

Run `/speckit-tasks` to derive the dependency-ordered task list from this plan.
