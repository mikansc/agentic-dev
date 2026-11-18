"""Confirming or refusing the clone a dispatch asked for (epic 3a00a718, D9, D10, D11, RF-06 to RF-09, RNF-02)."""

from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import machine_online, register_runner, sync_runner
from tests.test_dispatch_requester import _card, _move, _project
from tests.test_waiting_clone import card_of, clone_requests, next_of, no_clone_machine
from tests.test_websocket_protocol import wait_for


def pending(client: TestClient, project: dict[str, Any]) -> dict[str, Any] | None:
    response = client.get(f"/api/v1/projects/{project['id']}/clone-requests/pending")
    assert response.status_code == 200, response.text
    request: dict[str, Any] | None = response.json()["request"]
    return request


def confirm(client: TestClient, project: dict[str, Any], request_id: str, runner_id: str | None = None) -> Any:
    body = {"runner_id": runner_id} if runner_id else None
    return client.post(f"/api/v1/projects/{project['id']}/clone-requests/{request_id}/confirm", json=body)


def refuse(client: TestClient, project: dict[str, Any], request_id: str) -> Any:
    return client.post(f"/api/v1/projects/{project['id']}/clone-requests/{request_id}/refuse")


def test_confirming_sends_the_clone_to_the_chosen_machine_only(client: TestClient) -> None:
    project = _project(client)
    with (
        machine_online(client, no_clone_machine(client, "a"), "alpha", sync=False) as alpha,
        machine_online(client, no_clone_machine(client, "b"), "beta", sync=False) as beta,
    ):
        assert pending(client, project) is None
        card = _card(client, project["id"])
        _move(client, card)
        request = pending(client, project)
        assert request is not None
        # Two machines online: the modal lists both, the least busy (a tie: by name) pre-selected (RF-06).
        names = {m["runner_name"]: m["runner_id"] for m in request["machines"]}
        assert sorted(names) == ["alpha", "beta"] and request["runner_id"] == names["alpha"]
        with client.websocket_connect("/ws/clients") as browser:
            browser.receive_json()
            response = confirm(client, project, request["request_id"], names["beta"])
            assert response.status_code == 200, response.text
            assert response.json()["status"] == "pending"
            # Every tab of the user closes the modal (D9).
            event = next_of(browser, "CLONE_REQUEST_STATE")
            assert (event["status"], event["confirmation"]) == ("pending", None)
        [clone] = sync_runner(beta)
        assert clone["type"] == "CLONE_REQUEST" and clone["request_id"] == request["request_id"]
        assert "@" not in clone["repo_url"]
        assert sync_runner(alpha) == []
        # The first confirmation wins: a second one changes nothing (D9).
        again = confirm(client, project, request["request_id"], names["alpha"])
        assert again.status_code == 200 and again.json()["status"] == "pending"
        assert sync_runner(alpha) == sync_runner(beta) == []
        assert pending(client, project) is None
    # beta left with the clone in flight: the request fails and the card that waited on it fails too (RF-24).
    wait_for(lambda: card_of(client, card)["status"] == "runner_disconnected")
    failed = card_of(client, card)
    assert (failed["status"], failed["last_error"]) == ("runner_disconnected", "runner desconectado durante o clone")


def test_refusing_fails_the_waiting_cards_and_a_retry_asks_again(client: TestClient) -> None:
    project = _project(client)
    with machine_online(client, no_clone_machine(client), "laptop", sync=False) as runner:
        cards = [_card(client, project["id"], f"Card {n}") for n in range(2)]
        for card in cards:
            _move(client, card)
        request = pending(client, project)
        assert request is not None
        response = refuse(client, project, request["request_id"])
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "refused"
        for card in cards:
            failed = card_of(client, card)
            assert (failed["status"], failed["last_error"]) == ("failed", "Clone recusado pelo usuário")
        assert sync_runner(runner) == []
        # A confirmed request cannot be refused, nor a refused one confirmed.
        assert confirm(client, project, request["request_id"]).status_code == 409
        # The normal retry reopens the request (RF-08).
        retried = client.post(f"/api/v1/cards/{cards[0]['id']}/retry")
        assert retried.status_code == 200, retried.text
        assert retried.json()["status"] == "waiting_clone"
        reopened = pending(client, project)
        assert reopened is not None and reopened["request_id"] != request["request_id"]
    # The machine left before confirming the reopened request: it is cancelled, not left awaiting (D8, D22).
    wait_for(lambda: [r.status for r in clone_requests(project)] == ["refused", "cancelled"])


def test_clonar_in_the_settings_confirms_the_waiting_request(client: TestClient) -> None:
    project = _project(client)
    with machine_online(client, no_clone_machine(client), "laptop", sync=False) as runner:
        card = _card(client, project["id"])
        _move(client, card)
        request = pending(client, project)
        assert request is not None
        [machine] = client.get(f"/api/v1/projects/{project['id']}/clones").json()["machines"]
        # Awaiting the confirmation, the row keeps "Clonar", which confirms it (RF-09).
        assert machine["clone"]["status"] == "awaiting_confirmation" and machine["can_clone"] is True
        response = client.post(f"/api/v1/projects/{project['id']}/clones/{machine['runner_id']}")
        assert response.status_code == 202, response.text
        assert response.json()["clone"]["id"] == request["request_id"]
        [clone] = sync_runner(runner)
        assert clone["type"] == "CLONE_REQUEST" and clone["request_id"] == request["request_id"]
    assert len(clone_requests(project)) == 1


def test_another_user_can_neither_see_nor_decide_the_request(client: TestClient, login_as: Any) -> None:
    project = _project(client)
    with machine_online(client, no_clone_machine(client), "laptop", sync=False) as runner:
        _move(client, _card(client, project["id"]))
        request = pending(client, project)
        assert request is not None
        other_client, _ = login_as()
        assert pending(other_client, project) is None
        forbidden = confirm(other_client, project, request["request_id"])
        assert forbidden.status_code == 403 and forbidden.json()["code"] == "forbidden"
        assert refuse(other_client, project, request["request_id"]).status_code == 403
        assert sync_runner(runner) == []
    assert confirm(client, project, "00000000-0000-0000-0000-000000000000").status_code == 404


def test_confirming_after_the_machine_left_is_refused(client: TestClient) -> None:
    project = _project(client)
    token = no_clone_machine(client)
    with client.websocket_connect("/ws/runners") as ws:
        register_runner(ws, token, "laptop", sync=False)
        _move(client, _card(client, project["id"]))
        request = pending(client, project)
        assert request is not None
    # The machine went away before the confirmation: the request is cancelled and cannot be confirmed (D8, D22).
    wait_for(lambda: pending(client, project) is None)
    response = confirm(client, project, request["request_id"])
    assert response.status_code == 409 and response.json()["code"] == "conflict"
