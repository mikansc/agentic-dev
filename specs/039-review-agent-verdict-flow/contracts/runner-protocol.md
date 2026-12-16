# Contract: Runner protocol v14 and agent verdict block

## Verdict block (agent output)

```text
<agent_status>{"status":"error","reason":"2 critical findings are still open"}</agent_status>
<agent_status>{"status":"success"}</agent_status>
```

Rules:

- Placed anywhere in the final answer; the **last valid** block wins.
- `status`: `"success"` or `"error"`. `reason`: optional string, max 500 chars.
- Absent block = success; nothing changes for agents that do not emit it.
- Invalid block (bad JSON, unknown status, non-string reason) is ignored and adds warning `agent_status_invalid` with a `detail`.
- Block order vs `<handoff>`: an `error` verdict takes precedence; the handoff finisher is not run.
- Prompt instruction appended to every step prompt (`VERDICT_INSTRUCTION`), in English, 4 lines, stating the format and that omitting it means success.

## Runner → backend: `AGENT_RUN_FINISHED` (additive, protocol 14)

New optional fields:

| Field | Type | When sent |
|---|---|---|
| `outcome` | `"success"` \| `"error"` \| absent | Only when a valid verdict block was present |
| `outcome_reason` | string \| absent | With the verdict, when it has a reason |

Existing `status` (`success|failed|cancelled`) and `error` are unchanged. For an error verdict the runner sends `status="failed"`, `error=<reason>`, `outcome="error"`, `outcome_reason=<reason>`. The following `JOB_FINISHED` has `status="failed"`, `error=<reason>`.

## Compatibility

| Runner | Backend | Result |
|---|---|---|
| 14 | 14 | Full behavior |
| ≤ 13 | 14 | Refused at connection with close `4426` and the update guidance |
| 14 | ≤ 13 | Extra fields ignored (`extra="ignore"`); error verdict still stops the job via `status=failed` (no longer reachable once the backend is updated together with the runner) |

`MIN_RUNNER_PROTOCOL_VERSION` is raised to 14 (FR-027): a runner below 14 is refused at `RUNNER_REGISTER` with close `4426` and the standard "Runner desatualizado… atualize o agentic-runner" guidance, so an error verdict is never silently ignored. Runner SemVer: minor bump (`uv version --bump minor`).

## Shared test fixtures

`verdict_cases.json` lives only in `runner/tests/fixtures/`: the backend never parses the block (it receives the already-parsed `outcome`/`outcome_reason`), so there is no backend copy. Cases: success block; error with reason; error without reason; two blocks (last wins); invalid JSON; unknown status; reason too long (truncated); reason containing a secret-like token (redacted); block inside a fenced code example followed by a real block.
