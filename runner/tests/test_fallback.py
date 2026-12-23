"""Tests for the conservative two-phase fallback failure classifier (RF-11, RF-12, D3) and for the single
fallback attempt of a card step in `_run_step` (epic f80aaa16, D2/D4)."""

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from agentic_runner.executor import (
    FALLBACK_CONTINUATION_INSTRUCTION,
    FALLBACK_PROFILE_UNAVAILABLE,
    Executor,
    LogCoalescer,
)
from agentic_runner.fallback import MAX_SUMMARY_CHARS, classify_failure, classify_failure_text
from agentic_runner.harnesses.agy import AgyAdapter, AgyOutputParser
from agentic_runner.tools.agent_output import AgentOutputParser
from tests.conftest import (
    FAKE_ANTHROPIC_KEY,
    FAKE_ANTHROPIC_KEY_PREFIX,
    FAKE_JWT,
    GITHUB_TOKEN_PREFIX,
    GOOGLE_KEY_PREFIX,
    PROJECT_ID,
    SLACK_BOT_TOKEN_PREFIX,
    Recorder,
    card_job,
    credential_url,
)
from tests.test_executor_handoff import FakeHandoffClaude, stream_turn

FIXTURE_PATH = Path(__file__).resolve().parents[2] / "contracts" / "fallback-cases.json"
SHARED_CASES: list[dict[str, Any]] = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", SHARED_CASES, ids=[c["id"] for c in SHARED_CASES])
def test_shared_fallback_cases(case: dict[str, Any]) -> None:
    trigger = classify_failure_text(
        error_subtype=case.get("error_subtype"),
        error_details=case.get("error_details", ()),
        error_text=case.get("error_text"),
        stderr_text=case.get("stderr_text"),
        output_text=case.get("output_text"),
        cancelled=bool(case.get("cancelled", False)),
        permission_denied=bool(case.get("permission_denied", False)),
        verdict_error=bool(case.get("verdict_error", False)),
        connection_lost=bool(case.get("connection_lost", False)),
        environment_error=bool(case.get("environment_error", False)),
        format_error=bool(case.get("format_error", False)),
    )
    expected = case["expected"]
    if expected is None:
        assert trigger is None
    else:
        assert trigger is not None
        assert trigger.reason_code == expected
        assert trigger.summary_pt_br
        assert len(trigger.summary_pt_br) <= MAX_SUMMARY_CHARS


@pytest.mark.parametrize(
    ("events", "stderr_line", "expected"),
    [
        (
            [{"type": "result", "subtype": "error_during_execution", "is_error": True, "errors": ["rate_limit_error: 429"]}],
            "",
            "quota_or_rate_limit",
        ),
        (
            [{"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "model_not_found"}],
            "",
            "model_unavailable_or_no_access",
        ),
        (
            [{"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "Invalid API key"}],
            "",
            "auth_invalid_or_expired",
        ),
        (
            [{"type": "error", "error": {"type": "overloaded_error", "message": "API overloaded"}}],
            "",
            "provider_or_model_unavailable",
        ),
        (
            [{"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "exit 1"}],
            "Error: HTTP 503 Service Unavailable\n",
            "provider_or_model_unavailable",
        ),
        (
            [
                {
                    "type": "result",
                    "subtype": "error_during_execution",
                    "is_error": True,
                    "result": "HTTP 429",
                    "permission_denials": [{"tool_name": "Write", "tool_input": {"file_path": "a.py"}}],
                }
            ],
            "",
            None,
        ),
        (
            [{"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "prompt is too long"}],
            "",
            None,
        ),
    ],
)
def test_claude_parser_classification(events: list[dict[str, Any]], stderr_line: str, expected: str | None) -> None:
    parser = AgentOutputParser()
    for event in events:
        parser.feed(json.dumps(event))
    if stderr_line:
        parser.feed_stderr(stderr_line)

    trigger = classify_failure(parser=parser, error_message="Agent 'Dev' exited with code 1")
    if expected is None:
        assert trigger is None
    else:
        assert trigger is not None
        assert trigger.reason_code == expected


@pytest.mark.parametrize(
    ("events", "stderr_line", "expected"),
    [
        (
            [
                {
                    "event": "result",
                    "result": {"status": "ERROR", "error_code": "RESOURCE_EXHAUSTED", "error": "Quota exceeded"},
                }
            ],
            "",
            "quota_or_rate_limit",
        ),
        (
            [
                {
                    "event": "result",
                    "result": {"status": "ERROR", "error": {"message": "Not authorized to use this model"}},
                }
            ],
            "",
            "model_unavailable_or_no_access",
        ),
        (
            [
                {
                    "event": "result",
                    "result": {"status": "ERROR", "error": "OAuth token has expired. Login required."},
                }
            ],
            "",
            "auth_invalid_or_expired",
        ),
        (
            [
                {
                    "event": "error",
                    "error": {"code": "UNAVAILABLE", "message": "503 Service Unavailable"},
                }
            ],
            "",
            "provider_or_model_unavailable",
        ),
        (
            [{"event": "result", "result": {"status": "ERROR", "error": "unknown"}}],
            "upstream timeout waiting for model response\n",
            "provider_or_model_unavailable",
        ),
        (
            [{"event": "result", "result": {"status": "ERROR", "error": "blocked by safety filter"}}],
            "",
            None,
        ),
    ],
)
def test_agy_parser_classification(events: list[dict[str, Any]], stderr_line: str, expected: str | None) -> None:
    parser = AgyOutputParser()
    for event in events:
        parser.feed(json.dumps(event))
    if stderr_line:
        parser.feed_stderr(stderr_line)

    trigger = classify_failure(parser=parser, error_message="Agent 'Reviewer' exited with code 1")
    if expected is None:
        assert trigger is None
    else:
        assert trigger is not None
        assert trigger.reason_code == expected


_AGENT_PROSE = [
    "Revisei o PR. O teste test_client falha porque o mock retorna HTTP 429 Too Many Requests; corrigir o fixture.",
    "Implementei retorno 401 Unauthorized quando o token falta.",
    "Documentei o fallback para 503 Service Unavailable.",
    "Ajustei os testes: a API do servico ficou overloaded nos testes locais.",
]


@pytest.mark.parametrize("status", ["ERROR", "FAILED", "MAX_STEPS", None])
@pytest.mark.parametrize("prose", _AGENT_PROSE)
def test_agy_free_form_response_never_feeds_allowlist(status: str | None, prose: str) -> None:
    result: dict[str, Any] = {"response": prose}
    if status is not None:
        result["status"] = status
    parser = AgyOutputParser()
    parser.feed(json.dumps({"event": "result", "result": result}))
    assert parser.is_error is True
    assert parser.error_text is None
    assert all(prose not in item for item in parser.error_details)

    reported = f"Agent 'Reviewer' reported an error: {parser.output[:500]}"
    assert classify_failure(parser=parser, error_message=reported) is None
    assert classify_failure(parser=parser, error_message="Agent 'Reviewer' exited with code 1") is None


@pytest.mark.parametrize("prose", _AGENT_PROSE)
def test_reported_error_message_suffix_is_untrusted(prose: str) -> None:
    assert classify_failure(error_message=f"Agent 'dev' reported an error: {prose}") is None


def test_reported_error_message_keeps_cli_api_error_and_structured_agy_error() -> None:
    cli = classify_failure(error_message="Agent 'dev' reported an error: API Error: 529 overloaded_error")
    assert cli is not None
    assert cli.reason_code == "provider_or_model_unavailable"

    parser = AgyOutputParser()
    parser.feed(
        json.dumps(
            {
                "event": "result",
                "result": {"status": "ERROR", "response": "Tentei de novo.", "error": "429 Too Many Requests"},
            }
        )
    )
    assert parser.error_text == "429 Too Many Requests"
    trigger = classify_failure(parser=parser, error_message=f"Agent 'dev' reported an error: {parser.output}")
    assert trigger is not None
    assert trigger.reason_code == "quota_or_rate_limit"


def test_exception_types_and_structural_flags_are_never_eligible() -> None:
    assert classify_failure(exc=asyncio.CancelledError(), error_message="HTTP 429 Too Many Requests") is None
    assert classify_failure(exc=FileNotFoundError("claude"), error_message="HTTP 503 Service Unavailable") is None
    assert classify_failure(verdict_error=True, error_message="rate limit exceeded") is None
    assert classify_failure(connection_lost=True, error_message="overloaded_error") is None
    assert classify_failure(environment_error=True, error_message="quota exceeded") is None
    assert classify_failure(format_error=True, error_message="invalid_api_key") is None


def test_summary_redacts_secrets_and_truncates_to_300_chars() -> None:
    custom_secret = "super-secret-provider-key-999"
    api_key = FAKE_ANTHROPIC_KEY
    long_error = f"HTTP 429 Too Many Requests token={custom_secret} key={api_key} " + ("x" * 500)
    trigger = classify_failure(error_message=long_error, secrets=[custom_secret])
    assert trigger is not None
    assert trigger.reason_code == "quota_or_rate_limit"
    assert custom_secret not in trigger.summary_pt_br
    assert api_key not in trigger.summary_pt_br
    assert "***" in trigger.summary_pt_br
    assert len(trigger.summary_pt_br) <= MAX_SUMMARY_CHARS


def test_nested_json_error_payloads_classify_in_both_parsers() -> None:
    claude = AgentOutputParser()
    claude.feed(
        json.dumps(
            {
                "type": "error",
                "error": {"status": "ERROR", "error": {"code": 429, "message": "Quota exceeded"}},
            }
        )
    )
    trigger = classify_failure(parser=claude, error_message="Agent exited with code 1")
    assert trigger is not None
    assert trigger.reason_code == "quota_or_rate_limit"

    claude_no_sibling = AgentOutputParser()
    claude_no_sibling.feed(json.dumps({"type": "error", "error": {"error": {"code": 429, "message": "Too many"}}}))
    trigger_no_sibling = classify_failure(parser=claude_no_sibling, error_message="Agent exited with code 1")
    assert trigger_no_sibling is not None
    assert trigger_no_sibling.reason_code == "quota_or_rate_limit"

    agy = AgyOutputParser()
    agy.feed(
        json.dumps(
            {
                "event": "error",
                "error": {"status": "FAILED", "error": {"code": 503, "message": "Overloaded"}},
            }
        )
    )
    agy_trigger = classify_failure(parser=agy, error_message="Agent exited with code 1")
    assert agy_trigger is not None
    assert agy_trigger.reason_code == "provider_or_model_unavailable"


def test_transient_error_cleared_on_success_is_not_classified() -> None:
    agy = AgyOutputParser()
    agy.feed(
        json.dumps(
            {
                "event": "step_update",
                "step_update": {"error": {"code": "UNAVAILABLE", "message": "503 Service Unavailable"}},
            }
        )
    )
    agy.feed(json.dumps({"event": "result", "result": {"status": "SUCCESS", "response": "done"}}))
    assert classify_failure(parser=agy, error_message="Agent exited with code 1") is None


# ---------- execution of the fallback in `_run_step` (epic f80aaa16, D2/D4) ----------

# A fake `claude` CLI whose behaviour depends on the model it is given (`{model}` of the agent command): it
# records each call and its prompt under `calls/`, then acts as the model's name says.
FAKE_CLI = r"""#!/bin/sh
model="$1"
calls="__CALLS__"
echo "$model" >> "$calls/order.log"
printf '%s' "$AGENTIC_PROMPT" > "$calls/prompt-$model.txt"
printf '%s' "$ANTHROPIC_AUTH_TOKEN" > "$calls/token-$model.txt"
case "$model" in
  rate-limited) echo "API Error: 429 rate limit exceeded (token $ANTHROPIC_AUTH_TOKEN)" >&2; exit 1 ;;
  partial-writer) echo half > partial.txt; echo "API Error: 429 too many requests" >&2; exit 1 ;;
  overloaded) echo "API Error: 503 service unavailable" >&2; exit 1 ;;
  broken) echo "segmentation fault in plugin" >&2; exit 1 ;;
  declares-error) printf '%s' '<agent_status>{"status":"error","reason":"tests are red"}</agent_status>' ;;
  slow) echo "fallback started"; sleep 30 ;;
  *) if [ -f partial.txt ]; then echo "saw partial"; fi; echo "done by $model" ;;
esac
"""


@pytest.fixture
def fake_cli(tmp_path: Path) -> tuple[str, Path]:
    calls = tmp_path / "calls"
    calls.mkdir()
    script = tmp_path / "fake_claude.sh"
    script.write_text(FAKE_CLI.replace("__CALLS__", str(calls)), encoding="utf-8")
    return f"sh {script} {{model}}", calls


def fallback_of(model: str = "ok-fallback", **extra: Any) -> dict[str, Any]:
    return {"model": model, "title": "Fallback Model", "harness": "claude", "effort": None, **extra}


def order(calls: Path) -> list[str]:
    log = calls / "order.log"
    return log.read_text(encoding="utf-8").split() if log.exists() else []


async def test_eligible_failure_runs_the_fallback_once_and_the_chain_goes_on(
    repo: Path, fake_cli: tuple[str, Path]
) -> None:

    command, calls = fake_cli
    rec = Recorder()
    await Executor(repo.parent, rec, agent_command=command).run_card_job(
        card_job([
            {"name": "A", "model": "rate-limited", "fallback": fallback_of()},
            {"name": "B", "model": "next-step", "chain_previous": True},
        ])
    )

    assert order(calls) == ["rate-limited", "ok-fallback", "next-step"]
    first, second = rec.of("AGENT_RUN_FINISHED")
    assert first["status"] == "success"
    assert first["output"] == "done by ok-fallback"
    assert first["fallback"]["status"] == "success"
    assert first["fallback"]["model"] == "ok-fallback"
    assert first["primary_attempt"]["model"] == "rate-limited"
    assert first["primary_attempt"]["reason_code"] == "quota_or_rate_limit"
    assert second["status"] == "success"
    assert second["chained_input"] == "done by ok-fallback"
    assert "fallback" not in second
    assert rec.of("JOB_FINISHED")[0]["status"] == "success"
    # A single slot and job: one JOB_STARTED and one AGENT_RUN_STARTED per step.
    assert len(rec.of("JOB_STARTED")) == 1
    assert [m["step_index"] for m in rec.of("AGENT_RUN_STARTED")] == [0, 1]


async def test_non_eligible_failure_never_runs_the_fallback(repo: Path, fake_cli: tuple[str, Path]) -> None:

    command, calls = fake_cli
    rec = Recorder()
    await Executor(repo.parent, rec, agent_command=command).run_card_job(
        card_job([{"name": "A", "model": "broken", "fallback": fallback_of()}])
    )

    assert order(calls) == ["broken"]
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "failed"
    assert "fallback" not in run and "primary_attempt" not in run
    assert run["error"] == "Agent 'A' exited with code 1"


async def test_step_without_fallback_fails_as_before(repo: Path, fake_cli: tuple[str, Path]) -> None:

    command, calls = fake_cli
    rec = Recorder()
    await Executor(repo.parent, rec, agent_command=command).run_card_job(
        card_job([{"name": "A", "model": "rate-limited"}])
    )

    assert order(calls) == ["rate-limited"]
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "failed"
    assert "fallback" not in run


async def test_write_agent_keeps_the_partial_worktree_and_gets_the_continuation_prompt(
    repo: Path, fake_cli: tuple[str, Path]
) -> None:

    command, calls = fake_cli
    rec = Recorder()
    executor = Executor(repo.parent, rec, agent_command=command)
    await executor.run_card_job(
        card_job([{"name": "Dev", "model": "partial-writer", "can_write": True, "fallback": fallback_of()}])
    )

    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "success"
    assert run["output"] == "saw partial\ndone by ok-fallback"
    assert (executor.worktrees_of(PROJECT_ID, repo).card_path("task-1") / "partial.txt").read_text() == "half\n"
    primary_prompt = (calls / "prompt-partial-writer.txt").read_text(encoding="utf-8")
    fallback_prompt = (calls / "prompt-ok-fallback.txt").read_text(encoding="utf-8")
    assert "## Continuing after a failed attempt" not in primary_prompt
    assert fallback_prompt.endswith(FALLBACK_CONTINUATION_INSTRUCTION)
    # The rest of the logical input is the same as the primary's.
    assert fallback_prompt.startswith(primary_prompt)


async def test_read_only_agent_has_the_primary_changes_reverted_before_the_fallback(
    repo: Path, fake_cli: tuple[str, Path]
) -> None:

    command, calls = fake_cli
    rec = Recorder()
    executor = Executor(repo.parent, rec, agent_command=command)
    await executor.run_card_job(
        card_job([{"name": "Reviewer", "model": "partial-writer", "can_write": False, "fallback": fallback_of()}])
    )

    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "success"
    # The fallback did not see the primary's file: it was reverted before it started.
    assert run["output"] == "done by ok-fallback"
    assert not (executor.worktrees_of(PROJECT_ID, repo).card_path("task-1") / "partial.txt").exists()
    assert [w["code"] for w in run["warnings"]] == ["write_attempt"]
    assert "## Continuing after a failed attempt" not in (calls / "prompt-ok-fallback.txt").read_text(encoding="utf-8")


async def test_double_failure_reports_both_reasons_and_stops_the_chain(repo: Path, fake_cli: tuple[str, Path]) -> None:

    command, calls = fake_cli
    rec = Recorder()
    await Executor(repo.parent, rec, agent_command=command).run_card_job(
        card_job([
            {"name": "A", "model": "rate-limited", "fallback": fallback_of("overloaded")},
            {"name": "B", "model": "next-step"},
        ])
    )

    assert order(calls) == ["rate-limited", "overloaded"]
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "failed"
    assert run["error"] == (
        "Modelo principal: Agent 'A' exited with code 1\n"
        "Modelo de fallback (Fallback Model): Agent 'A' exited with code 1"
    )
    assert run["fallback"]["status"] == "failed"
    assert run["primary_attempt"]["error"] == "Agent 'A' exited with code 1"
    assert [m["step_index"] for m in rec.of("AGENT_RUN_STARTED")] == [0]
    job = rec.of("JOB_FINISHED")[0]
    assert job["status"] == "failed"
    assert job["error"].startswith("Modelo principal:") and "Modelo de fallback (Fallback Model):" in job["error"]


async def test_error_verdict_of_the_fallback_fails_the_step_with_both_reasons(
    repo: Path, fake_cli: tuple[str, Path]
) -> None:

    command, _calls = fake_cli
    rec = Recorder()
    await Executor(repo.parent, rec, agent_command=command).run_card_job(
        card_job([{"name": "A", "model": "rate-limited", "fallback": fallback_of("declares-error")}])
    )

    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "failed"
    assert run["outcome"] == "error"
    assert run["fallback"] == {
        "status": "failed",
        "model": "declares-error",
        "title": "Fallback Model",
        "harness": "claude",
        "effort": None,
        "error": "tests are red",
    }
    assert run["error"] == "Modelo principal: Agent 'A' exited with code 1\nModelo de fallback (Fallback Model): tests are red"


async def test_missing_fallback_harness_only_fails_after_an_eligible_primary_failure(
    repo: Path, fake_cli: tuple[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:

    monkeypatch.setattr(AgyAdapter, "is_available", lambda self: False)
    command, calls = fake_cli
    rec = Recorder()
    executor = Executor(repo.parent, rec, agent_command=command)
    agy_fallback = fallback_of("gemini-3-pro", harness="agy")

    await executor.run_card_job(card_job([{"name": "A", "model": "healthy", "fallback": agy_fallback}]))
    assert rec.of("AGENT_RUN_FINISHED")[0]["status"] == "success"

    rec.messages.clear()
    await executor.run_card_job(card_job([{"name": "A", "model": "rate-limited", "fallback": agy_fallback}]))
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "failed"
    assert run["fallback"]["status"] == "unavailable_harness"
    assert run["fallback"]["error"].startswith("não executado: Harness 'agy' não encontrado")
    assert run["error"].startswith("Modelo principal: Agent 'A' exited with code 1\nModelo de fallback (Fallback Model): não executado")
    assert order(calls) == ["healthy", "rate-limited"]


async def test_unavailable_fallback_profile_only_fails_after_an_eligible_primary_failure(
    repo: Path, fake_cli: tuple[str, Path]
) -> None:

    command, calls = fake_cli
    rec = Recorder()
    await Executor(repo.parent, rec, agent_command=command).run_card_job(
        card_job([{"name": "A", "model": "rate-limited", "fallback": fallback_of(profile_unavailable=True)}])
    )

    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "failed"
    assert run["fallback"]["status"] == "profile_unavailable"
    assert run["fallback"]["error"] == FALLBACK_PROFILE_UNAVAILABLE
    assert order(calls) == ["rate-limited"]


async def test_each_attempt_gets_only_its_own_credentials_and_both_are_redacted(
    repo: Path, fake_cli: tuple[str, Path]
) -> None:

    command, calls = fake_cli
    rec = Recorder()
    await Executor(repo.parent, rec, agent_command=command).run_card_job(
        card_job([{
            "name": "A",
            "model": "rate-limited",
            "agent_env": {"ANTHROPIC_AUTH_TOKEN": "primary-secret-token"},
            "fallback": fallback_of(agent_env={"ANTHROPIC_AUTH_TOKEN": "fallback-secret-token"}),
        }])
    )

    assert (calls / "token-rate-limited.txt").read_text(encoding="utf-8") == "primary-secret-token"
    assert (calls / "token-ok-fallback.txt").read_text(encoding="utf-8") == "fallback-secret-token"
    wire = json.dumps(rec.messages)
    assert "primary-secret-token" not in wire
    assert "fallback-secret-token" not in wire
    assert rec.of("AGENT_RUN_FINISHED")[0]["status"] == "success"


async def test_step_usage_is_the_fallback_attempt_and_the_primary_usage_travels_apart(
    repo: Path, fake_cli: tuple[str, Path]
) -> None:

    command, _calls = fake_cli
    rec = Recorder()
    await Executor(repo.parent, rec, agent_command=command).run_card_job(
        card_job([{"name": "A", "model": "rate-limited", "fallback": fallback_of()}])
    )

    run = rec.of("AGENT_RUN_FINISHED")[0]
    # Raw-output fakes report no usage: neither attempt invents one.
    assert "usage" not in run
    assert "usage" not in run["primary_attempt"]


async def test_cancelling_during_the_fallback_ends_the_step_cancelled_without_another_attempt(
    repo: Path, fake_cli: tuple[str, Path]
) -> None:
    command, calls = fake_cli
    rec = Recorder()
    executor = Executor(repo.parent, rec, agent_command=command)
    executor.submit(card_job([
        {"name": "A", "model": "rate-limited", "fallback": fallback_of("slow")},
        {"name": "B", "model": "next-step"},
    ]))
    for _ in range(200):
        if "fallback started" in rec.output():
            break
        await asyncio.sleep(0.05)
    assert executor.cancel("job-1")
    for _ in range(200):
        if rec.of("JOB_FINISHED"):
            break
        await asyncio.sleep(0.05)

    assert rec.of("JOB_FINISHED")[0]["status"] == "cancelled"
    [run] = rec.of("AGENT_RUN_FINISHED")
    assert (run["status"], run["error"]) == ("cancelled", "Job cancelled")
    assert run["fallback"]["status"] == "cancelled"
    assert order(calls) == ["rate-limited", "slow"]
    assert executor.active_jobs == []


async def test_cancelling_while_the_fallback_is_announced_reports_it_cancelled_not_failed(
    repo: Path, fake_cli: tuple[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A cancel while the fallback's announcement log is still being sent: the fallback never ran (D4 §3)."""
    command, calls = fake_cli
    announced = asyncio.Event()
    original_log = LogCoalescer.log

    async def log_blocking_on_the_announcement(self: LogCoalescer, stream: str, chunk: str) -> None:
        if "trying fallback model" in chunk:
            announced.set()
            await asyncio.Event().wait()  # the WebSocket send never completes before the cancel
        await original_log(self, stream, chunk)

    monkeypatch.setattr(LogCoalescer, "log", log_blocking_on_the_announcement)
    rec = Recorder()
    executor = Executor(repo.parent, rec, agent_command=command)
    executor.submit(card_job([{"name": "A", "model": "rate-limited", "fallback": fallback_of()}]))
    await asyncio.wait_for(announced.wait(), timeout=10)
    assert executor.cancel("job-1")
    for _ in range(200):
        if rec.of("JOB_FINISHED"):
            break
        await asyncio.sleep(0.05)

    assert rec.of("JOB_FINISHED")[0]["status"] == "cancelled"
    [run] = rec.of("AGENT_RUN_FINISHED")
    assert (run["status"], run["error"]) == ("cancelled", "Job cancelled")
    assert run["fallback"]["status"] == "cancelled"
    assert "error" not in run["fallback"]
    assert order(calls) == ["rate-limited"]


# ---------- handoff finisher after a fallback (D4 §3/§4, UC034 FA04.3) ----------

HANDOFF_OK = {"summary": "Built the login", "decisions": ["JWT"], "pending": [], "risks": []}
INVALID_HANDOFF = '<handoff>{"summary": "Built the login", "decisions": ["JWT"], "pending": []}</handoff>'
RATE_LIMITED_TURN: dict[str, Any] = {"stderr": "API Error: 429 rate limit exceeded", "exit_code": 1}


def _model_of(call: dict[str, Any]) -> str:
    args: list[str] = call["args"]
    return args[args.index("--model") + 1]


async def test_valid_handoff_of_the_fallback_is_the_step_handoff(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeHandoffClaude(
        tmp_path,
        monkeypatch,
        plan=[RATE_LIMITED_TURN, {"events": stream_turn(f"<handoff>{json.dumps(HANDOFF_OK)}</handoff>", session_id="sess-fb")}],
    )
    rec = Recorder()
    await Executor(repo.parent, rec, agent_command=fake.command).run_card_job(
        card_job([{"name": "Dev", "model": "primary-model", "fallback": fallback_of("fallback-model")}], produce_handoff=True)
    )

    assert [_model_of(c) for c in fake.calls()] == ["primary-model", "fallback-model"]
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert (run["status"], run["fallback"]["status"]) == ("success", "success")
    assert run["handoff"] == HANDOFF_OK
    assert "warnings" not in run or not any(w["code"].startswith("handoff_") for w in run["warnings"])


async def test_handoff_retry_after_a_fallback_resumes_the_fallback_session_with_its_model(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeHandoffClaude(
        tmp_path,
        monkeypatch,
        plan=[
            RATE_LIMITED_TURN,
            {"events": stream_turn(INVALID_HANDOFF, session_id="sess-fb")},
            {"events": stream_turn(f"<handoff>{json.dumps(HANDOFF_OK)}</handoff>", session_id="sess-fb", msg_id="m2")},
        ],
    )
    rec = Recorder()
    await Executor(repo.parent, rec, agent_command=fake.command).run_card_job(
        card_job([{"name": "Dev", "model": "primary-model", "fallback": fallback_of("fallback-model")}], produce_handoff=True)
    )

    calls = fake.calls()
    assert [_model_of(c) for c in calls] == ["primary-model", "fallback-model", "fallback-model"]
    assert calls[2]["resume"] == "sess-fb"
    assert calls[2]["can_write_env"] == "0"
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "success"
    assert run["handoff"] == HANDOFF_OK
    assert [w["code"] for w in run["warnings"]] == ["handoff_retried"]


async def test_handoff_retry_redacts_the_other_attempt_secrets(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The primary succeeds with an invalid handoff; its `--resume` retry quotes the fallback's token (D4 §3)."""
    fake = FakeHandoffClaude(
        tmp_path,
        monkeypatch,
        plan=[
            {"events": stream_turn(INVALID_HANDOFF, session_id="sess-1")},
            {
                "stderr": "warning: cached credential fallback-secret-token",
                "events": stream_turn(f"<handoff>{json.dumps(HANDOFF_OK)}</handoff>", session_id="sess-1", msg_id="m2"),
            },
        ],
    )
    rec = Recorder()
    await Executor(repo.parent, rec, agent_command=fake.command).run_card_job(
        card_job(
            [{
                "name": "Dev",
                "model": "primary-model",
                "agent_env": {"ANTHROPIC_AUTH_TOKEN": "primary-secret-token"},
                "fallback": fallback_of(agent_env={"ANTHROPIC_AUTH_TOKEN": "fallback-secret-token"}),
            }],
            produce_handoff=True,
        )
    )

    assert len(fake.calls()) == 2
    assert rec.of("AGENT_RUN_FINISHED")[0]["handoff"] == HANDOFF_OK
    assert "cached credential ***" in rec.output()
    assert "fallback-secret-token" not in json.dumps(rec.messages)


async def test_primary_attempt_logs_are_sent_redacted_only_when_fallback_runs(
    repo: Path, fake_cli: tuple[str, Path]
) -> None:
    command, _calls = fake_cli
    rec = Recorder()
    await Executor(repo.parent, rec, agent_command=command).run_card_job(
        card_job([
            {
                "name": "A",
                "model": "rate-limited",
                "agent_env": {"ANTHROPIC_AUTH_TOKEN": "primary-secret"},
                "fallback": fallback_of(agent_env={"ANTHROPIC_AUTH_TOKEN": "fallback-secret"}),
            },
            {"name": "B", "model": "ok", "fallback": fallback_of()},
        ])
    )
    first, second = rec.of("AGENT_RUN_FINISHED")
    assert "logs" in first["primary_attempt"]
    assert first["primary_attempt"]["logs_truncated"] is False
    assert "primary-secret" not in first["primary_attempt"]["logs"]
    assert "fallback-secret" not in first["primary_attempt"]["logs"]
    assert "fallback" not in second and "primary_attempt" not in second


def test_primary_log_buffer_truncates_at_tail_and_redacts() -> None:
    from agentic_runner.executor import _PrimaryLogBuffer

    buf = _PrimaryLogBuffer(secrets=["top-secret"], limit=32)
    buf.append("HEADER_" * 10)
    buf.append("token=top-secret TAIL_END")
    text, truncated = buf.snapshot()
    assert truncated is True
    assert text is not None
    assert len(text.encode("utf-8")) <= 32
    assert text.endswith("TAIL_END")
    assert "top-secret" not in text


async def test_primary_attempt_with_fallback_redacts_split_secret_in_log_stream(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R1: wrapping `LogCoalescer` must not disable `set_secrets` for cross-chunk redaction (D12)."""
    import agentic_runner.executor as executor_mod

    secret = "split-primary-secret-token"

    async def fake_run_streaming(
        _command: str,
        _cwd: Path,
        on_output: Any,
        **_kwargs: Any,
    ) -> int:
        # Split the literal secret across two stderr chunks; neither chunk contains the full value.
        await on_output("stderr", "leaked=split-primary-")
        await on_output("stderr", "secret-token\n")
        await on_output("stdout", "done")
        return 0

    monkeypatch.setattr(executor_mod, "run_streaming", fake_run_streaming)
    rec = Recorder()
    await Executor(repo.parent, rec, agent_command="echo noop").run_card_job(
        card_job([
            {
                "name": "A",
                "model": "primary-model",
                "agent_env": {"ANTHROPIC_AUTH_TOKEN": secret},
                "fallback": fallback_of(),
            }
        ])
    )

    chunks = "".join(m["chunk"] for m in rec.of("LOG_STREAM") if m["stream"] == "stderr")
    assert "leaked=***" in chunks
    assert secret not in chunks
    assert "fallback" not in rec.of("AGENT_RUN_FINISHED")[0]


def test_primary_log_buffer_redacts_pattern_secrets_across_tail_boundary() -> None:
    """R2: pattern-based secrets cut at the buffer tail boundary must be redacted before truncation."""
    from agentic_runner.executor import _PrimaryLogBuffer

    # Token suffix is shorter than limit so it would survive raw truncation if prefix were dropped first.
    suffix = "SECRETVALUE1234567890"
    api_key = FAKE_ANTHROPIC_KEY_PREFIX + suffix
    buf = _PrimaryLogBuffer(limit=len(suffix) + 10)
    buf.append(("X" * 100) + f" {api_key} END")
    text, truncated = buf.snapshot()
    assert truncated is True
    assert text is not None
    assert suffix not in text
    assert "*** END" in text

    # Also covers pattern secrets split across consecutive appends before truncation.
    bearer_suffix = FAKE_JWT
    buf_split = _PrimaryLogBuffer(limit=len(bearer_suffix) + 8)
    buf_split.append(("Y" * 100) + " Authorization: Be")
    buf_split.append(f"arer {bearer_suffix} END")
    split_text, split_truncated = buf_split.snapshot()
    assert split_truncated is True
    assert split_text is not None
    assert bearer_suffix not in split_text
    assert "*** END" in split_text

    # URL credentials crossing the tail boundary.
    url_pass = "s3cr3tpass123"
    buf_url = _PrimaryLogBuffer(limit=len(url_pass) + 12)
    buf_url.append(("Z" * 100) + " " + credential_url(url_pass, "host END"))
    url_text, url_truncated = buf_url.snapshot()
    assert url_truncated is True
    assert url_text is not None
    assert url_pass not in url_text
    assert "***@host END" in url_text


@pytest.mark.parametrize(
    ("prefix", "chunk1", "chunk2", "leaked_tail", "expected"),
    [
        ("key=", FAKE_ANTHROPIC_KEY_PREFIX + "ABCDEFGHIJK", "LMNOPQRSTUVWXYZ999\n", "LMNOPQRSTUVWXYZ999", "key=***\n"),
        ("tok=", GITHUB_TOKEN_PREFIX + "12345678901234567890", "SECRETTAIL9876\n", "SECRETTAIL9876", "tok=***\n"),
        ("", GOOGLE_KEY_PREFIX + "A" * 35, "SECRET_GOOGLE_TAIL\n", "SECRET_GOOGLE_TAIL", "***\n"),
        ("", "github_pat_" + "A" * 22, "PAT_TAIL_1234\n", "PAT_TAIL_1234", "***\n"),
        ("", "glpat-" + "A" * 18, "GLPAT_TAIL_5678\n", "GLPAT_TAIL_5678", "***\n"),
        ("", SLACK_BOT_TOKEN_PREFIX + "123456789012", "-SLACKTAIL\n", "SLACKTAIL", "***\n"),
        ("", "agd_pat_12345678", "AGDTAIL999\n", "AGDTAIL999", "***\n"),
        (
            "",
            f"Authorization: Bearer {FAKE_JWT[:16]}",
            f"{FAKE_JWT[16:]}\n",
            FAKE_JWT[16:],
            "Authorization: Bearer ***\n",
        ),
    ],
)
def test_primary_log_buffer_redacts_split_variable_length_secrets_below_limit(
    prefix: str, chunk1: str, chunk2: str, leaked_tail: str, expected: str
) -> None:
    """R2: variable-length secrets split across appends below limit must not leak their suffix."""
    from agentic_runner.executor import _PrimaryLogBuffer

    buf = _PrimaryLogBuffer()
    buf.append(prefix + chunk1)
    buf.append(chunk2)
    text, truncated = buf.snapshot()
    assert truncated is False
    assert text == expected
    assert leaked_tail not in (text or "")


@pytest.mark.parametrize(
    ("chunk1_tail", "chunk2", "leaked_tail", "expected_suffix"),
    [
        (FAKE_ANTHROPIC_KEY_PREFIX + "ABCDEF", "GHIJKLMNOPQRSTUVWXYZ\n", "GHIJKLMNOPQRSTUVWXYZ", "***\n"),
        (GITHUB_TOKEN_PREFIX + "12345678901234567890", "SECRETTAIL9876\n", "SECRETTAIL9876", "***\n"),
        (GOOGLE_KEY_PREFIX + "A" * 35, "SECRET_GOOGLE_TAIL\n", "SECRET_GOOGLE_TAIL", "***\n"),
        (
            f"Authorization: Bearer {FAKE_JWT[:10]}",
            f"{FAKE_JWT[10:]}\n",
            FAKE_JWT[10:],
            "Authorization: Bearer ***\n",
        ),
        (
            "https://user:pass_part1",
            "SECRET_PASS_PART2@host/path\n",
            "SECRET_PASS_PART2",
            "https://***@host/path\n",
        ),
    ],
)
def test_primary_log_buffer_redacts_split_secrets_across_compact_trigger(
    chunk1_tail: str, chunk2: str, leaked_tail: str, expected_suffix: str
) -> None:
    """R2: variable-length secrets split across `_compact()` must stay intact until complete."""
    from agentic_runner.executor import _PrimaryLogBuffer

    buf = _PrimaryLogBuffer(limit=100)
    # Exceed limit + slack (200 bytes) with a single line ending in the partial secret.
    buf.append("X" * 184 + " " + chunk1_tail)
    buf.append(chunk2)
    text, truncated = buf.snapshot()
    assert truncated is True
    assert text is not None
    assert leaked_tail not in text
    assert text.endswith(expected_suffix)
    assert len(text.encode("utf-8")) <= 100


def test_primary_log_buffer_redacts_split_secret_after_newline_across_compact() -> None:
    """R2: complete lines are redacted on compaction while the trailing incomplete line stays raw."""
    from agentic_runner.executor import _PrimaryLogBuffer

    buf = _PrimaryLogBuffer(limit=100)
    buf.append(
        "X" * 100
        + FAKE_ANTHROPIC_KEY_PREFIX
        + "FIRSTSECRET12345\n"
        + "Y" * 55
        + GITHUB_TOKEN_PREFIX
        + "12345678901234567890"
    )
    buf.append("SECONDTAIL9876\n")
    text, truncated = buf.snapshot()
    assert truncated is True
    assert text is not None
    assert "FIRSTSECRET12345" not in text
    assert "SECONDTAIL9876" not in text
    assert "***\n" in text
    assert text.endswith("***\n")


def test_primary_log_buffer_drops_continuation_of_overlong_secret_exceeding_limit() -> None:
    """R2: a single secret longer than `limit` is redacted immediately and its continuation dropped."""
    from agentic_runner.executor import _PrimaryLogBuffer

    buf = _PrimaryLogBuffer(limit=100)
    buf.append("X" * 50 + FAKE_ANTHROPIC_KEY_PREFIX + "A" * 200)
    buf.append("OVERLONG_SECRET_TAIL")
    buf.append(" AFTER_SPACE\n")
    text, truncated = buf.snapshot()
    assert truncated is True
    assert text is not None
    assert "A" * 20 not in text
    assert "OVERLONG_SECRET_TAIL" not in text
    assert text.endswith("*** AFTER_SPACE\n")
    assert len(text.encode("utf-8")) <= 100


def test_primary_log_buffer_drops_continuation_of_overlong_bearer_and_url_cred() -> None:
    """R2: overlong Authorization headers and unclosed URL credentials drop continuation chars safely."""
    from agentic_runner.executor import _PrimaryLogBuffer

    buf_auth = _PrimaryLogBuffer(limit=100)
    buf_auth.append("X" * 49 + " Authorization: Bearer " + "B" * 200)
    buf_auth.append("MORE_BEARER_TAIL")
    buf_auth.append(" DONE\n")
    auth_text, auth_truncated = buf_auth.snapshot()
    assert auth_truncated is True
    assert auth_text is not None
    assert "B" * 20 not in auth_text
    assert "MORE_BEARER_TAIL" not in auth_text
    assert auth_text.endswith("Authorization: Bearer *** DONE\n")

    buf_url = _PrimaryLogBuffer(limit=100)
    buf_url.append("X" * 49 + " https://user:" + "C" * 200)
    buf_url.append("MORE_PASS_TAIL")
    buf_url.append("@example.com/api\n")
    url_text, url_truncated = buf_url.snapshot()
    assert url_truncated is True
    assert url_text is not None
    assert "C" * 20 not in url_text
    assert "MORE_PASS_TAIL" not in url_text
    assert url_text.endswith("https://***@example.com/api\n")

