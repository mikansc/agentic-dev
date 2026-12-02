"""Protocol v11: clone deletion, missing clone and the on-demand monitoring fields (epic 2866c246, D1)."""

import uuid

import pytest

from app.schemas.ws_messages import (
    MIN_RUNNER_PROTOCOL_VERSION,
    RUNNER_PROTOCOL_VERSION,
    CloneDelete,
    CloneDeleteResult,
    CloneMissing,
    EpicFinished,
    JobFinished,
    RepoStats,
    RunnerRescan,
    RunnerRescanProject,
    runner_message_adapter,
)

PROJECT_ID = uuid.uuid4()
REQUEST_ID = uuid.uuid4()


def test_protocol_is_11_and_still_accepts_v9() -> None:
    assert RUNNER_PROTOCOL_VERSION == 11
    # v9/v10 runners stay connected: only the minimum decides the refusal (D1).
    assert MIN_RUNNER_PROTOCOL_VERSION == 9


def test_clone_delete_serializes_with_and_without_optional_repo_url() -> None:
    message = CloneDelete(request_id=REQUEST_ID, project_id=PROJECT_ID, repo_url="https://github.com/acme/demo")
    assert message.model_dump(mode="json") == {
        "type": "CLONE_DELETE",
        "request_id": str(REQUEST_ID),
        "project_id": str(PROJECT_ID),
        "repo_url": "https://github.com/acme/demo",
        "force": False,
    }
    # `repo_url` is optional (D10/D11): the deletion is addressed by `project_id`.
    without_repo = CloneDelete(request_id=REQUEST_ID, project_id=PROJECT_ID, force=True)
    assert without_repo.model_dump(mode="json")["repo_url"] is None
    assert without_repo.force is True


@pytest.mark.parametrize(
    "status", ["deleted", "not_found", "blocked_active_jobs", "blocked_git_pending", "error"]
)
def test_clone_delete_result_accepts_every_status(status: str) -> None:
    parsed = runner_message_adapter.validate_python(
        {"type": "CLONE_DELETE_RESULT", "request_id": str(REQUEST_ID), "project_id": str(PROJECT_ID), "status": status}
    )
    assert isinstance(parsed, CloneDeleteResult)
    assert parsed.status == status
    assert (parsed.active_jobs, parsed.git_issues, parsed.message) == ([], [], None)


def test_clone_delete_result_carries_active_jobs_and_git_issues() -> None:
    job_id = uuid.uuid4()
    parsed = runner_message_adapter.validate_python(
        {
            "type": "CLONE_DELETE_RESULT",
            "request_id": str(REQUEST_ID),
            "project_id": str(PROJECT_ID),
            "status": "blocked_git_pending",
            "active_jobs": [{"job_id": str(job_id), "kind": "card", "label": "card Fix login (coluna Dev)"}],
            "git_issues": [
                {
                    "path": "/home/dev/code/demo",
                    "scope": "clone",
                    "dirty": True,
                    "unpushed_branches": ["feature/x"],
                    "stash_count": 2,
                }
            ],
            "message": "Há alterações não enviadas",
        }
    )
    assert isinstance(parsed, CloneDeleteResult)
    assert parsed.status == "blocked_git_pending"
    assert parsed.active_jobs[0].job_id == job_id and parsed.active_jobs[0].kind == "card"
    assert parsed.git_issues[0].scope == "clone" and parsed.git_issues[0].unpushed_branches == ["feature/x"]
    assert parsed.git_issues[0].stash_count == 2


def test_clone_delete_result_rejects_unknown_status_and_negative_counters() -> None:
    with pytest.raises(ValueError):
        runner_message_adapter.validate_python(
            {"type": "CLONE_DELETE_RESULT", "request_id": str(REQUEST_ID), "project_id": str(PROJECT_ID), "status": "failed"}
        )
    with pytest.raises(ValueError):
        runner_message_adapter.validate_python(
            {
                "type": "CLONE_DELETE_RESULT",
                "request_id": str(REQUEST_ID),
                "project_id": str(PROJECT_ID),
                "status": "blocked_git_pending",
                "git_issues": [{"path": "/x", "scope": "worktree", "stash_count": -1}],
            }
        )


@pytest.mark.parametrize("reason", ["missing", "invalid_git", "origin_mismatch"])
def test_clone_missing_accepts_every_reason(reason: str) -> None:
    parsed = runner_message_adapter.validate_python(
        {"type": "CLONE_MISSING", "project_id": str(PROJECT_ID), "reason": reason, "path": "/home/dev/code/demo"}
    )
    assert isinstance(parsed, CloneMissing)
    assert (parsed.reason, parsed.repo_url, parsed.path) == (reason, None, "/home/dev/code/demo")


def test_clone_missing_rejects_unknown_reason() -> None:
    with pytest.raises(ValueError):
        runner_message_adapter.validate_python(
            {"type": "CLONE_MISSING", "project_id": str(PROJECT_ID), "reason": "deleted_by_user"}
        )


def test_runner_rescan_projects_are_optional() -> None:
    assert RunnerRescan().model_dump(mode="json") == {"type": "RUNNER_RESCAN", "projects": []}
    message = RunnerRescan(
        projects=[RunnerRescanProject(project_id=PROJECT_ID, repo_url="https://github.com/acme/demo")]
    )
    assert message.projects[0].project_id == PROJECT_ID
    with pytest.raises(ValueError):
        RunnerRescanProject(project_id=PROJECT_ID, repo_url="")


def test_repo_stats_worktrees_size_is_optional() -> None:
    base = {"type": "REPO_STATS", "project_id": str(PROJECT_ID), "size_bytes": 10, "measured_at": "2026-12-02T12:00:00Z"}
    older = runner_message_adapter.validate_python(base)
    assert isinstance(older, RepoStats) and older.worktrees_size_bytes is None
    current = runner_message_adapter.validate_python({**base, "worktrees_size_bytes": 2048})
    assert isinstance(current, RepoStats) and current.worktrees_size_bytes == 2048
    with pytest.raises(ValueError):
        runner_message_adapter.validate_python({**base, "worktrees_size_bytes": -1})


def test_finished_messages_accept_the_clone_missing_error_code() -> None:
    card = runner_message_adapter.validate_python(
        {"type": "JOB_FINISHED", "task_id": str(uuid.uuid4()), "status": "failed", "error_code": "clone_missing"}
    )
    assert isinstance(card, JobFinished) and card.error_code == "clone_missing"
    epic = runner_message_adapter.validate_python(
        {
            "type": "EPIC_FINISHED",
            "epic_id": str(uuid.uuid4()),
            "job_id": str(uuid.uuid4()),
            "action": "prepare",
            "status": "failed",
            "error_code": "clone_missing",
        }
    )
    assert isinstance(epic, EpicFinished) and epic.error_code == "clone_missing"
    discover = runner_message_adapter.validate_python(
        {
            "type": "DISCOVER_FINISHED",
            "job_id": str(uuid.uuid4()),
            "idea_id": str(uuid.uuid4()),
            "turn_id": str(uuid.uuid4()),
            "status": "failed",
            "error_code": "clone_missing",
        }
    )
    assert discover.error_code == "clone_missing"
    # The error code stays closed to the codes the cloud knows.
    with pytest.raises(ValueError):
        runner_message_adapter.validate_python(
            {
                "type": "EPIC_FINISHED",
                "epic_id": str(uuid.uuid4()),
                "job_id": str(uuid.uuid4()),
                "action": "prepare",
                "status": "failed",
                "error_code": "merge_conflict",
            }
        )
