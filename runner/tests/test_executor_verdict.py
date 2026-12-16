"""Executor end-to-end behaviour of the agent verdict block (feature 039, US1, contracts/runner-protocol.md)."""

import shlex
from pathlib import Path
from typing import Any

import pytest

from agentic_runner.executor import Executor
from tests.conftest import Recorder, card_job
from tests.test_executor_handoff import FakeHandoffClaude, stream_turn


def emits(text: str) -> str:
    return "printf '%s' " + shlex.quote(text)


ERROR = '<agent_status>{"status":"error","reason":"blocked by failing tests"}</agent_status>'


async def test_claude_stream_json_error_verdict_stops_the_chain_and_fails_the_job(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = f"Done.\n{ERROR}"
    fake = FakeHandoffClaude(tmp_path, monkeypatch, plan=[{"events": stream_turn(text, session_id="sess-v1")}])
    rec = Recorder()
    await Executor(repo.parent, rec, agent_command=fake.command).run_card_job(
        card_job([{"name": "A", "can_write": True}, {"name": "B", "can_write": True}])
    )

    assert len(rec.of("AGENT_RUN_STARTED")) == 1  # the second step never starts
    first = rec.of("AGENT_RUN_FINISHED")[0]
    assert first["status"] == "failed"
    assert first["error"] == "blocked by failing tests"
    assert first["outcome"] == "error"
    assert first["outcome_reason"] == "blocked by failing tests"
    assert rec.of("JOB_FINISHED")[0]["status"] == "failed"
    assert rec.of("JOB_FINISHED")[0]["error"] == "blocked by failing tests"


async def test_success_verdict_is_reported_and_the_job_succeeds(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(
        card_job([{"name": "A", "command": emits('<agent_status>{"status":"success"}</agent_status>')}])
    )
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "success"
    assert run["outcome"] == "success"
    assert "outcome_reason" not in run
    assert rec.of("JOB_FINISHED")[0]["status"] == "success"


async def test_no_verdict_behaves_as_before(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(card_job([{"name": "A", "command": "echo all done"}]))
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "success"
    assert "outcome" not in run and "outcome_reason" not in run
    assert rec.of("JOB_FINISHED")[0]["status"] == "success"


async def test_error_verdict_on_the_last_step_of_a_producing_column_skips_the_handoff(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(
        card_job([{"name": "A", "command": emits(ERROR)}], produce_handoff=True)
    )
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "failed"
    assert run["error"] == "blocked by failing tests"
    assert run["outcome"] == "error"
    assert (run.get("handoff") is None) and "handoff" not in run
    codes = [w["code"] for w in run["warnings"]]
    assert "handoff_unparsed" not in codes and "handoff_retried" not in codes
    assert not str(run["error"]).startswith("Invalid handoff")
    assert rec.of("JOB_FINISHED")[0]["status"] == "failed"


async def test_invalid_block_adds_warning_and_does_not_stop(repo: Path) -> None:
    rec = Recorder()
    await Executor(repo.parent, rec).run_card_job(
        card_job([{"name": "A", "command": emits("<agent_status>not json</agent_status>")}])
    )
    run = rec.of("AGENT_RUN_FINISHED")[0]
    assert run["status"] == "success"
    assert "outcome" not in run
    assert [w["code"] for w in run["warnings"]] == ["agent_status_invalid"]
    assert rec.of("JOB_FINISHED")[0]["status"] == "success"
