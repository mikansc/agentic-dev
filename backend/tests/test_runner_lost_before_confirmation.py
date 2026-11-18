"""A machine that goes away while its clone request waits for the confirmation (epic 3a00a718, D8, D22, D23, D24):
the request is cancelled and the cards go back to the queue, which opens a new request elsewhere or keeps them."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.models import CloneStatus
from tests.conftest import machine_online, register_runner, sync_runner
from tests.test_clone_confirmation_api import pending
from tests.test_dispatch_requester import _card, _move, _project
from tests.test_waiting_clone import card_of, clone_requests, next_of, no_clone_machine
from tests.test_websocket_protocol import wait_for


def _request_by_id(project: dict[str, Any], request_id: str) -> Any:
    by_id = {str(request.id): request for request in clone_requests(project)}
    assert request_id in by_id, sorted(by_id)
    return by_id[request_id]


def test_a_machine_lost_before_the_confirmation_cancels_the_request_and_queues_the_card(
    client: TestClient,
) -> None:
    project = _project(client)
    with client.websocket_connect("/ws/clients") as browser:
        browser.receive_json()
        with machine_online(client, no_clone_machine(client), "laptop", sync=False) as runner:
            card = _card(client, project["id"])
            _move(client, card)
            opened = next_of(browser, "CLONE_REQUEST_STATE")
            assert opened["status"] == "awaiting_confirmation"
            # Nothing reached the machine before the confirmation (D1, RF-09).
            assert sync_runner(runner) == []
        # The modal closes everywhere (D9): the request has no machine to offer anymore (D8, D22).
        wait_for(lambda: card_of(client, card)["status"] == "queued")
        closed = next_of(browser, "CLONE_REQUEST_STATE")
        assert (closed["status"], closed["confirmation"]) == ("cancelled", None)
    [request] = clone_requests(project)
    assert request.status == CloneStatus.CANCELLED
    assert (request.category, request.message) == (
        "runner_disconnected",
        "máquina desconectada antes da confirmação do clone",
    )
    assert request.finished_at is not None
    # With no machine online the card waits in the queue, not for a clone (D23).
    assert card_of(client, card)["status"] == "queued"


def test_another_machine_without_the_clone_opens_a_new_request_awaiting_the_confirmation(
    client: TestClient,
) -> None:
    project = _project(client)
    with machine_online(client, no_clone_machine(client, "b"), "beta", sync=False) as beta:
        with machine_online(client, no_clone_machine(client, "a"), "alpha", sync=False):
            card = _card(client, project["id"])
            _move(client, card)
            request = pending(client, project)
            assert request is not None
            names = {machine["runner_name"]: machine["runner_id"] for machine in request["machines"]}
            assert sorted(names) == ["alpha", "beta"] and request["runner_id"] == names["alpha"]
        # The pre-selected machine left before the confirmation: alpha's request is cancelled and the card goes
        # back to the queue, where the drain finds beta online without the clone and opens a new request (D23).
        wait_for(
            lambda: (opened := pending(client, project)) is not None
            and opened["request_id"] != request["request_id"]
        )
        reopened = pending(client, project)
        assert reopened is not None
        assert reopened["runner_id"] == names["beta"]
        assert card_of(client, card)["status"] == "waiting_clone"
        cancelled = _request_by_id(project, request["request_id"])
        assert (cancelled.status, cancelled.category) == (CloneStatus.CANCELLED, "runner_disconnected")
        # The new request waits for the confirmation too: no CLONE_REQUEST reaches beta before it (RF-06).
        assert sync_runner(beta) == []
    # beta left as well: the reopened request is cancelled and the card stays queued (D23).
    wait_for(lambda: card_of(client, card)["status"] == "queued")
    assert _request_by_id(project, reopened["request_id"]).status == CloneStatus.CANCELLED


def test_a_replaced_session_cancels_the_request_and_the_new_registration_reopens_it(
    client: TestClient,
) -> None:
    project = _project(client)
    token = no_clone_machine(client)
    with client.websocket_connect("/ws/runners") as old:
        register_runner(old, token, "laptop", sync=False)
        card = _card(client, project["id"])
        _move(client, card)
        [request] = clone_requests(project)
        assert request.status == CloneStatus.AWAITING_CONFIRMATION
        # The same machine reconnects before its old socket was seen dead: the old session is lost, but the
        # queue is only drained after the new registration (D24).
        with client.websocket_connect("/ws/runners") as new:
            register_runner(new, token, "laptop", sync=False)
            wait_for(lambda: card_of(client, card)["status"] == "waiting_clone")
            wait_for(lambda: pending(client, project) is not None)
            assert _request_by_id(project, str(request.id)).status == CloneStatus.CANCELLED
            reopened = pending(client, project)
            assert reopened is not None and reopened["runner_id"] == str(request.runner_id)
            assert sync_runner(new) == []
            with pytest.raises(WebSocketDisconnect) as closed:
                old.receive_json()
            assert closed.value.code == 1001
