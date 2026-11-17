"""Protocol v8: one session per machine serving many projects (epic 07dacfbb, D5, D17)."""

import uuid

import pytest

from app.schemas.ws_messages import (
    RUNNER_PROTOCOL_VERSION,
    DiscoverDispatch,
    EpicDispatch,
    JobDispatch,
    RunnerConfig,
    RunnerDraining,
    RunnerRegister,
    RunnerRegistered,
    RunnerRepos,
    runner_message_adapter,
)


def test_protocol_is_9() -> None:
    assert RUNNER_PROTOCOL_VERSION == 9


def test_register_carries_version_root_and_repos() -> None:
    msg = runner_message_adapter.validate_python(
        {
            "type": "RUNNER_REGISTER",
            "token": "adp_x",
            "runner_name": "laptop",
            "version": "0.8.0",
            "system_info": {"os": "darwin", "root_dir": "/home/dev/code"},
            "repos": ["acme/demo", "acme/api"],
            "protocol_version": 8,
        }
    )
    assert isinstance(msg, RunnerRegister)
    assert (msg.version, msg.system_info["root_dir"], msg.repos) == ("0.8.0", "/home/dev/code", ["acme/demo", "acme/api"])


def test_register_without_repos_serves_nothing() -> None:
    msg = runner_message_adapter.validate_python(
        {"type": "RUNNER_REGISTER", "token": "adp_x", "runner_name": "laptop", "protocol_version": 8}
    )
    assert isinstance(msg, RunnerRegister) and msg.repos == [] and msg.version is None


def test_runner_repos_replaces_the_list() -> None:
    msg = runner_message_adapter.validate_python({"type": "RUNNER_REPOS", "repos": ["acme/demo"]})
    assert isinstance(msg, RunnerRepos) and msg.repos == ["acme/demo"]
    with pytest.raises(ValueError):
        runner_message_adapter.validate_python({"type": "RUNNER_REPOS"})


def test_runner_draining_has_no_payload() -> None:
    msg = runner_message_adapter.validate_python({"type": "RUNNER_DRAINING"})
    assert isinstance(msg, RunnerDraining)


def test_session_messages_have_no_project() -> None:
    runner_id = uuid.uuid4()
    registered = RunnerRegistered(runner_id=runner_id, heartbeat_interval_seconds=10, max_parallel=3)
    assert registered.model_dump(mode="json") == {
        "type": "RUNNER_REGISTERED",
        "runner_id": str(runner_id),
        "heartbeat_interval_seconds": 10.0,
        "max_parallel": 3,
    }
    assert "project_id" not in RunnerConfig(max_parallel=3).model_dump(mode="json")


@pytest.mark.parametrize("model", [JobDispatch, EpicDispatch, DiscoverDispatch])
def test_dispatches_require_the_project(model: type) -> None:
    assert model.model_fields["project_id"].is_required()
    assert model.model_fields["repo_url"].is_required()
