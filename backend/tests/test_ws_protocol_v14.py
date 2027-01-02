"""Protocol v14 message shapes for the agent verdict signal (feature 039, contracts/runner-protocol.md)."""

import uuid

import pytest

from app.schemas.ws_messages import (
    MIN_RUNNER_PROTOCOL_VERSION,
    RUNNER_PROTOCOL_VERSION,
    AgentRunFinished,
    runner_message_adapter,
)


def _finished(**extra: object) -> dict[str, object]:
    return {
        "type": "AGENT_RUN_FINISHED",
        "job_id": str(uuid.uuid4()),
        "step_index": 0,
        "status": "success",
        "output": "ok",
        **extra,
    }


def test_protocol_is_22_and_the_minimum_is_19() -> None:
    # Feature 039 raised the minimum to 14 (FR-027); v19 (epic 3d19367b, D6) raised it again to 19.
    # v20 (card actions, epic 1cc2aba3), v21 (ADR comment, epic 3d2480e6) and v22 (discover fallback, epic 3d2a411e)
    # are additive.
    assert RUNNER_PROTOCOL_VERSION == 26
    assert MIN_RUNNER_PROTOCOL_VERSION == 26


def test_agent_run_finished_accepts_the_new_fields() -> None:
    msg = runner_message_adapter.validate_python(
        _finished(status="failed", error="2 findings open", outcome="error", outcome_reason="2 findings open")
    )
    assert isinstance(msg, AgentRunFinished)
    assert (msg.outcome, msg.outcome_reason) == ("error", "2 findings open")


def test_agent_run_finished_defaults_the_new_fields_to_none() -> None:
    msg = runner_message_adapter.validate_python(_finished())
    assert isinstance(msg, AgentRunFinished)
    assert msg.outcome is None and msg.outcome_reason is None


def test_agent_run_finished_rejects_an_unknown_outcome() -> None:
    with pytest.raises(ValueError):
        runner_message_adapter.validate_python(_finished(outcome="maybe"))


def test_agent_run_finished_ignores_unknown_keys() -> None:
    # `_Msg` uses `extra="ignore"`: a future runner field never breaks an older cloud.
    msg = runner_message_adapter.validate_python(_finished(unknown_future_field=123))
    assert isinstance(msg, AgentRunFinished)
