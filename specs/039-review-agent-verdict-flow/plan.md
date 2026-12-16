# Implementation Plan: Review Agent Flow with Agent Verdict Signal

**Branch**: `039-review-agent-verdict-flow` | **Date**: 2026-12-16 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/039-review-agent-verdict-flow/spec.md`

## Summary

Two deliverables in one feature:

1. **Agent verdict signal (app change).** An agent ends its final answer with `<agent_status>{"status":"error","reason":"..."}</agent_status>`. The runner parses it from the harness-independent `parser.output`, turns an `error` into the existing step-failure path (chain stops, rest `skipped`, card `FAILED` with the reason, no auto-advance, no handoff failure), and reports `outcome` and `outcome_reason` on `AGENT_RUN_FINISHED` (protocol v14, additive). The backend persists them on `AgentRun` (migration `0039`, nullable) and exposes them through `GET /cards/{id}/runs`, `GET /cards/{id}/chain` and the MCP `list_card_runs` / `get_card_chain`.
2. **Review flow (configuration, no code).** Three global agents (Mapper, Fixer, Judge, OpenRouter DeepSeek, write-enabled) created with MCP `create_agent`, and the default board's `review` column set to `PR writer → Mapper → Fixer → Judge` with `chain_previous` via `set_pipeline`. Their prompts are versioned in this spec as the source of truth.
3. **Documentation.** README files, use cases, user stories, protocol history and a new ADR are updated (FR-024, FR-025).

## Technical Context

**Language/Version**: Python 3.12+ (backend, runner, MCP server); local interpreter is 3.14, CI is 3.12

**Primary Dependencies**: FastAPI, SQLAlchemy 2.0 async, Alembic, Pydantic v2 (backend); stdlib + Typer + websockets + rich (runner); FastMCP-style tools in `agentic_mcp` (MCP server)

**Storage**: PostgreSQL in production, SQLite in tests. Two nullable columns on `agent_runs`; no data migration

**Testing**: pytest (`-n auto`), mypy strict. Runner: `uv run pytest && uv run mypy agentic_runner`. Backend: `uv run pytest && uv run mypy app`. MCP: `uv run pytest && uv run mypy agentic_mcp tests`

**Target Platform**: Cloud backend + local runner daemon (WebSocket)

**Project Type**: Web service + local daemon + MCP server (frontend untouched)

**Performance Goals**: Verdict parsing is a regex over the final output (already capped by the existing chain-output limit); no measurable overhead

**Constraints**: Minimum runner protocol raised to 14 (older runners are refused with the existing guidance, FR-027); agents without a block behave as today; no frontend changes; reasons are truncated to 500 characters and redacted (FR-026)

**Scale/Scope**: ~4 runner files, ~5 backend files + 1 migration, 1 MCP file, 3 agent prompts, ~12 doc files, 1 ADR

## Constitution Check

*GATE: passes before Phase 0 and again after Phase 1.*

| Principle | Status | Note |
|---|---|---|
| I. Local runner security | Pass | Verdict is parsed locally by the runner and sent over the existing outbound WebSocket. No new inbound path |
| II. Reactive Kanban / auto_advance | Pass | `auto_advance` semantics unchanged: it applies only to successful jobs; an error verdict makes the job fail, which already blocks it |
| III. Epic lifecycle | Pass | Not touched |
| IV. Tech stack | Pass | Python/FastAPI/SQLAlchemy/Alembic only. No frontend work, so no Styled Components or design-system impact |
| V. Test-first & observability | Pass | Tests for the WS message, the REST schema, the MCP contract and the migration are planned before implementation; the verdict reason is streamed in the run output as before |
| Governance (ADR for protocol/schema change) | Pass | `adr-0024` is part of the deliverables (T-docs); protocol bumps to v14, schema to `0039` |

No violations; Complexity Tracking not required.

## Project Structure

### Documentation (this feature)

```text
specs/039-review-agent-verdict-flow/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── adr-0024-agent-verdict-signal.md
├── baseline.md           # T001 baseline results
├── validation.md         # T034-T038 evidence
├── prompts/              # mapeador.md, corretor.md, juiz.md (final prompts)
├── contracts/
│   ├── runner-protocol.md
│   ├── rest-api.md
│   ├── mcp-tools.md
│   └── review-agents.md
├── checklists/requirements.md
└── tasks.md              # /speckit-tasks (not created here)
```

### Source Code (repository root)

```text
runner/
├── agentic_runner/
│   ├── verdict.py                 # (new) regex, extract_verdict, VERDICT_INSTRUCTION
│   ├── executor.py                # call extract_verdict between permission-denial check and finish; add outcome fields; instruction in build_card_prompt
│   └── client.py                  # PROTOCOL_VERSION 13 -> 14 (+ history comment)
├── tests/
│   ├── test_verdict.py            # (new), driven by fixtures/verdict_cases.json
│   ├── fixtures/verdict_cases.json
│   ├── test_executor_verdict.py   # (new) claude end to end
│   └── test_harness_registry.py   # agy verdict case added
└── pyproject.toml                 # minor bump via `uv version --bump minor`

backend/
├── alembic/versions/0039_agent_run_outcome.py
├── app/models/agent.py            # AgentRun.outcome, AgentRun.outcome_reason
├── app/models/enums.py            # AgentRunOutcome
├── app/schemas/ws_messages.py     # AgentRunFinished.outcome/outcome_reason; RUNNER_PROTOCOL_VERSION 14; MIN_RUNNER_PROTOCOL_VERSION 14
├── app/schemas/agents.py          # AgentRunRead.outcome/outcome_reason
├── app/services/orchestrator.py   # handle_agent_run_finished maps outcome
└── tests/
    ├── test_migration_0039.py
    ├── test_agent_verdict_dispatch.py
    ├── test_ws_protocol_v11.py       # MIN assertion updated
    └── test_websocket_protocol.py    # runner older than 14 refused with 4426

mcp-server/
├── agentic_mcp/tools/read.py      # _run_view whitelists outcome, outcome_reason
└── tests/contract/test_tools.py   # assertions

README.md, runner/README.md, mcp-server/README.md, PRODUCT.md
docs/use-cases/UC028, UC029, UC030, UC037
docs/user-stories/US030, US031, US032, US039
```

**Structure Decision**: Existing monorepo (`backend/`, `runner/`, `mcp-server/`, `frontend/`). Frontend is intentionally untouched; the verdict module mirrors `handoff.py` in the runner so the two structured-output blocks share one convention.

## Phases

- **Phase 0** (research.md): parsing location, instruction injection, outcome derivation, protocol versioning, rollout of the agents without code, doc inventory.
- **Phase 1** (data-model, contracts, quickstart, ADR): below.
- **Phase 2** (`/speckit-tasks`): ordered tasks, tests before code, docs as their own phase.

## Documentation Plan (FR-024, FR-025)

| File | Change |
|---|---|
| `README.md` | New section on the agent verdict (format, precedence, no-verdict = success, retry); update "write-agent denials fail the step" neighbours, protocol history (v14), MCP `list_card_runs` description, and the Review column flow with the three agents |
| `runner/README.md` | Verdict parsing next to harness/handoff notes; runner version |
| `mcp-server/README.md` | `list_card_runs` and `get_card_chain` new fields |
| `PRODUCT.md` | One line in the agentic execution / review capability |
| `docs/use-cases/UC028` | Chain stop by error verdict as an alternative flow and failure reason |
| `docs/use-cases/UC029` | Verdict precedence over handoff |
| `docs/use-cases/UC030` | Outcome/reason in runs listing |
| `docs/use-cases/UC037` | MCP run fields |
| `docs/user-stories/US030, US031, US032, US039` | Acceptance criteria for stop-by-verdict, precedence, outcome visibility |
| `specs/039-.../adr-0024-agent-verdict-signal.md` | New ADR (Portuguese, as precedent) |
| `docs/` (review flow) | A short guide (in an existing use case or a new `docs/flows` entry, decided in tasks) with the three prompts' purpose, approval criterion, how to re-run a pass and how to apply it to other boards |

## Complexity Tracking

Not applicable (no constitution violations).
