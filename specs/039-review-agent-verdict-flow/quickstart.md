# Quickstart: Validating the verdict signal and the review flow

Prerequisites: backend, runner (v14) and MCP server running locally; project `Agentic Dev`; a card with an open PR. Use `rtk`-wrapped commands.

## 1. Automated checks

```bash
cd runner     && uv run pytest && uv run mypy agentic_runner
cd backend    && uv run pytest && uv run mypy app
cd mcp-server && uv run pytest && uv run mypy agentic_mcp tests
```

Expected: all green, including `test_verdict.py`, `test_executor_verdict.py`, `test_migration_0039.py`, `test_agent_verdict_dispatch.py` and the MCP contract assertions. The `verdict_cases.json` fixtures in `runner/tests/fixtures/` and `backend/tests/fixtures/` are identical.

## 2. Verdict stops the flow (any column)

1. Create a throwaway agent whose prompt says: end the answer with `<agent_status>{"status":"error","reason":"teste de trava"}</agent_status>`.
2. Put it first in a column with `auto_advance=true`, followed by a second agent; run a card through it.
3. Expected: the card is `failed` in that column, `last_error` is `teste de trava`, the second run is `skipped`, the card did not advance.
4. `list_card_runs`: run 0 has `outcome="error"` and `outcome_reason="teste de trava"`, run 1 has `status="skipped"` and `outcome=null`.
5. `retry_card` re-runs the chain from the start.
6. Repeat with an agent that omits the block: normal behavior, `outcome="success"`.

## 3. Precedence over handoff

In a column with `handoff_produces=true`, make the last agent end with an error verdict and no `<handoff>`: the card fails with the verdict reason, not "Invalid handoff".

## 4. Provision the review flow (no code)

Use the MCP with the prompts from [contracts/review-agents.md](./contracts/review-agents.md):

1. `create_agent` x3 (`is_global=true`, `can_write=true`, model `ef315a1b-24ff-48ab-a558-4017d31fcfc8`).
2. `set_pipeline` on board `AD`, column `review`: PR writer, Mapeador, Corretor, Juiz (`chain_previous=true` for the last three).
3. `get_pipeline` and confirm the four steps in order.

### Provisioned agents (2026-12-16)

| Agent | id |
|---|---|
| `[downstream][OR] Review - Mapeador` | `f3f4bf8b-d366-4c9c-9b92-00bf62d48433` |
| `[downstream][OR] Review - Corretor` | `66484a73-dd27-4336-aa74-6df8e8fa7464` |
| `[downstream][OR] Review - Juiz` | `e48913fc-c992-4f6c-95b9-03e444eeec8a` |

Pipeline of board `AD` (`ffd98011-0b06-44dc-a819-071ae21b2913`), column `review`:
PR writer (`3708ed68-867b-435e-b55a-a9cf093672b4`, kept) → Mapeador → Corretor → Juiz, each of the
last three with `chain_previous=true`. `auto_advance`, `handoff_produces` and `handoff_consumes` of the
column were left as they were.

## 5. Review flow end to end

1. Use a PR with a known critical bug, a missing test and a style nit.
2. Move the card into `review`.
3. Expected: findings commented on the PR; `fix(review): ...` commits pushed; resolved comments answered; one `<!-- review-pass -->` summary comment.
4. If everything blocking is fixed and validation is green: Judge `outcome="success"`, card advances if `auto_advance` is on.
5. If something blocking remains: Judge `outcome="error"` with the blockers as reason; the card stays `failed` in `review`.
6. Re-run (`retry_card`): the Mapeador does not repost resolved or existing findings.

## 6. Older runners are refused (FR-027)

Connect a runner at protocol 13 (or run the backend test that registers with `protocol_version=13`): the connection is closed with `4426` and the "Runner desatualizado… atualize o agentic-runner" guidance. Update the runner (`uv tool upgrade` / reinstall, then `agentic-runner setup`) and confirm it connects at protocol 14.

## 6.1 Rollback of the review column

To go back to the previous reviewer: `set_pipeline` on board `AD`, column `review` with `PR writer` and the old `[downstream][OR] Review` agent (`1aa3225b-dadd-4090-8653-c6e65537adfa`). The three new agents can stay in the catalog unused.

## 7. Docs

Open the files listed in the Documentation Plan of [plan.md](./plan.md) and confirm: format with one success and one error example, precedence rule, no-verdict = success, protocol v14 in the history, `outcome`/`outcome_reason` in the API and MCP docs, and the review flow guide.
