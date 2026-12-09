# Quickstart: Home & App Shell Redesign

**Feature**: `037-home-shell-redesign` | Validation guide (run scenarios that prove the feature end-to-end).

Prerequisites, contracts and data shapes live in [data-model.md](./data-model.md) and [contracts/](./contracts/). Implementation details belong in `tasks.md`.

---

## Prerequisites

- Backend running on `:8000`; frontend dev server on `:5173` (Vite proxies `/api`, `/ws`, `/_mock`).
- Local mock GitHub login enabled (`AGENTIC_MOCK_GITHUB=true` in `backend/.env`) so authentication is one click.
- At least one project with a board, a card, and (for live checks) a runner.

## Automated checks

```bash
# Backend — the new endpoint (Constitution V)
cd backend && pytest tests/test_operations_summary.py -q

# Frontend — component coverage for the new/updated surfaces
cd frontend && npm test

# Types
cd frontend && npm run typecheck
```

- **Expected**: `test_operations_summary.py` green; new Vitest suites for `OperationsStrip`, `LocationBar`, `CommandPalette`, `BatchActionBar`, `HomePage` green; `typecheck` clean.
- **Design rule check**: no new Tailwind; styled-components only; no resting shadows/gradients; type ≤ 20px; monospace for keys/refs.

## Manual validation scenarios

Authenticate first: open `http://localhost:5173/api/v1/auth/github/login` (or click **Entrar com GitHub** on `/login`).

### S1 — Operational strip (US1, FR-001..003)
1. Open any authenticated page.
2. **Expect**: a strip shows running / queued / failed counts and tokens today; the connection indicator carries a text label.
3. Start a card on a board; return to the strip.
4. **Expect**: the running count reflects it within one refresh interval, without a manual reload.
5. Disconnect the backend (or stop it); **expect** the connection label changes and is still readable (not color-only).

### S2 — Real home (US2, FR-004..007)
1. Navigate to `/` with ≥1 project. **Expect**: portfolio + recent activity + primary `Novo projeto`; the last-used project appears as an announced `Continuar em …` action — **no silent redirect**.
2. Delete/deactivate all projects (or use a fresh instance). **Expect**: an activation state with an explanation and a primary action — not an empty box.
3. Make `GET /projects` fail. **Expect**: an error with a working retry.

### S3 — Location & navigation (US3, FR-008..011)
1. Visit a project's board, Discover, Épicos, and Propriedades.
2. **Expect**: a single location indicator (`Projeto › Seção [› Épico]`); the project name appears once in the page chrome.
3. Open `/runner` and `/settings/*`. **Expect**: presented as app-level, not project sections.
4. **Expect**: the top bar groups actions so no single decision point shows more than four options.

### S4 — Board density (US4, FR-012..014)
1. Open a board with zero cards and with several.
2. **Expect**: each column header shows its agent chain + auto-advance inline (no hover); empty columns show an intentional empty message; the header has one clearly primary action.

### S5 — Expert acceleration (US5, FR-015..016)
1. Press Cmd/Ctrl-K anywhere; type part of a project/card/epic name; Enter.
2. **Expect**: navigation to the target.
3. On a board, select 3 cards via keyboard only; choose **run**; **expect** the action applies and its outcome is reported.
4. Choose **move**; **expect** a confirmation that names the agent dispatch before anything runs.

### S6 — Accessibility & resilience (US6, FR-017..023)
1. Keyboard-only: tab the nav; **expect** collapsed/small-screen items reveal their name on focus and expose it to assistive technology.
2. With a screen reader: trigger a live state change; **expect** it is announced.
3. Resize to phone width; **expect** the primary action is in the thumb zone.
4. Begin a card form, navigate away, return; **expect** the draft is restored.
5. Trigger epic archive; **expect** an explicit irreversibility warning.
6. **Expect** a product wordmark/motif in the shell (no generic placeholder mark).

## Failure signals (must not ship)

- Any silent redirect away from `/`.
- Counts shown for projects the caller cannot access.
- Batch **move** applied without the dispatch confirmation.
- Any new resting shadow, gradient, or a filled cobalt container at rest.
- The project name appearing more than once in the primary page chrome.

## Next step

Run `/speckit-tasks` to derive the dependency-ordered task list from this plan.
