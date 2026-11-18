"""“Verificar agora” (epic 3a00a718, RF-26, RF-27, D5, D11): RUNNER_RESCAN to the user's machine, and the clone
made by hand that RUNNER_REPOS then reports."""

from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import issue, issue_token, make_project, register_runner, sync_runner


def _rescan(client: TestClient, project: dict[str, Any], runner_id: str) -> Any:
    return client.post(f"/api/v1/projects/{project['id']}/clones/{runner_id}/rescan")


def test_rescan_sends_runner_rescan_to_the_machine(client: TestClient) -> None:
    project = make_project(client)
    token = issue_token(client)["token"]
    with client.websocket_connect("/ws/runners") as runner:
        runner_id = register_runner(runner, token, "laptop", sync=False)["runner_id"]
        response = _rescan(client, project, runner_id)
        assert response.status_code == 202, response.text
        row = response.json()
        assert (row["runner_id"], row["cloned"]) == (runner_id, False)
        assert sync_runner(runner) == [{"type": "RUNNER_RESCAN"}]


def test_rescan_of_another_users_machine_is_refused(client: TestClient, login_as: Any) -> None:
    """RNF-02: nothing reaches another user's machine."""
    project = make_project(client)
    _, other = login_as()
    _, other_token = issue(other.id, scope="runner")
    with client.websocket_connect("/ws/runners") as runner:
        runner_id = register_runner(runner, other_token, "theirs", sync=False)["runner_id"]
        response = _rescan(client, project, runner_id)
        assert response.status_code == 403 and response.json()["code"] == "forbidden"
        assert sync_runner(runner) == []


def test_rescan_of_an_unknown_or_offline_machine_is_refused(client: TestClient) -> None:
    project = make_project(client)
    assert _rescan(client, project, "00000000-0000-0000-0000-000000000000").status_code == 404
    token = issue_token(client)["token"]
    with client.websocket_connect("/ws/runners") as runner:
        runner_id = register_runner(runner, token, "laptop", sync=False)["runner_id"]
    offline = _rescan(client, project, runner_id)
    assert offline.status_code == 409 and offline.json()["code"] == "runner_offline"
