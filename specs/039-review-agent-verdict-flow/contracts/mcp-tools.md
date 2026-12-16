# Contract: MCP tools

## `list_card_runs`

`_run_view` (hand-written whitelist in `agentic_mcp/tools/read.py`) gains two keys:

| Key | Source | Type |
|---|---|---|
| `outcome` | run `outcome` | `"success"` \| `"error"` \| `null` |
| `outcome_reason` | run `outcome_reason` | `string` \| `null` |

Existing keys unchanged: `id`, `job_id`, `step_index`, `target`, `agent`, `agent_id`, `status`, `response`, `error`, `warnings`, `skills_called`, `started_at`, `finished_at`. The tool description is updated to mention outcome and reason and that a run with `outcome=error` stopped the chain.

## `get_card_chain`

Reuses `_run_view` for `latest_run`; gets the same two keys with no further change.

## Tools used to provision the review flow (no change)

- `create_agent(project_id, name, prompt, can_write=true, is_global=true, model_id)` x3
- `set_pipeline(project_id, board_id="AD", columns={"review": {"steps": [PR writer, Mapper(chain_previous=true), Fixer(chain_previous=true), Judge(chain_previous=true)]}})`
- `get_pipeline` to verify

## Tests

`mcp-server/tests/contract/test_tools.py`: extend `test_card_runs_are_chronological` to assert `outcome` and `outcome_reason`; add a case for a failed run with a reason and a legacy run with `null`. `tests/integration/test_flows.py` list-runs cases keep passing.
