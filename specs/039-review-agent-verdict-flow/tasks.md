# Tasks: Review Agent Flow with Agent Verdict Signal

**Input**: Design documents from `/specs/039-review-agent-verdict-flow/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md, adr-0024-agent-verdict-signal.md

**Tests**: Included. The constitution (Principle V) requires automated pytest suites for WebSocket contracts and REST endpoints, and mypy strict applies. Write each test task before its implementation and confirm it fails.

**Organization**: Grouped by user story. US1 and US3 are P1, US2 and US4 are P2. Frontend is untouched.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an incomplete task)
- **[Story]**: US1 stop the flow by verdict, US2 outcome and reason per run, US3 review column Mapper/Fixer/Judge, US4 technology-agnostic review
- Wrap commands with `rtk` (repository rule). Test commands: `cd runner && uv run pytest && uv run mypy agentic_runner`; `cd backend && uv run pytest && uv run mypy app`; `cd mcp-server && uv run pytest && uv run mypy agentic_mcp tests`

## Phase 1: Setup

- [X] T001 Run the three baseline suites (runner, backend, mcp-server) and record any pre-existing failures in `specs/039-review-agent-verdict-flow/baseline.md`
- [X] T002 Confirm `.agents/rules/runner-semver.md` rules and the current runner version in `runner/pyproject.toml` (0.6.0 expected) so the bump in T019 is correct, and read `.agents/rules/runner-semver.md` for the `MIN_RUNNER_PROTOCOL_VERSION` bump policy

---

## Phase 2: Foundational (blocks all user stories)

**Purpose**: shared fixtures, schema and protocol constants used by both runner and backend.

- [X] T003 [P] Create the shared verdict fixtures `runner/tests/fixtures/verdict_cases.json` with the cases from `contracts/runner-protocol.md` (success, error with reason, error without reason, two blocks last wins, invalid JSON, unknown status, long reason truncated to 500, secret-like token redacted, block inside a fenced example followed by a real block)
- [X] T004 [P] Document in the header of `runner/tests/test_verdict.py` that `verdict_cases.json` has no backend copy (the backend never parses the block), so no parity check is needed
- [X] T005 [P] Add `AgentRunOutcome` enum (`success`, `error`) in `backend/app/models/enums.py`
- [X] T006 Add nullable `outcome` and `outcome_reason` columns to `AgentRun` in `backend/app/models/agent.py` (next to `status`/`error`)
- [X] T007 Write the migration test first in `backend/tests/test_migration_0039.py` (mirror `test_migration_0038.py`: upgrade adds both columns, old rows stay NULL, downgrade drops them), then create `backend/alembic/versions/0039_agent_run_outcome.py` with `down_revision = "0038"` using `op.batch_alter_table` (style of `0037_card_github_issue.py`)
- [X] T008 Add optional `outcome` and `outcome_reason` fields to `AgentRunFinished` in `backend/app/schemas/ws_messages.py` and bump `RUNNER_PROTOCOL_VERSION` to 14 and raise `MIN_RUNNER_PROTOCOL_VERSION` from 9 to 14 (FR-027, refusal reuses the existing `4426` path in `backend/app/api/websocket.py`)
- [X] T009 Add a message-shape test in `backend/tests/test_ws_protocol_v5.py` (or a new `backend/tests/test_ws_protocol_v14.py`) covering `AgentRunFinished` with and without the new fields and with `extra="ignore"` behavior
- [X] T010 Update the existing assertion in `backend/tests/test_ws_protocol_v11.py` (line ~42, `MIN_RUNNER_PROTOCOL_VERSION == 9`) to 14, and adjust the `range(MIN_RUNNER_PROTOCOL_VERSION, RUNNER_PROTOCOL_VERSION + 1)` parametrization in `backend/tests/test_websocket_protocol.py` (line ~161), so the suite is green after the bump
- [X] T011 Add a test in `backend/tests/test_websocket_protocol.py` that a runner registering with `protocol_version=13` is closed with `4426` and the update guidance (FR-027)

**Checkpoint**: `cd backend && uv run pytest tests/test_migration_0039.py tests/test_migrations.py tests/test_ws_protocol_v11.py tests/test_websocket_protocol.py && uv run mypy app` green.

---

## Phase 3: User Story 1 - Any agent can stop the flow with an error verdict (P1) 🎯 MVP

**Goal**: an agent ending with `<agent_status>{"status":"error",...}</agent_status>` stops the chain, skips the rest, fails the card with the reason, and blocks auto-advance, for any harness and column.

**Independent Test**: run `quickstart.md` sections 2 and 3: error verdict stops and fails the card; no verdict behaves as before; error verdict beats a missing handoff.

### Tests for US1 (write first, expect failure)

- [X] T012 [P] [US1] Unit tests for the parser in `runner/tests/test_verdict.py` driven by `runner/tests/fixtures/verdict_cases.json` (last valid block wins, invalid block ignored with warning detail, reason truncated and redacted, error without reason uses the default text)
- [X] T013 [P] [US1] Executor end-to-end tests in `runner/tests/test_executor_verdict.py` (mirror `test_executor_handoff.py` helpers `emits()`, `card_job`, recorder): claude stream-json error verdict stops the chain and reports `JOB_FINISHED` failed with the reason; remaining step not started; success/no verdict unchanged; error verdict on the last step of a `handoff_produces` column fails with the reason and never runs the handoff retry (FR-007); invalid block adds warning `agent_status_invalid` and does not stop
- [X] T014 [P] [US1] agy harness case in `runner/tests/test_harness_registry.py` (extend the fake agy CLI with a `FAKE_AGY_MODE` that emits an error verdict) proving FR-012
- [X] T015 [P] [US1] Backend regression test (it exercises the existing failure path, so it may pass before any implementation; its role is to lock FR-002/003/008) in `backend/tests/test_agent_verdict_dispatch.py` (use `client: TestClient` like `test_handoff_dispatch.py`): `AGENT_RUN_FINISHED(status=failed, error=reason)` then `JOB_FINISHED(failed)` leaves the card `FAILED` with `last_error == reason`, pending runs `skipped`, card still in the column even with `auto_advance=true`; retry works afterwards (FR-008)

### Implementation for US1

- [X] T016 [US1] Create `runner/agentic_runner/verdict.py` (stdlib only): `<agent_status>` regex with `re.S`, `extract_verdict(output) -> Verdict | None` returning status and reason (trimmed, max 500, via `redact_secrets`), `VerdictError`/invalid handling that yields a warning detail, and `VERDICT_INSTRUCTION` text (English, 4 lines: format, optional, absent means success); the reason limit (500) and secret redaction implement FR-026
- [X] T017 [US1] Integrate in `runner/agentic_runner/executor.py` `_run_step`: after the read-only revert and the permission-denial check and before `finish(...)`, call `extract_verdict(parser.output)`; on `error` raise `AgentFailed(reason, parser)` so the handoff finisher is skipped; on invalid add warning `agent_status_invalid` to `warnings`
- [X] T018 [US1] Append `VERDICT_INSTRUCTION` to the prompt in `build_card_prompt` in `runner/agentic_runner/executor.py` for every step; update any prompt snapshot assertions in `runner/tests/test_executor.py`
- [X] T019 [US1] Set `PROTOCOL_VERSION = 14` and extend the history comment in `runner/agentic_runner/client.py`; bump the runner version with `cd runner && uv version --bump minor`
- [X] T020 [US1] Run runner and backend suites and mypy until T012-T015 are green

**Checkpoint**: US1 delivers the stop mechanism on its own (MVP): any agent can now stop a card.

---

## Phase 4: User Story 2 - See each agent's outcome and reason (P2)

**Goal**: every finished run records `outcome` and `outcome_reason`, readable via REST, WebSocket broadcast and MCP.

**Independent Test**: `quickstart.md` section 2 steps 4 and 6, and section 6: run listings show outcome and reason; skipped runs show null; a runner at protocol 13 still gets a derived outcome.

### Tests for US2 (write first, expect failure)

- [X] T021 [P] [US2] Backend tests in `backend/tests/test_agent_verdict_dispatch.py` for the derivation table in `data-model.md`: declared error, declared success with/without reason, no verdict success, no verdict technical failure, cancelled/skipped NULL, status wins over a declared success on a failed run, reason truncated to 500
- [X] T022 [P] [US2] REST test in `backend/tests/test_agent_verdict_dispatch.py` (or `test_card_step_actions.py`) asserting `GET /cards/{id}/runs` and `GET /cards/{id}/chain` expose `outcome`/`outcome_reason`, and that a pre-0039 row (NULL) serializes without error (FR-011)
- [X] T023 [P] [US2] MCP contract test in `mcp-server/tests/contract/test_tools.py`: extend `test_card_runs_are_chronological` and add a failed-run-with-reason case and a legacy-null case for `list_card_runs`; assert `get_card_chain.latest_run` carries both keys

### Implementation for US2

- [X] T024 [US2] Report the verdict from the runner: add `outcome` and `outcome_reason` to the `result` dict sent on `AGENT_RUN_FINISHED` in `runner/agentic_runner/executor.py` (only when a valid block was present, including the failure path from `AgentFailed`)
- [X] T025 [US2] Map the fields in `handle_agent_run_finished` in `backend/app/services/orchestrator.py` per the derivation table (status wins), truncating the reason to 500
- [X] T026 [P] [US2] Add `outcome` and `outcome_reason` to `AgentRunRead` in `backend/app/schemas/agents.py` (check `_usage_if_loaded` picks them up and `AgentRunUpdated` in `ws_messages.py` stays valid)
- [X] T027 [P] [US2] Add both keys to `_run_view` in `mcp-server/agentic_mcp/tools/read.py` and update the `list_card_runs` and `get_card_chain` descriptions
- [X] T028 [US2] Run backend and MCP suites and mypy until T021-T023 are green

**Checkpoint**: US1 + US2 complete the application change.

---

## Phase 5: User Story 3 - Review column maps, fixes and judges the PR (P1)

**Goal**: the `review` column of board `AD` runs PR writer → Mapeador → Corretor → Juiz and holds a PR that is not approved.

**Independent Test**: `quickstart.md` sections 4 and 5 on a PR with a known critical bug, a missing test and a style nit.

**Depends on**: US1 (the Judge needs the verdict) and the runner at v14 running locally.

- [X] T029 [P] [US3] Finalize the Mapeador prompt text from `specs/039-review-agent-verdict-flow/contracts/review-agents.md` into `specs/039-review-agent-verdict-flow/prompts/mapeador.md` (full prompt in Portuguese, report format, verdict rules, PR-comment structure, dedupe against existing comments and `<!-- review-pass -->` summaries)
- [X] T030 [P] [US3] Finalize the Corretor prompt in `specs/039-review-agent-verdict-flow/prompts/corretor.md` (severity handling, validation after fixes, `fix(review): ...` commits, no force push or history rewrite, `Resolvido em <sha>` replies, revert-or-error rule)
- [X] T031 [P] [US3] Finalize the Juiz prompt in `specs/039-review-agent-verdict-flow/prompts/juiz.md` (approval criterion FR-019, one `<!-- review-pass -->` summary comment, re-run validation, verdict success/error with a one-sentence reason; also verdict `error` when validation cannot be run, FR-021)
- [X] T032 [US3] Create the three global agents with MCP `create_agent` (`project_id=e9b8f2d1-af6a-46bd-931a-66090719d4fc`, `is_global=true`, `can_write=true`, `model_id=ef315a1b-24ff-48ab-a558-4017d31fcfc8`) using the prompt files, and record the resulting agent ids in `specs/039-review-agent-verdict-flow/quickstart.md` section 4
- [X] T033 [US3] Apply `set_pipeline` on board `AD`, column `review`: PR writer, Mapeador (`chain_previous=true`), Corretor (`chain_previous=true`), Juiz (`chain_previous=true`); leave `auto_advance` and handoff flags untouched; verify with `get_pipeline`; note the rollback steps (quickstart section 6.1) before applying
- [ ] T034 [US3] Execute the end-to-end scenario of `quickstart.md` section 5 on a disposable PR: findings commented, `fix(review)` commits pushed, resolved comments answered, one summary comment; then force a rejection and confirm card `FAILED` with the Judge's reason
- [ ] T035 [US3] Re-run the column with `retry_card` after a rejection and confirm the Mapeador does not repost existing or resolved findings (spec acceptance 6, SC-004); record the evidence in `specs/039-review-agent-verdict-flow/validation.md`

**Checkpoint**: the review flow works end to end on board `AD`.

---

## Phase 6: User Story 4 - Technology-agnostic review (P2)

**Goal**: the same agents work on repositories with different stacks by discovering their own checks.

**Independent Test**: run a pass on two repositories of different stacks and confirm each uses its own commands.

- [X] T036 [US4] Audit the three prompt files for stack-specific commands or tool names (grep for `npm`, `pytest`, `pnpm`, `cargo`, etc.) and remove them; every validation instruction must say "discover from the repository" (`specs/039-review-agent-verdict-flow/prompts/*.md`)
- [ ] T037 [US4] Prove stack independence without changing any permanent configuration: on a card of a project with a different stack (for example `To Do Backend`) temporarily run the three agents by hand with `run_card`/`restart_card_agent` from a temporary pipeline on that card's own board, or against a local clone in the Agentic Dev PR; then restore the pipeline (the permanent rollout stays limited to board `AD`, spec Assumptions). Record the commands the agents discovered, the "não configurado" handling and the pre-existing-failure handling in `specs/039-review-agent-verdict-flow/validation.md`
- [ ] T038 [US4] Confirm the rule "never disable, skip or remove a test" with a failing-test scenario and record the Corretor's behavior in `specs/039-review-agent-verdict-flow/validation.md`; update the prompt files and agents (MCP `update_agent`) if the behavior is wrong

---

## Phase 7: Documentation (FR-024, FR-025) and Polish

**Purpose**: update the project docs in the same delivery. All doc tasks are independent of each other.

- [X] T039 [P] Update `README.md`: new section on the agent verdict (exact format, one success and one error example, last-valid-block rule, absent means success, precedence over handoff, retry), protocol history entry v14 with the raised minimum (older runners are refused with `4426`, update the runner together with the backend), `list_card_runs`/`get_card_chain` new fields, and the Review column flow with the three agents and how to re-run a pass
- [X] T040 [P] Update `runner/README.md` with the verdict parsing next to the handoff notes, the new runner version and the note that runners below protocol 14 are refused (update with `agentic-runner setup`)
- [X] T041 [P] Update `mcp-server/README.md` for the two new run fields
- [X] T042 [P] Update `PRODUCT.md` with one line on agent verdicts and the review flow
- [X] T043 [P] Update `docs/use-cases/UC028 - Controlar Execucao de Card e Passos da Cadeia de Agentes.md` with the chain stop by error verdict (alternative flow and failure reason)
- [X] T044 [P] Update `docs/use-cases/UC029 - Gerenciar Handoffs Estruturados Entre Colunas do Card.md` with the verdict-over-handoff precedence
- [X] T045 [P] Update `docs/use-cases/UC030 - Acompanhar Logs, Respostas e Fila de Vagas do Card.md` with outcome and reason in the runs listing
- [X] T046 [P] Update `docs/use-cases/UC037 - Integrar Assistentes Externos via Servidor MCP Local ou Remoto.md` with the MCP run fields
- [X] T047 [P] Update `docs/user-stories/US030`, `US031`, `US032` and `US039` (files in `docs/user-stories/`) with acceptance criteria for stop-by-verdict, precedence, and outcome visibility
- [X] T048 [P] Add a guide for the review flow in `docs/flows/` (purpose of the three agents, approval criterion, how to re-run a pass, how to apply it to another board with `create_agent`/`set_pipeline`); link it from `README.md`
- [X] T049 [P] Finalize `specs/039-review-agent-verdict-flow/adr-0024-agent-verdict-signal.md` (status to Aceito once implemented) and check whether `docs/adr/` needs a mirrored entry following the existing naming
- [X] T050 Walk the docs with `quickstart.md` section 7 as a checklist and verify SC-008: someone can write a stopping agent and configure the flow on another board from the docs alone
- [X] T051 Run all three suites and mypy a final time; run `git status` and confirm no file under `frontend/` changed (so no frontend lint is needed)
- [X] T052 Complete the requirements-to-tasks check: FR-001..FR-012 and FR-026/FR-027 map to T003-T028 (FR-027 to T008, T010, T011), FR-013..FR-023 to T029-T038, FR-024/025 to T039-T050

---

## Dependencies & Execution Order

- **Phase 1** → **Phase 2** → user stories. Phase 2 blocks everything.
- **US1 (Phase 3)** starts after Phase 2. It is the MVP.
- **US2 (Phase 4)** needs Phase 2 and T016/T017 (the runner must produce the verdict before T024 can report it); T021-T023 can start right after Phase 2.
- **US3 (Phase 5)** needs US1 complete and a runner at v14. Prompt tasks T029-T031 can start any time.
- **US4 (Phase 6)** needs US3 provisioned (T032/T033); T036 can start with the prompts.
- **Phase 7** docs can start once the format is fixed (after T016) but must be verified last (T050-T052).

```text
Phase1 → Phase2 ─┬─► US1 (T012-T020) ─┬─► US3 (T029-T035) ─► US4 (T036-T038)
                 └─► US2 (T021-T028) ─┘
Docs (T039-T049) after T016, verified last
```

## Parallel Opportunities

- Phase 2: T003, T004, T005 together; T006 → T007 → T008 → T009/T010/T011.
- US1 tests T012-T015 together; then T016 → T017 → T018/T019.
- US2 tests T021-T023 together; T026 and T027 together after T025.
- US3 prompts T029-T031 together.
- All of T039-T049.

## Implementation Strategy

- **MVP**: Phases 1-3 (US1). Any agent can stop the flow; the review flow can already be wired with `auto_advance` unchanged.
- **Increment 2**: US2 (observability), then US3 (review flow live on board `AD`), then US4 (second stack), then docs.
- Commit per task group with Conventional Commits, one PR for the feature, runner version bump and protocol bump in the same PR as the code that needs them.
