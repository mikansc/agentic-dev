"""Protocol v11: clone deletion, missing clone and the on-demand monitoring fields (epic 2866c246, D1)."""

import asyncio
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CloneRequest, CloneStatus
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
from app.services.connection_manager import manager
from tests.conftest import (
    issue_token,
    make_chain,
    make_project,
    run_db,
    run_in_app,
    sync_runner,
)

PROJECT_ID = uuid.uuid4()
REQUEST_ID = uuid.uuid4()


def test_protocol_is_19_and_the_minimum_stays_14() -> None:
    # v15 (runner disconnections), v16 (repository links), v17 (fallback model, epic f80aaa16), v18 (idea context, epic a3d8de89) and v19 (card actions, epic 1cc2aba3) are additive;
    # the minimum still refuses anything below 14.
    assert RUNNER_PROTOCOL_VERSION == 19
    # Feature 039: the agent verdict needs v14, so the minimum rises to 14 and older runners are refused
    # with 4426 (FR-027); this supersedes the v9 minimum asserted here before.
    assert MIN_RUNNER_PROTOCOL_VERSION == 14


def test_clone_delete_serializes_with_and_without_optional_repo_url() -> None:
    message = CloneDelete(request_id=REQUEST_ID, project_id=PROJECT_ID, repo_url="https://github.com/acme/demo")
    assert message.model_dump(mode="json") == {
        "type": "CLONE_DELETE",
        "request_id": str(REQUEST_ID),
        "project_id": str(PROJECT_ID),
        "repository_id": None,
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
    assert RunnerRescan().model_dump(mode="json") == {"type": "RUNNER_RESCAN", "projects": [], "repositories": []}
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


# ---------- integration with the runners socket ----------


def _register(ws: Any, token: str, version: int, repos: list[str]) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "type": "RUNNER_REGISTER",
        "token": token,
        "runner_name": "laptop",
        "repos": repos,
        "protocol_version": version,
    }
    if version >= 10:
        payload["harnesses"] = ["claude"]
    ws.send_json(payload)
    reply: dict[str, Any] = ws.receive_json()
    assert reply["type"] == "RUNNER_REGISTERED", reply
    return reply


def test_registration_at_the_minimum_records_the_deletion_capability(client: TestClient) -> None:
    project = make_project(client)
    token = issue_token(client)["token"]
    with client.websocket_connect("/ws/runners") as ws:
        reply = _register(ws, token, RUNNER_PROTOCOL_VERSION, ["acme/demo"])
        conn = manager.get_runner(uuid.UUID(str(reply["runner_id"])))
        assert conn is not None
        assert conn.protocol_version == RUNNER_PROTOCOL_VERSION
        assert conn.supports_clone_delete is True
        assert conn.serves(uuid.UUID(project["id"]))


@pytest.mark.parametrize("version", [14])
def test_runner_at_the_minimum_stays_connected_but_gets_no_card_job(client: TestClient, version: int) -> None:
    """Card jobs need protocol 19 (epic 1cc2aba3, D8): a runner at the minimum is still accepted, but the card
    waits in the queue with the outdated-runner notice instead of running."""
    project = make_project(client)
    make_chain(client, project["id"], ("Dev",))
    card = client.post(f"/api/v1/projects/{project['id']}/cards", json={"title": "Fix login"}).json()
    token = issue_token(client)["token"]
    with client.websocket_connect("/ws/runners") as ws:
        _register(ws, token, version, ["acme/demo"])
        assert ws.receive_json()["type"] == "WORKTREE_SYNC"
        moved = client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"}).json()
        assert moved["status"] == "queued"
        assert "Runner desatualizado" in moved["last_error"]
        assert sync_runner(ws) == []


@pytest.mark.parametrize("version", [14])
def test_runner_at_the_minimum_keeps_answering_clone_requests(client: TestClient, version: int) -> None:
    project = make_project(client)
    token = issue_token(client)["token"]
    with client.websocket_connect("/ws/runners") as ws:
        reply = _register(ws, token, version, [])
        runner_id = uuid.UUID(str(reply["runner_id"]))

        async def open_request(session: AsyncSession) -> uuid.UUID:
            request = CloneRequest(
                project_id=uuid.UUID(project["id"]),
                repository_id=uuid.UUID(project["repositories"][0]["id"]),
                runner_id=runner_id,
            )
            session.add(request)
            await session.flush()
            return request.id

        request_id = run_db(open_request)
        base = {"request_id": str(request_id), "project_id": project["repositories"][0]["id"]}
        ws.send_json({"type": "CLONE_PROGRESS", **base, "phase": "Receiving objects", "percent": 50})
        ws.send_json({"type": "CLONE_RESULT", **base, "status": "success", "cloned": True, "path": "/code/demo"})
        sync_runner(ws)

        async def read_request(session: AsyncSession) -> CloneRequest | None:
            return await session.get(CloneRequest, request_id)

        stored = run_db(read_request)
        assert stored is not None
        assert (stored.status, stored.percent) == (CloneStatus.SUCCEEDED, 100)


def test_clone_delete_result_over_the_socket_resolves_the_reserved_future(client: TestClient) -> None:
    project = make_project(client)
    token = issue_token(client)["token"]
    request_id = uuid.uuid4()
    with client.websocket_connect("/ws/runners") as ws:
        reply = _register(ws, token, RUNNER_PROTOCOL_VERSION, [])
        runner_id = uuid.UUID(str(reply["runner_id"]))

        async def reserve(session: AsyncSession) -> asyncio.Future[CloneDeleteResult]:
            conn = manager.get_runner(runner_id)
            assert conn is not None
            return manager.reserve_clone_delete(conn, uuid.UUID(project["id"]), request_id)

        future = run_in_app(client, reserve)
        ws.send_json(
            {
                "type": "CLONE_DELETE_RESULT",
                "request_id": str(request_id),
                "project_id": project["id"],
                "status": "deleted",
            }
        )
        assert sync_runner(ws) == []

        async def wait_result(session: AsyncSession) -> CloneDeleteResult:
            return await asyncio.wait_for(future, 5)

        result = run_in_app(client, wait_result)
        assert (result.request_id, result.status) == (request_id, "deleted")

        # A result nobody waits for is dropped without an error or a session close.
        ws.send_json(
            {
                "type": "CLONE_DELETE_RESULT",
                "request_id": str(uuid.uuid4()),
                "project_id": project["id"],
                "status": "not_found",
            }
        )
        assert sync_runner(ws) == []
