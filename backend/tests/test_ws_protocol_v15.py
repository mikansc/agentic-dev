"""Protocol v15: a reconnecting runner claims the jobs it still has in flight (runner disconnections)."""

import uuid

from app.schemas.ws_messages import RunnerRegister, runner_message_adapter


def _register(**extra: object) -> dict[str, object]:
    return {
        "type": "RUNNER_REGISTER",
        "token": "token",
        "runner_name": "mika-local-macbook",
        "protocol_version": 15,
        **extra,
    }


def test_register_accepts_the_session_and_the_claimed_jobs() -> None:
    job_id = uuid.uuid4()
    msg = runner_message_adapter.validate_python(
        _register(session_id="session-1", active_jobs=[str(job_id)])
    )
    assert isinstance(msg, RunnerRegister)
    assert msg.session_id == "session-1"
    assert msg.active_jobs == [job_id]


def test_register_defaults_the_v15_fields_for_an_older_runner() -> None:
    # A v14 runner sends neither field and keeps the old immediate-failure behavior.
    msg = runner_message_adapter.validate_python(_register(protocol_version=14))
    assert isinstance(msg, RunnerRegister)
    assert msg.session_id is None
    assert msg.active_jobs == []
