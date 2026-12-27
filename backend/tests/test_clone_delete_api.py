"""DELETE of a project's clone on a machine (epic 2866c246, D2, D3, D4, RF-01, RF-03, RF-04).

The route answers only the machine's owner, waits for the runner's correlated CLONE_DELETE_RESULT and maps
every outcome to a deterministic HTTP response. The runner is a fake WebSocket; the DELETE runs in a thread so
the test can answer it while the request waits.
"""

import threading
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CloneRequest, CloneStatus, RunnerRepoStat
from app.schemas.ws_messages import RUNNER_PROTOCOL_VERSION
from app.services import clones
from app.services.connection_manager import manager
from tests.conftest import (
    issue,
    issue_token,
    machine_online,
    make_epic,
    make_epic_cards,
    make_project,
    register_runner,
    repo_slug,
    run_db,
    sync_runner,
)

TIMEOUT = 5.0


def _delete(
    client: TestClient, project: dict[str, Any], runner_id: str, body: dict[str, Any] | None = None
) -> Any:
    # httpx2's TestClient.delete does not take `json`; the generic request does.
    return client.request("DELETE", f"/api/v1/projects/{project['id']}/clones/{runner_id}", json=body)


def _delete_in_thread(
    client: TestClient, project: dict[str, Any], runner_id: str, body: dict[str, Any] | None = None
) -> tuple[threading.Thread, list[Any]]:
    """Runs the DELETE while this thread answers the runner's CLONE_DELETE (the request blocks on the Future)."""
    holder: list[Any] = []

    def call() -> None:
        try:
            holder.append(_delete(client, project, runner_id, body))
        except Exception as exc:  # noqa: BLE001 - surfaced by the assertion below
            holder.append(exc)

    thread = threading.Thread(target=call)
    thread.start()
    return thread, holder


def _join(thread: threading.Thread, holder: list[Any]) -> Any:
    thread.join(TIMEOUT)
    assert not thread.is_alive(), "DELETE did not return"
    assert holder, "DELETE produced no response"
    return holder[0]


def _receive_delete(runner: Any) -> dict[str, Any]:
    message = runner.receive_json()
    assert message["type"] == "CLONE_DELETE", message
    return dict(message)


def _register_protocol(ws: Any, token: str, project: dict[str, Any], version: int) -> str:
    """A runner the platform records as `version`, serving the project with its WORKTREE_SYNC consumed.

    The minimum is now 14, so a pre-v11 machine is only reachable by simulating `version` on a fresh,
    minimum-protocol connection (the API reads the live connection's `supports_clone_delete`)."""
    ws.send_json(
        {
            "type": "RUNNER_REGISTER",
            "token": token,
            "runner_name": f"v{version}",
            "system_info": {"os": "darwin", "root_dir": "/home/dev/code"},
            "repos": [repo_slug(project["repo_url"])],
            "protocol_version": RUNNER_PROTOCOL_VERSION,
        }
    )
    reply = ws.receive_json()
    assert reply["type"] == "RUNNER_REGISTERED", reply
    assert ws.receive_json()["type"] == "WORKTREE_SYNC"
    conn = manager.get_runner(uuid.UUID(str(reply["runner_id"])))
    assert conn is not None
    conn.protocol_version = version
    return str(reply["runner_id"])


def _result(sent: dict[str, Any], status: str, **extra: Any) -> dict[str, Any]:
    return {
        "type": "CLONE_DELETE_RESULT",
        "request_id": sent["request_id"],
        "project_id": sent["project_id"],
        "repository_id": sent.get("repository_id"),
        "status": status,
        **extra,
    }


def _clones(client: TestClient, project: dict[str, Any]) -> list[dict[str, Any]]:
    response = client.get(f"/api/v1/projects/{project['id']}/clones")
    assert response.status_code == 200, response.text
    return list(response.json()["machines"])


def _next_of(ws: Any, kind: str) -> dict[str, Any]:
    while (message := ws.receive_json())["type"] != kind:
        pass
    return dict(message)


def _stored_stat(runner_id: str, repository_id: str) -> RunnerRepoStat | None:
    async def work(session: AsyncSession) -> RunnerRepoStat | None:
        return await session.get(RunnerRepoStat, (uuid.UUID(runner_id), uuid.UUID(repository_id)))

    return run_db(work)


def _stat(runner_id: str, repository_id: str) -> None:
    async def work(session: AsyncSession) -> None:
        session.add(RunnerRepoStat(runner_id=uuid.UUID(runner_id), repository_id=uuid.UUID(repository_id), size_bytes=1))

    run_db(work)


def test_the_owner_deletes_a_clean_clone_and_the_row_shows_it_not_cloned(client: TestClient) -> None:
    project = make_project(client)
    repo_id = project["repositories"][0]["id"]
    with machine_online(client, project["runner_token"], "laptop") as runner:
        [machine] = _clones(client, project)
        runner_id = machine["runner_id"]
        assert machine["cloned"] is True and machine["can_delete"] is True
        assert machine["repo_name"] == "demo"
        _stat(runner_id, repo_id)

        with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
            browser.receive_json()
            thread, holder = _delete_in_thread(client, project, runner_id)
            sent = _receive_delete(runner)
            assert sent["repo_url"] == project["repo_url"] and sent["force"] is False
            runner.send_json(_result(sent, "deleted"))
            response = _join(thread, holder)
            assert response.status_code == 200, response.text
            row = response.json()
            assert (row["cloned"], row["can_clone"], row["can_delete"]) == (False, True, False)
            assert row["repo_name"] == "demo" and row["size_bytes"] is None
            event = _next_of(browser, "CLONE_STATE")
            assert event["machine"]["cloned"] is False
            status = _next_of(browser, "RUNNER_STATUS")
            assert (status["project_id"], status["online"]) == (project["id"], False)
        assert _stored_stat(runner_id, repo_id) is None
        assert _clones(client, project)[0]["cloned"] is False


def test_not_found_also_returns_200_and_cleans_the_state(client: TestClient) -> None:
    project = make_project(client)
    repo_id = project["repositories"][0]["id"]
    with machine_online(client, project["runner_token"], "laptop") as runner:
        [machine] = _clones(client, project)
        _stat(machine["runner_id"], repo_id)
        thread, holder = _delete_in_thread(client, project, machine["runner_id"])
        runner.send_json(_result(_receive_delete(runner), "not_found"))
        response = _join(thread, holder)
    assert response.status_code == 200, response.text
    assert response.json()["cloned"] is False
    assert _stored_stat(machine["runner_id"], repo_id) is None


def test_the_runner_git_pending_block_returns_409_and_force_needs_the_name(client: TestClient) -> None:
    project = make_project(client)
    issues = [
        {
            "path": "/home/dev/code/demo",
            "scope": "clone",
            "dirty": True,
            "unpushed_branches": ["feature/x"],
            "stash_count": 1,
        }
    ]
    with machine_online(client, project["runner_token"], "laptop") as runner:
        [machine] = _clones(client, project)
        runner_id = machine["runner_id"]

        thread, holder = _delete_in_thread(client, project, runner_id)
        first = _receive_delete(runner)
        runner.send_json(_result(first, "blocked_git_pending", git_issues=issues))
        blocked = _join(thread, holder)
        assert blocked.status_code == 409 and blocked.json()["code"] == "clone_git_pending"
        assert blocked.json()["git_issues"] == issues
        assert _clones(client, project)[0]["cloned"] is True

        # Wrong or missing confirm_name: 422 without reaching the machine.
        assert _delete(client, project, runner_id, {"force": True, "confirm_name": "nope"}).status_code == 422
        missing = _delete(client, project, runner_id, {"force": True})
        assert missing.status_code == 422 and missing.json()["code"] == "confirm_name_mismatch"
        assert sync_runner(runner) == []

        # The right name proceeds with force=true.
        thread, holder = _delete_in_thread(client, project, runner_id, {"force": True, "confirm_name": "demo"})
        forced = _receive_delete(runner)
        assert forced["force"] is True
        runner.send_json(_result(forced, "deleted"))
        done = _join(thread, holder)
        assert done.status_code == 200, done.text
        assert done.json()["cloned"] is False


def test_active_jobs_from_the_runner_are_a_409_with_the_list(client: TestClient) -> None:
    project = make_project(client)
    jobs = [{"job_id": str(uuid.uuid4()), "kind": "card", "label": "Card em execução"}]
    with machine_online(client, project["runner_token"], "laptop") as runner:
        [machine] = _clones(client, project)
        thread, holder = _delete_in_thread(client, project, machine["runner_id"])
        runner.send_json(_result(_receive_delete(runner), "blocked_active_jobs", active_jobs=jobs))
        response = _join(thread, holder)
    assert response.status_code == 409 and response.json()["code"] == "clone_active_jobs"
    assert response.json()["active_jobs"] == jobs


def test_a_runner_error_is_a_502(client: TestClient) -> None:
    project = make_project(client)
    with machine_online(client, project["runner_token"], "laptop") as runner:
        [machine] = _clones(client, project)
        thread, holder = _delete_in_thread(client, project, machine["runner_id"])
        runner.send_json(_result(_receive_delete(runner), "error", message="permission denied"))
        response = _join(thread, holder)
    assert response.status_code == 502 and response.json()["code"] == "clone_delete_failed"
    assert response.json()["detail"] == "permission denied"


def test_a_timeout_is_a_504_and_a_late_result_does_not_break_the_session(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = make_project(client)
    monkeypatch.setattr(clones, "CLONE_DELETE_TIMEOUT_SECONDS", 0.05)
    with machine_online(client, project["runner_token"], "laptop") as runner:
        [machine] = _clones(client, project)
        thread, holder = _delete_in_thread(client, project, machine["runner_id"])
        sent = _receive_delete(runner)
        response = _join(thread, holder)
        assert response.status_code == 504 and response.json()["code"] == "clone_delete_timeout"
        # The late result is orphaned, not a protocol error, and the session stays usable.
        runner.send_json(_result(sent, "deleted"))
        assert sync_runner(runner) == []


def test_another_users_machine_is_403_and_nothing_is_sent(client: TestClient, login_as: Any) -> None:
    project = make_project(client)
    _, other = login_as()
    _, other_token = issue(other.id, scope="runner")
    with client.websocket_connect("/ws/runners") as runner:
        runner_id = register_runner(runner, other_token, "theirs", sync=False)["runner_id"]
        response = _delete(client, project, runner_id)
        assert response.status_code == 403 and response.json()["code"] == "forbidden"
        assert sync_runner(runner) == []


def test_an_offline_machine_is_409(client: TestClient) -> None:
    project = make_project(client)
    token = issue_token(client)["token"]
    with client.websocket_connect("/ws/runners") as runner:
        runner_id = register_runner(runner, token, "laptop", sync=False)["runner_id"]
    response = _delete(client, project, runner_id)
    assert response.status_code == 409 and response.json()["code"] == "runner_offline"


def test_a_v10_machine_is_409_runner_outdated(client: TestClient) -> None:
    project = make_project(client)
    with client.websocket_connect("/ws/runners") as runner:
        runner_id = _register_protocol(runner, project["runner_token"], project, 10)
        response = _delete(client, project, runner_id)
        assert response.status_code == 409 and response.json()["code"] == "runner_outdated"
        assert sync_runner(runner) == []


def test_can_delete_requires_an_online_v11_machine(client: TestClient) -> None:
    project = make_project(client)
    with client.websocket_connect("/ws/runners") as runner:
        _register_protocol(runner, project["runner_token"], project, 10)
        [old] = _clones(client, project)
        assert (old["cloned"], old["online"], old["can_delete"], old["repo_name"]) == (
            True,
            True,
            False,
            "demo",
        )
    # Offline, the clone is still known from the stored state but cannot be deleted.
    [offline] = _clones(client, project)
    assert (offline["cloned"], offline["online"], offline["can_delete"]) == (True, False, False)


def test_deleting_a_clone_keeps_the_epic_and_its_cards(client: TestClient) -> None:
    """Acceptance: the deletion removes the clone, never history, cards or epics."""
    project = make_project(client)
    epic = make_epic(client, project["id"])
    [card] = make_epic_cards(client, project["id"], epic["id"], ["História"])
    with machine_online(client, project["runner_token"], "laptop") as runner:
        [machine] = _clones(client, project)
        thread, holder = _delete_in_thread(client, project, machine["runner_id"])
        runner.send_json(_result(_receive_delete(runner), "deleted"))
        response = _join(thread, holder)

    assert response.status_code == 200, response.text
    assert client.get(f"/api/v1/projects/{project['id']}/epics/{epic['id']}").status_code == 200
    assert client.get(f"/api/v1/cards/{card['id']}").status_code == 200


def test_a_clone_in_flight_is_409(client: TestClient) -> None:
    project = make_project(client)
    with machine_online(client, project["runner_token"], "laptop") as runner:
        [machine] = _clones(client, project)

        async def work(session: AsyncSession) -> None:
            session.add(
                CloneRequest(
                    project_id=uuid.UUID(project["id"]),
                    repository_id=uuid.UUID(project["repositories"][0]["id"]),
                    runner_id=uuid.UUID(machine["runner_id"]),
                    status=CloneStatus.CLONING,
                )
            )

        run_db(work)
        response = _delete(client, project, machine["runner_id"])
        assert response.status_code == 409 and response.json()["code"] == "clone_in_progress"
        assert sync_runner(runner) == []


def test_unknown_project_or_machine_is_404(client: TestClient) -> None:
    project = make_project(client)
    assert _delete(client, project, str(uuid.uuid4())).status_code == 404
    token = issue_token(client)["token"]
    with client.websocket_connect("/ws/runners") as runner:
        runner_id = register_runner(runner, token, "laptop", sync=False)["runner_id"]
        missing = client.request("DELETE", f"/api/v1/projects/{uuid.uuid4()}/clones/{runner_id}")
        assert missing.status_code == 404
