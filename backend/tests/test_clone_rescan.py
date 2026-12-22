"""“Verificar agora” (epic 3a00a718, RF-26, RF-27, D5, D11): RUNNER_RESCAN to the user's machine, and the clone
made by hand that RUNNER_REPOS then reports."""

from typing import Any

from fastapi.testclient import TestClient

from app.models import CloneStatus
from tests.conftest import issue, issue_token, machine_online, make_project, register_runner, repo_slug, sync_runner
from tests.test_clone_confirmation_api import pending, refuse
from tests.test_dispatch_requester import _card, _dispatches, _move, _project
from tests.test_waiting_clone import card_of, clone_requests, next_of, no_clone_machine


def _rescan(client: TestClient, project: dict[str, Any], runner_id: str) -> Any:
    return client.post(f"/api/v1/projects/{project['id']}/clones/{runner_id}/rescan")


def _rescan_message(project: dict[str, Any]) -> dict[str, Any]:
    """v16 (AD-360): the repository goes with RUNNER_RESCAN, so its clone is verified and measured."""
    return {
        "type": "RUNNER_RESCAN",
        "projects": [],
        "repositories": [
            {
                "project_id": project["id"],
                "repository_id": project["repositories"][0]["id"],
                "repo_url": project["repo_url"],
            }
        ],
    }


def test_rescan_sends_runner_rescan_to_the_machine(client: TestClient) -> None:
    project = make_project(client)
    token = issue_token(client)["token"]
    with client.websocket_connect("/ws/runners") as runner:
        runner_id = register_runner(runner, token, "laptop", sync=False)["runner_id"]
        response = _rescan(client, project, runner_id)
        assert response.status_code == 202, response.text
        row = response.json()
        assert (row["runner_id"], row["cloned"]) == (runner_id, False)
        assert sync_runner(runner) == [_rescan_message(project)]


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


def _cloned_by_hand(client: TestClient, project: dict[str, Any], runner: Any, runner_id: str) -> list[dict[str, Any]]:
    """"Verificar agora" after a clone made by hand: the runner answers RUNNER_RESCAN with the clone in RUNNER_REPOS."""
    assert _rescan(client, project, runner_id).status_code == 202
    assert sync_runner(runner) == [_rescan_message(project)]
    runner.send_json({"type": "RUNNER_REPOS", "repos": [repo_slug(project["repo_url"])]})
    return sync_runner(runner)


def test_a_clone_by_hand_ends_the_pending_request_in_every_tab_and_the_card_goes_on(client: TestClient) -> None:
    """RF-27, CA-11: the request waiting for the confirmation ends without any CLONE_REQUEST, the modal closes in
    every open tab and the card waiting for the clone is dispatched."""
    project = _project(client)
    with machine_online(client, no_clone_machine(client), "laptop", sync=False) as runner:
        card = _card(client, project["id"])
        assert _move(client, card)["status"] == "waiting_clone"
        request = pending(client, project)
        assert request is not None
        runner_id = request["runner_id"]
        with client.websocket_connect("/ws/clients") as tab1, client.websocket_connect("/ws/clients") as tab2:
            tab1.receive_json()
            tab2.receive_json()
            messages = _cloned_by_hand(client, project, runner, runner_id)
            for tab in (tab1, tab2):
                event = next_of(tab, "CLONE_REQUEST_STATE")
                assert event["request_id"] == request["request_id"]
                assert (event["status"], event["confirmation"]) == ("succeeded", None)
        assert not [m for m in messages if m["type"] == "CLONE_REQUEST"]
        assert [d["task_id"] for d in _dispatches(messages)] == [card["id"]]
        assert card_of(client, card)["status"] == "running"
    assert pending(client, project) is None
    assert [r.status for r in clone_requests(project)] == [CloneStatus.SUCCEEDED]


def test_after_a_refusal_the_retry_goes_on_with_a_clone_by_hand(client: TestClient) -> None:
    """CA-11: a refused clone fails the card; its retry waits again, and the clone made by hand lets it go on."""
    project = _project(client)
    with machine_online(client, no_clone_machine(client), "laptop", sync=False) as runner:
        card = _card(client, project["id"])
        _move(client, card)
        first = pending(client, project)
        assert first is not None
        assert refuse(client, project, first["request_id"]).status_code == 200
        assert card_of(client, card)["status"] == "failed"
        assert client.post(f"/api/v1/cards/{card['id']}/retry").status_code == 200
        assert card_of(client, card)["status"] == "waiting_clone"
        second = pending(client, project)
        assert second is not None and second["request_id"] != first["request_id"]
        messages = _cloned_by_hand(client, project, runner, second["runner_id"])
        assert [d["task_id"] for d in _dispatches(messages)] == [card["id"]]
    assert [r.status for r in clone_requests(project)] == [CloneStatus.REFUSED, CloneStatus.SUCCEEDED]


def test_a_clone_reported_by_a_rescan_also_ends_the_request(client: TestClient) -> None:
    """CA-12: without any click, a RUNNER_REPOS sent by a rescan does the same."""
    project = _project(client)
    with machine_online(client, no_clone_machine(client), "laptop", sync=False) as runner:
        card = _card(client, project["id"])
        _move(client, card)
        assert pending(client, project) is not None
        runner.send_json({"type": "RUNNER_REPOS", "repos": [repo_slug(project["repo_url"])]})
        assert [d["task_id"] for d in _dispatches(sync_runner(runner))] == [card["id"]]
    assert [r.status for r in clone_requests(project)] == [CloneStatus.SUCCEEDED]
