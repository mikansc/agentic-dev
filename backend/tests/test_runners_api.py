"""AD-140: the current user's machines on /runner, and their `max_parallel` (D6, D8, D12, D14)."""

import time
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.services.connection_manager import manager
from tests.conftest import issue_token, machine_online, make_project, runner_online, sync_runner
from tests.test_slot_queue import _dispatches, _project, _running, _status, _waiting


def _mine(client: TestClient) -> list[dict[str, Any]]:
    response = client.get("/api/v1/runners/me")
    assert response.status_code == 200, response.text
    runners: list[dict[str, Any]] = response.json()["runners"]
    return runners


def test_without_a_machine_the_list_is_empty(client: TestClient) -> None:
    assert _mine(client) == []


def test_an_online_machine_shows_its_name_projects_limit_and_jobs(client: TestClient) -> None:
    project = make_project(client, name="Demo")
    with runner_online(client, project, "laptop da Ana"):
        [runner] = _mine(client)
    assert runner["name"] == "laptop da Ana"
    assert runner["online"] is True
    assert runner["projects"] == [{"id": project["id"], "name": "Demo"}]
    assert runner["max_parallel"] == 2
    assert runner["active_jobs"] == 0
    assert runner["last_seen_at"] is not None


def test_the_machine_stays_listed_offline_with_its_last_contact(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project):
        pass
    [runner] = _mine(client)
    assert runner["online"] is False
    assert runner["last_seen_at"] is not None
    # The projects it reported last time are still shown.
    assert [p["id"] for p in runner["projects"]] == [project["id"]]
    assert runner["active_jobs"] == 0


def test_a_silent_session_is_offline_past_the_heartbeat_timeout(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project):
        [conn] = manager.runners_for(uuid.UUID(project["id"]))
        # Last message 31 s ago: the monitor has not dropped it yet, but it is no longer online (D14).
        conn.last_seen = time.monotonic() - 31
        [runner] = _mine(client)
        assert runner["online"] is False


def test_running_jobs_count_against_the_limit(client: TestClient) -> None:
    project = _project(client, 2)
    with runner_online(client, project) as ws:
        _running(client, ws, project["id"])
        [runner] = _mine(client)
    assert runner["active_jobs"] == 1


def test_another_users_machines_are_never_listed(client: TestClient, login_as: Any) -> None:
    project = make_project(client)
    other, _ = login_as()
    token = issue_token(other)["token"]
    with runner_online(client, project), machine_online(other, token, "pc do Bruno", sync=False):
        assert [r["name"] for r in _mine(client)] == ["dev-laptop"]
        assert [r["name"] for r in _mine(other)] == ["pc do Bruno"]


@pytest.mark.parametrize("value", [1, 8])
def test_the_limit_accepts_one_to_eight(client: TestClient, value: int) -> None:
    project = make_project(client)
    with runner_online(client, project):
        pass
    [runner] = _mine(client)
    response = client.patch(f"/api/v1/runners/{runner['id']}", json={"max_parallel": value})
    assert response.status_code == 200, response.text
    assert response.json()["max_parallel"] == value
    assert _mine(client)[0]["max_parallel"] == value


@pytest.mark.parametrize("value", [0, 9])
def test_the_limit_refuses_values_outside_one_to_eight(client: TestClient, value: int) -> None:
    project = make_project(client)
    with runner_online(client, project):
        pass
    [runner] = _mine(client)
    response = client.patch(f"/api/v1/runners/{runner['id']}", json={"max_parallel": value})
    assert response.status_code == 422
    assert _mine(client)[0]["max_parallel"] == 2


def test_another_users_machine_is_not_found(client: TestClient, login_as: Any) -> None:
    project = make_project(client)
    with runner_online(client, project):
        pass
    [runner] = _mine(client)
    other, _ = login_as()
    assert other.patch(f"/api/v1/runners/{runner['id']}", json={"max_parallel": 4}).status_code == 404
    assert client.patch(f"/api/v1/runners/{uuid.uuid4()}", json={"max_parallel": 4}).status_code == 404
    assert _mine(client)[0]["max_parallel"] == 2


def test_the_machine_follows_the_new_limit_without_reconnecting_and_the_queue_drains(client: TestClient) -> None:
    project = _project(client, 1)
    with runner_online(client, project) as ws:
        _running(client, ws, project["id"])
        waiting = _waiting(client, ws, project["id"], "Second")
        [runner] = _mine(client)

        response = client.patch(f"/api/v1/runners/{runner['id']}", json={"max_parallel": 2})
        assert response.status_code == 200, response.text

        received = sync_runner(ws)
        assert received[0] == {"type": "RUNNER_CONFIG", "max_parallel": 2}
        [dispatch] = _dispatches(received)
        assert dispatch["task_id"] == waiting["id"]
        assert _status(client, waiting) == "running"
        assert response.json()["active_jobs"] == 2


def test_the_owner_rescans_the_machine_and_it_verifies_the_served_projects(client: TestClient) -> None:
    """D5 (epic 2866c246): "Verificar agora" on the machine sends the projects it serves, to measure them."""
    project = make_project(client)
    with runner_online(client, project) as ws:
        [runner] = _mine(client)
        response = client.post(f"/api/v1/runners/{runner['id']}/rescan")
        assert response.status_code == 202, response.text
        assert (response.json()["id"], response.json()["online"]) == (runner["id"], True)
        assert sync_runner(ws) == [
            {
                "type": "RUNNER_RESCAN",
                "projects": [{"project_id": project["id"], "repo_url": project["repo_url"]}],
            }
        ]


def test_rescan_of_an_offline_or_unknown_machine_is_refused(client: TestClient) -> None:
    project = make_project(client)
    assert client.post(f"/api/v1/runners/{uuid.uuid4()}/rescan").status_code == 404
    with runner_online(client, project):
        [runner] = _mine(client)
    response = client.post(f"/api/v1/runners/{runner['id']}/rescan")
    assert response.status_code == 409 and response.json()["code"] == "runner_offline"


def test_another_users_machine_cannot_be_rescanned(client: TestClient, login_as: Any) -> None:
    """RNF-02: nothing reaches another user's machine."""
    make_project(client)
    other, _ = login_as()
    token = issue_token(other)["token"]
    with machine_online(other, token, "theirs", sync=False) as ws:
        [theirs] = other.get("/api/v1/runners/me").json()["runners"]
        response = client.post(f"/api/v1/runners/{theirs['id']}/rescan")
        assert response.status_code == 403 and response.json()["code"] == "forbidden"
        assert sync_runner(ws) == []
