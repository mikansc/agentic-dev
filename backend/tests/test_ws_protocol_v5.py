"""Protocol v5 message shapes for the column handoff (feature 027, contracts/runner-protocol.md)."""

import uuid

from app.schemas.ws_messages import RUNNER_PROTOCOL_VERSION, AgentRunFinished, JobDispatch, runner_message_adapter


def _dispatch(**extra: object) -> JobDispatch:
    return JobDispatch(
        project_id=uuid.uuid4(),
        repo_url="https://github.com/acme/demo",
        task_id=uuid.uuid4(),
        job_id=uuid.uuid4(),
        column="review",
        branch_name="b",
        base_branch="main",
        title="T",
        description="",
        steps=[],
        **extra,  # type: ignore[arg-type]
    )


def test_protocol_keeps_handoff_from_5() -> None:
    # v6 (feature 028) keeps every v5 handoff field unchanged.
    assert RUNNER_PROTOCOL_VERSION >= 5


def test_job_dispatch_defaults_to_no_handoff() -> None:
    data = _dispatch().model_dump(mode="json")
    assert data["produce_handoff"] is False
    assert data["handoff"] is None


def test_job_dispatch_carries_handoff() -> None:
    handoff = {
        "column_key": "doing",
        "column_name": "Doing",
        "version": 2,
        "content": {"summary": "S", "decisions": ["d"], "pending": [], "risks": []},
    }
    data = _dispatch(produce_handoff=True, handoff=handoff).model_dump(mode="json")
    assert data["produce_handoff"] is True
    # `refs` is always serialized (null when the version has none); the runner ignores keys it does not know.
    assert data["handoff"] == {**handoff, "refs": None}


def test_agent_run_finished_accepts_handoff() -> None:
    msg = runner_message_adapter.validate_python(
        {
            "type": "AGENT_RUN_FINISHED",
            "job_id": str(uuid.uuid4()),
            "step_index": 1,
            "status": "success",
            "handoff": {"summary": "S", "decisions": [], "pending": [], "risks": []},
        }
    )
    assert isinstance(msg, AgentRunFinished)
    assert msg.handoff == {"summary": "S", "decisions": [], "pending": [], "risks": []}
