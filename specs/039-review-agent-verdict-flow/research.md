# Phase 0 Research: Agent Verdict Signal and Review Flow

No `NEEDS CLARIFICATION` remained after the grilling session. The items below record the technical decisions and what was verified in the code.

## R1 - Where the verdict is parsed

- **Decision**: In `Executor._run_step`, after the read-only revert and the permission-denial check and before `finish(...)` (`runner/agentic_runner/executor.py` ~890/891), call `extract_verdict(parser.output)`.
- **Rationale**: Both harnesses (claude stream-json, agy) expose the final text through `parser.output` (`tools/agent_output.py:82-85`, `harnesses/agy.py:95-99`), so one parsing point covers FR-012. Raising before the handoff finisher also gives FR-007 (no handoff retry, no "Invalid handoff").
- **Alternatives**: parse in each harness parser (duplicated, drift risk); parse in the backend (the runner would already have run the handoff finisher and could fail with the wrong reason).

## R2 - How `error` stops the flow

- **Decision**: Raise `AgentFailed(reason, parser)`. It flows into the existing `except` that sets `status="failed"` and `error=redact_secrets(...)`; `_run_steps` aborts; `run_card_job` reports `JOB_FINISHED(status=failed, error=reason)`; the backend `_close_runs` marks the remaining runs `skipped` and sets `card.status=FAILED`, `card.last_error=reason`, with no auto-advance (`orchestrator.py` ~1500-1523, 1662-1668).
- **Rationale**: No new control flow in the backend; all of FR-002/003/008 is the existing failure path. Retry and restart already work from `FAILED`.
- **Side effect noted**: `_run_steps` is also used by epic card generation (`executor.py` ~1254), so a verdict there also stops that job. Accepted and documented; Discover uses `_run_agent` directly and is unaffected.

## R3 - Verdict format

- **Decision**: `<agent_status>{"status":"success"|"error","reason":"..."}</agent_status>`, same convention as `<handoff>`. Last valid block wins (FR-006). `reason` optional; error without reason uses "Agent declared error without a reason". Reason is truncated to 500 characters and passed through `redact_secrets`. A block that is not valid JSON, has an unknown status, or a non-string reason is ignored and reported as warning `agent_status_invalid` (FR-005).
- **Rationale**: Reuses the established tagged-block idiom (`handoff.py:12`), needs no MCP connection (the runner does not guarantee the MCP server is available to agents) and works for every harness.
- **Alternatives**: MCP tool call (not guaranteed connected, claude-only); exit code (agents cannot control it); free-text keyword (ambiguous, false positives).

## R4 - Telling agents about the signal

- **Decision**: Append a short `VERDICT_INSTRUCTION` to every step prompt in `build_card_prompt` (`executor.py:246-273`), stating that the block is optional and that omitting it means success. The three review agents also describe it in their own prompts.
- **Rationale**: FR-001 says any agent in any column; without the instruction no existing agent would know the format. Behavior of agents that ignore it is unchanged (FR-004).
- **Risk**: A longer prompt for all agents. The instruction is ~4 lines.

## R5 - Outcome and reason recording

- **Decision**: Two nullable columns on `agent_runs`: `outcome` (`success` | `error`) and `outcome_reason`. The runner sends them on `AGENT_RUN_FINISHED` when a verdict block was present. When it was not, the backend derives on finish: `status=success` → `outcome=success`; `status=failed` → `outcome=error` with the run's `error` as reason; `cancelled`, `skipped`, `pending`, `running` and rows created before `0039` stay `NULL`.
- **Rationale**: Gives FR-009 for every finished run, including technical failures, from older runners too; old rows need no backfill (FR-011).
- **Alternatives**: backfill in the migration (unneeded, status already says it); store only declared verdicts (leaves "success by default" ambiguous in listings).

## R6 - Protocol versioning

- **Decision**: Runner `PROTOCOL_VERSION` 13 → 14 and `RUNNER_PROTOCOL_VERSION` 14; **`MIN_RUNNER_PROTOCOL_VERSION` is raised from 9 to 14** (FR-027). The new `AgentRunFinished` fields are optional (`_Msg` uses `extra="ignore"`). Runner SemVer minor bump through `uv version --bump minor`, per `.agents/rules/runner-semver.md`.
- **Rationale**: A runner below 14 would ignore an `error` verdict, so a rejecting Judge would not stop the card and Staging could merge a rejected PR. Raising the minimum reuses the existing refusal in `backend/app/api/websocket.py` (close `4426`, "Runner desatualizado… atualize o agentic-runner"), needs no new code path, and makes the failure loud instead of silent. Runners are local daemons owned by the same operator, updated together with the backend, as the README already instructs.
- **Alternatives**: keep 9 and document the risk (silent merge of a rejected PR); keep 9 and warn on the card (the block would still not be enforced); backend-side enforcement of the verdict (second parser, cannot stop a chain mid-run).
- **Test impact**: `backend/tests/test_ws_protocol_v11.py:42` asserts `MIN_RUNNER_PROTOCOL_VERSION == 9` and must be updated; `test_websocket_protocol.py:161` parametrizes `range(MIN, RUNNER+1)` and shrinks to a single version.

## R7 - Shipping the three agents without app code

- **Decision**: Create them as global agents with the MCP `create_agent(is_global=true, can_write=true, model_id=<DeepSeek OpenRouter>)` and set the pipeline with `set_pipeline` on board `AD`, column `review`: PR writer, Mapper, Fixer, Judge, each with `chain_previous=true` except the first. Prompts are versioned in `contracts/review-agents.md`.
- **Rationale**: Preset agents like `[downstream][OR] Review` exist only in the database (no seed or migration creates them), so the same path is correct and needs no code. Keeping the prompts in the repo makes the configuration reviewable and reproducible on other boards.
- **Alternatives**: a data migration (no precedent for global agents, would hard-code model ids).

## R8 - Findings state across passes

- **Decision**: The PR is the source of truth. The Mapper lists existing PR comments (`gh pr view --comments`, `gh api` for inline) and posts only new findings; the Fixer replies "resolved in <sha>" on the corresponding comment; the Judge posts one summary comment per pass tagged with a stable marker line (`<!-- review-pass -->`) so the next Mapper can find it.
- **Rationale**: No new platform entity (spec Assumption); works across re-runs and across runners.

## R9 - Prompt delivery of the previous step

- **Decision**: `chain_previous=true` on Mapper, Fixer and Judge. Each step gets the previous answer (up to the existing 100,000-character cap, `executor.py:110, 389-397`). The Fixer and Judge also re-read the PR, so a truncated or lost chain input degrades gracefully.

## R10 - Documentation inventory

Verified files that describe the affected behavior: `README.md` (write-agent denials, restart/stop, handoff, MCP tools list, protocol history), `runner/README.md`, `mcp-server/README.md`, `PRODUCT.md`, `docs/use-cases/UC028/029/030/037`, `docs/user-stories/US030/031/032/039`. `CLAUDE.md` and `AGENTS.md` have no relevant content. See the Documentation Plan in `plan.md`.

## R11 - Out of scope confirmed

Frontend display of the outcome, automatic multi-pass loop, a `warning` level, other boards (`ADSPECKIT`, `KOPEN`).
