"""Protocol v16: repository-scoped messages, v14/v15 compatibility, and multi-repo runner_outdated (D3)."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.schemas.ws_messages import (
    MIN_RUNNER_PROTOCOL_VERSION,
    RUNNER_PROTOCOL_VERSION,
    JobDispatch,
    RunnerRescan,
    RunnerRescanProject,
    runner_message_adapter,
)
from app.services.connection_manager import RunnerConnection, translate_for_runner
from tests.conftest import make_chain, make_idea, make_project, simulate_protocol, sync_runner


class _NullSocket:
    async def send_json(self, data: Any) -> None:
        pass

    async def close(self, code: int = 1000, reason: str | None = None) -> None:
        pass


def _conn(protocol_version: int) -> RunnerConnection:
    return RunnerConnection(
        socket=_NullSocket(),
        runner_id=uuid.uuid4(),
        owner_id=uuid.uuid4(),
        token_id=uuid.uuid4(),
        name="m",
        protocol_version=protocol_version,
    )


def test_protocol_version_constants() -> None:
    assert RUNNER_PROTOCOL_VERSION == 20
    assert MIN_RUNNER_PROTOCOL_VERSION == 19


def test_translate_for_runner_v16_keeps_repository_id_and_repositories() -> None:
    project_id, repo_id = uuid.uuid4(), uuid.uuid4()
    job = JobDispatch(
        project_id=project_id,
        repository_id=repo_id,
        repo_url="https://github.com/acme/demo",
        task_id=uuid.uuid4(),
        job_id=uuid.uuid4(),
        column="doing",
        branch_name="feat/x",
        base_branch="main",
        title="T",
        description="D",
        steps=[],
    )
    payload_v16 = translate_for_runner(_conn(16), job)
    assert payload_v16["project_id"] == str(project_id)
    assert payload_v16["repository_id"] == str(repo_id)

    rescan = RunnerRescan(repositories=[RunnerRescanProject(repository_id=repo_id, repo_url="https://github.com/acme/demo")])
    rescan_v16 = translate_for_runner(_conn(16), rescan)
    assert rescan_v16["repositories"] == [{"project_id": None, "repository_id": str(repo_id), "repo_url": "https://github.com/acme/demo"}]


def test_translate_for_runner_v15_maps_repository_id_to_project_id() -> None:
    project_id, repo_id = uuid.uuid4(), uuid.uuid4()
    job = JobDispatch(
        project_id=project_id,
        repository_id=repo_id,
        repo_url="https://github.com/acme/demo",
        task_id=uuid.uuid4(),
        job_id=uuid.uuid4(),
        column="doing",
        branch_name="feat/x",
        base_branch="main",
        title="T",
        description="D",
        steps=[],
    )
    payload_v15 = translate_for_runner(_conn(15), job)
    assert payload_v15["project_id"] == str(repo_id)
    assert "repository_id" not in payload_v15

    rescan = RunnerRescan(repositories=[RunnerRescanProject(repository_id=repo_id, repo_url="https://github.com/acme/demo")])
    rescan_v14 = translate_for_runner(_conn(14), rescan)
    assert rescan_v14["projects"] == [{"project_id": str(repo_id), "repo_url": "https://github.com/acme/demo"}]
    assert "repositories" not in rescan_v14


def test_runner_message_adapter_accepts_v16_and_v15_repo_stats() -> None:
    repo_id = uuid.uuid4()
    v16 = runner_message_adapter.validate_python(
        {
            "type": "REPO_STATS",
            "repository_id": str(repo_id),
            "size_bytes": 100,
            "measured_at": "2026-12-20T00:00:00Z",
        }
    )
    assert v16.resolved_repository_id == repo_id  # type: ignore[union-attr]

    v15 = runner_message_adapter.validate_python(
        {
            "type": "REPO_STATS",
            "project_id": str(repo_id),
            "size_bytes": 100,
            "measured_at": "2026-12-20T00:00:00Z",
        }
    )
    assert v15.resolved_repository_id == repo_id  # type: ignore[union-attr]


@pytest.mark.usefixtures("card_jobs_to_any_runner")
def test_v15_runner_executes_card_in_multi_repo_project(client: TestClient) -> None:
    project = make_project(
        client,
        repositories=[
            {"repo_url": "https://github.com/acme/api"},
            {"repo_url": "https://github.com/acme/web"},
        ],
    )
    repo_id = project["repositories"][0]["id"]
    make_chain(client, project["id"], ("Dev",))
    card = client.post(
        f"/api/v1/projects/{project['id']}/cards",
        json={"title": "Card", "repository_id": repo_id},
    ).json()

    with client.websocket_connect("/ws/runners") as ws:
        ws.send_json(
            {
                "type": "RUNNER_REGISTER",
                "token": project["runner_token"],
                "runner_name": "v15-machine",
                "repos": ["acme/api"],
                "protocol_version": RUNNER_PROTOCOL_VERSION,
            }
        )
        reply = ws.receive_json()
        assert reply["type"] == "RUNNER_REGISTERED"
        simulate_protocol(reply["runner_id"], 15)
        sync_runner(ws)

        moved = client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        assert moved.status_code == 200
        msgs = sync_runner(ws)
        [dispatch] = [m for m in msgs if m["type"] == "JOB_DISPATCH"]
        assert dispatch["project_id"] == repo_id
        assert "repository_id" not in dispatch


def test_multi_repo_discover_with_only_v15_runner_fails_with_runner_outdated(client: TestClient) -> None:
    project = make_project(
        client,
        repositories=[
            {"repo_url": "https://github.com/acme/api"},
            {"repo_url": "https://github.com/acme/web"},
        ],
    )

    with client.websocket_connect("/ws/runners") as ws:
        ws.send_json(
            {
                "type": "RUNNER_REGISTER",
                "token": project["runner_token"],
                "runner_name": "v15-machine",
                "repos": ["acme/api", "acme/web"],
                "protocol_version": RUNNER_PROTOCOL_VERSION,
            }
        )
        reply = ws.receive_json()
        assert reply["type"] == "RUNNER_REGISTERED"
        simulate_protocol(reply["runner_id"], 15)
        sync_runner(ws)

        # Registering does not run the agent, so the outdated runner only blocks the conversation (D1).
        registered = client.post(f"/api/v1/projects/{project['id']}/ideas", json={"text": "Ideia multi-repo"})
        assert registered.status_code == 201 and registered.json()["status"] == "awaiting"
        idea = make_idea(client, project["id"], "Ideia multi-repo", dispatch=False)
        resp = client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "Mais"})
        assert resp.status_code == 409
        assert resp.json()["code"] == "runner_outdated"
