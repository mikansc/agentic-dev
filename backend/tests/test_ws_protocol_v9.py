"""Protocol v9: clone messages and repository stats (epic 3a00a718, D5, D13, RF-35)."""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.websockets import WebSocketDisconnect

from app.api.websocket import RUNNER_OUTDATED_DETAIL, WS_RUNNER_OUTDATED
from app.models import CloneRequest, CloneStatus, RunnerRepoStat
from app.schemas.ws_messages import (
    RUNNER_PROTOCOL_VERSION,
    CloneProgress,
    CloneRequestMsg,
    CloneResult,
    RepoStats,
    runner_message_adapter,
)
from tests.conftest import issue_token, machine_online, make_project, run_db, sync_runner


def test_protocol_is_at_least_9() -> None:
    assert RUNNER_PROTOCOL_VERSION >= 9


def test_v8_runner_is_told_to_upgrade_and_closed_with_4426(client: TestClient) -> None:
    token = issue_token(client)["token"]
    with client.websocket_connect("/ws/runners") as ws:
        ws.send_json({"type": "RUNNER_REGISTER", "token": token, "runner_name": "old", "protocol_version": 8})
        error = ws.receive_json()
        assert error == {"type": "ERROR", "detail": RUNNER_OUTDATED_DETAIL}
        assert "Atualize o agentic-runner" in error["detail"] and "agentic-runner setup" in error["detail"]
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == WS_RUNNER_OUTDATED == 4426


def test_clone_request_carries_no_credential() -> None:
    message = CloneRequestMsg(
        request_id=uuid.uuid4(), project_id=uuid.uuid4(), repo_url="https://github.com/acme/demo"
    ).model_dump(mode="json")
    assert set(message) == {"type", "request_id", "project_id", "repository_id", "repo_url", "attempt"}
    assert message["type"] == "CLONE_REQUEST" and message["attempt"] == 1


def test_runner_messages_parse() -> None:
    request_id, project_id = str(uuid.uuid4()), str(uuid.uuid4())
    progress = runner_message_adapter.validate_python(
        {"type": "CLONE_PROGRESS", "request_id": request_id, "project_id": project_id, "phase": "Receiving objects", "percent": 42}
    )
    assert isinstance(progress, CloneProgress) and progress.percent == 42
    result = runner_message_adapter.validate_python(
        {"type": "CLONE_RESULT", "request_id": request_id, "project_id": project_id, "status": "success", "cloned": True}
    )
    assert isinstance(result, CloneResult) and result.cloned
    stats = runner_message_adapter.validate_python(
        {"type": "REPO_STATS", "project_id": project_id, "size_bytes": 1024, "measured_at": "2026-11-17T12:00:00Z"}
    )
    assert isinstance(stats, RepoStats) and stats.size_bytes == 1024
    # The checkout is optional (D15): an older runner sends only the size.
    assert (stats.dirty, stats.branch) == (None, None)
    checkout = runner_message_adapter.validate_python(
        {
            "type": "REPO_STATS",
            "project_id": project_id,
            "size_bytes": 1,
            "measured_at": "2026-11-17T12:00:00Z",
            "dirty": True,
            "branch": "feature/x",
        }
    )
    assert isinstance(checkout, RepoStats) and (checkout.dirty, checkout.branch) == (True, "feature/x")
    with pytest.raises(ValueError):
        runner_message_adapter.validate_python(
            {"type": "CLONE_PROGRESS", "request_id": request_id, "project_id": project_id, "percent": 101}
        )


def _add_request(project_id: str, runner_id: str, repository_id: str) -> uuid.UUID:
    async def work(session: AsyncSession) -> uuid.UUID:
        request = CloneRequest(
            project_id=uuid.UUID(project_id),
            repository_id=uuid.UUID(repository_id),
            runner_id=uuid.UUID(runner_id),
        )
        session.add(request)
        await session.flush()
        return request.id

    return run_db(work)


def _get[T](model: type[T], key: Any) -> T | None:
    async def work(session: AsyncSession) -> T | None:
        return await session.get(model, key)

    return run_db(work)


def test_progress_result_and_stats_are_stored(client: TestClient) -> None:
    project = make_project(client)
    token = issue_token(client)["token"]
    with client.websocket_connect("/ws/runners") as ws:
        from tests.conftest import register_runner

        repo_id = project["repositories"][0]["id"]
        runner_id = register_runner(ws, token, "laptop", sync=False)["runner_id"]
        request_id = _add_request(project["id"], runner_id, repo_id)
        base = {"request_id": str(request_id), "repository_id": repo_id}
        ws.send_json({"type": "CLONE_PROGRESS", **base, "phase": "Receiving objects", "percent": 30})
        sync_runner(ws)
        request = _get(CloneRequest, request_id)
        assert request is not None and (request.status, request.phase, request.percent) == (
            CloneStatus.CLONING,
            "Receiving objects",
            30,
        )

        ws.send_json({"type": "CLONE_RESULT", **base, "status": "success", "cloned": True, "path": "/code/demo"})
        ws.send_json(
            {
                "type": "REPO_STATS",
                "repository_id": repo_id,
                "size_bytes": 2048,
                "measured_at": "2026-11-17T12:00:00Z",
                "dirty": True,
                "branch": "main",
            }
        )
        sync_runner(ws)
    request = _get(CloneRequest, request_id)
    assert request is not None and (request.status, request.percent) == (CloneStatus.SUCCEEDED, 100)
    stat = _get(RunnerRepoStat, (uuid.UUID(runner_id), uuid.UUID(repo_id)))
    assert stat is not None and (stat.size_bytes, stat.dirty, stat.branch) == (2048, True, "main")
    assert stat.measured_at is not None and stat.measured_at.replace(tzinfo=UTC) == datetime(2026, 11, 17, 12, tzinfo=UTC)


def test_failure_keeps_category_and_message(client: TestClient) -> None:
    project = make_project(client)
    token = issue_token(client)["token"]
    with machine_online(client, token, "laptop", sync=False) as ws:
        runner_id = _runner_id(token)
        repo_id = project["repositories"][0]["id"]
        request_id = _add_request(project["id"], runner_id, repo_id)
        ws.send_json(
            {
                "type": "CLONE_RESULT",
                "request_id": str(request_id),
                "repository_id": repo_id,
                "status": "failed",
                "category": "destination_conflict",
                "message": "A pasta /code/demo aponta para acme/other",
            }
        )
        sync_runner(ws)
    request = _get(CloneRequest, request_id)
    assert request is not None and (request.status, request.category) == (CloneStatus.FAILED, "destination_conflict")
    assert request.message == "A pasta /code/demo aponta para acme/other"


def _runner_id(token: str) -> str:
    from sqlalchemy import select

    from app.models import Runner
    from app.services import personal_tokens

    async def work(session: AsyncSession) -> str:
        found = await personal_tokens.authenticate(session, token)
        assert found is not None
        runner = await session.scalar(select(Runner).where(Runner.token_id == found[0].id))
        assert runner is not None
        return str(runner.id)

    return run_db(work)
