"""A runner that goes away during a clone (epic 3a00a718, RF-24, RNF-03, CA-14, D10, D18, D19, D21)."""

from typing import Any

from fastapi.testclient import TestClient

from app.models import CloneRequest, CloneStatus
from tests.conftest import machine_online, sync_runner
from tests.test_clone_confirmation_api import confirm, pending
from tests.test_dispatch_requester import _card, _move, _project
from tests.test_waiting_clone import card_of, clone_requests, no_clone_machine
from tests.test_websocket_protocol import wait_for


def _confirmed_but_running(
    client: TestClient, project: dict[str, Any], runner: Any, card: dict[str, Any]
) -> str:
    """A card waiting for the clone, a request confirmed on `runner` and progress reported: `cloning`."""
    _move(client, card)
    request = pending(client, project)
    assert request is not None
    assert confirm(client, project, request["request_id"]).status_code == 200
    [clone] = sync_runner(runner)
    assert clone["type"] == "CLONE_REQUEST"
    runner.send_json(
        {
            "type": "CLONE_PROGRESS",
            "request_id": request["request_id"],
            "project_id": project["id"],
            "phase": "Receiving objects",
            "percent": 40,
        }
    )
    # The heartbeat round-trip guarantees the progress was handled before the machine goes away.
    sync_runner(runner)
    request_id: str = request["request_id"]
    return request_id


def _request_of(project: dict[str, Any], request_id: str) -> CloneRequest:
    by_id = {str(request.id): request for request in clone_requests(project)}
    assert request_id in by_id, sorted(by_id)
    return by_id[request_id]


def test_a_machine_lost_during_the_clone_fails_the_request_and_the_card(client: TestClient) -> None:
    project = _project(client)
    with machine_online(client, no_clone_machine(client), "laptop", sync=False) as runner:
        card = _card(client, project["id"])
        request_id = _confirmed_but_running(client, project, runner, card)
    # The closed socket is released in the application's loop: wait for the loss to be handled.
    wait_for(lambda: card_of(client, card)["status"] == "runner_disconnected")
    lost = _request_of(project, request_id)
    assert (lost.status, lost.category, lost.message) == (
        CloneStatus.FAILED,
        "runner_disconnected",
        "runner desconectado durante o clone",
    )
    assert lost.finished_at is not None
    # The card that waited on it goes to runner_disconnected, not to `waiting_clone` forever (RF-24, CA-14).
    failed = card_of(client, card)
    assert (failed["status"], failed["last_error"]) == ("runner_disconnected", "runner desconectado durante o clone")


def test_when_the_machine_returns_the_row_shows_the_error_and_the_retry_asks_again(client: TestClient) -> None:
    project = _project(client)
    token = no_clone_machine(client)
    with machine_online(client, token, "laptop", sync=False) as runner:
        card = _card(client, project["id"])
        request_id = _confirmed_but_running(client, project, runner, card)
    wait_for(lambda: card_of(client, card)["status"] == "runner_disconnected")
    # Back online, with no clone: the machine's row shows the lost clone and "Clonar" is available (CA-14).
    with machine_online(client, token, "laptop", sync=False) as runner:
        [machine] = client.get(f"/api/v1/projects/{project['id']}/clones").json()["machines"]
        assert machine["online"] is True and machine["cloned"] is False and machine["can_clone"] is True
        assert (machine["clone"]["status"], machine["clone"]["message"]) == (
            "failed",
            "runner desconectado durante o clone",
        )
        # The retry reopens the request and passes through the clone detection again (D10).
        retried = client.post(f"/api/v1/cards/{card['id']}/retry")
        assert retried.status_code == 200, retried.text
        assert retried.json()["status"] == "waiting_clone"
        reopened = pending(client, project)
        assert reopened is not None and reopened["request_id"] != request_id
        # A new clone asks for the confirmation again before going to the machine (RF-06).
        assert confirm(client, project, reopened["request_id"]).status_code == 200
        [clone] = sync_runner(runner)
        assert clone["type"] == "CLONE_REQUEST" and clone["request_id"] == reopened["request_id"]


def test_cards_keep_waiting_while_another_request_of_the_project_is_active(client: TestClient) -> None:
    project = _project(client)
    with machine_online(client, no_clone_machine(client, "a"), "alpha", sync=False) as alpha:
        with machine_online(client, no_clone_machine(client, "b"), "beta", sync=False) as beta:
            card = _card(client, project["id"])
            _move(client, card)
            request = pending(client, project)
            assert request is not None
            machines = {machine["runner_name"]: machine["runner_id"] for machine in request["machines"]}
            assert confirm(client, project, request["request_id"], machines["beta"]).status_code == 200
            [clone] = sync_runner(beta)
            assert clone["type"] == "CLONE_REQUEST"
            beta.send_json(
                {
                    "type": "CLONE_PROGRESS",
                    "request_id": request["request_id"],
                    "project_id": project["id"],
                    "phase": "Receiving objects",
                    "percent": 40,
                }
            )
            sync_runner(beta)
            # A second request of the same project on alpha is active ("Clonar" in its row).
            started = client.post(f"/api/v1/projects/{project['id']}/clones/{machines['alpha']}")
            assert started.status_code == 202, started.text
            [other] = sync_runner(alpha)
            assert other["type"] == "CLONE_REQUEST"
            alpha_request_id = started.json()["clone"]["id"]
        # beta left with its clone in flight, but alpha's request can still deliver the clone: the card keeps
        # waiting (D19).
        wait_for(lambda: _request_of(project, request["request_id"]).status == CloneStatus.FAILED)
        assert _request_of(project, alpha_request_id).status == CloneStatus.PENDING
        assert card_of(client, card)["status"] == "waiting_clone"
    # alpha left too: no request of the project is left, so the card fails as runner_disconnected.
    wait_for(lambda: card_of(client, card)["status"] == "runner_disconnected")
    assert _request_of(project, alpha_request_id).status == CloneStatus.FAILED
