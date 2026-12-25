"""Protocol v19: handoff references, handoff size, system references and warning reason (epic 3d19367b, D6)."""

import uuid

from app.schemas.agents import RunWarning
from app.schemas.ws_messages import AgentRunFinished, JobFinished, runner_message_adapter


def _run_finished(**extra: object) -> dict[str, object]:
    return {"type": "AGENT_RUN_FINISHED", "job_id": str(uuid.uuid4()), "step_index": 0, "status": "success", **extra}


def test_agent_run_finished_accepts_the_v19_fields() -> None:
    refs = {"pr": {"number": 7}}
    msg = runner_message_adapter.validate_python(
        _run_finished(handoff={"summary": "ok", "refs": refs}, handoff_chars=1234)
    )
    assert isinstance(msg, AgentRunFinished)
    assert msg.handoff == {"summary": "ok", "refs": refs}
    assert msg.handoff_chars == 1234


def test_agent_run_finished_without_the_v19_fields_still_validates() -> None:
    msg = runner_message_adapter.validate_python(_run_finished())
    assert isinstance(msg, AgentRunFinished)
    assert msg.handoff is None
    assert msg.handoff_chars is None


def test_job_finished_accepts_system_refs_and_defaults_them() -> None:
    base = {"type": "JOB_FINISHED", "task_id": str(uuid.uuid4()), "status": "success"}
    with_refs = runner_message_adapter.validate_python({**base, "handoff_system_refs": {"commits": []}})
    without = runner_message_adapter.validate_python(base)
    assert isinstance(with_refs, JobFinished) and isinstance(without, JobFinished)
    assert with_refs.handoff_system_refs == {"commits": []}
    assert without.handoff_system_refs is None


def test_run_warning_reason_is_accepted_and_omitted_when_absent() -> None:
    assert RunWarning(code="handoff_truncated", reason="too_long").model_dump()["reason"] == "too_long"
    assert RunWarning(code="effort_ignored").model_dump() == {"code": "effort_ignored", "detail": ""}
    msg = runner_message_adapter.validate_python(
        _run_finished(warnings=[{"code": "write_attempt", "detail": "x"}])
    )
    assert isinstance(msg, AgentRunFinished)
    assert msg.warnings[0].reason is None
