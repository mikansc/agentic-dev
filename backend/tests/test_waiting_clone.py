"""Cards dispatched to a project none of the requester's machines online has cloned (epic 3a00a718, D1, D2, D4,
D10): `waiting_clone` instead of `queued`, one request per project awaiting the confirmation, no timeout."""

import uuid
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CloneRequest, CloneStatus
from tests.conftest import issue_token, machine_online, run_db, runner_online, sync_runner
from tests.test_dispatch_requester import _card, _dispatches, _move, _project
from tests.test_websocket_protocol import wait_for


def clone_requests(project: dict[str, Any]) -> list[CloneRequest]:
    async def work(session: AsyncSession) -> list[CloneRequest]:
        query = select(CloneRequest).where(CloneRequest.project_id == uuid.UUID(project["id"]))
        return list(await session.scalars(query.order_by(CloneRequest.created_at)))

    return run_db(work)


def card_of(client: TestClient, card: dict[str, Any]) -> dict[str, Any]:
    response = client.get(f"/api/v1/cards/{card['id']}")
    assert response.status_code == 200, response.text
    found: dict[str, Any] = response.json()
    return found


def next_of(ws: Any, kind: str) -> dict[str, Any]:
    while (message := ws.receive_json())["type"] != kind:
        pass
    return dict(message)


def no_clone_machine(client: TestClient, name: str = "laptop") -> str:
    """A runner token of the signed-in user whose machine reports no repository."""
    token: str = issue_token(client, name=name)["token"]
    return token


def test_a_machine_without_the_clone_makes_the_card_wait_for_it(client: TestClient) -> None:
    project = _project(client)
    with machine_online(client, no_clone_machine(client), "laptop", sync=False) as runner:
        with client.websocket_connect("/ws/clients") as browser:
            browser.receive_json()
            card = _card(client, project["id"])
            moved = _move(client, card)
            assert moved["status"] == "waiting_clone"
            # The modal opens in the requester's tabs (D9), with the machine pre-selected (RF-07).
            event = next_of(browser, "CLONE_REQUEST_STATE")
        [request] = clone_requests(project)
        assert request.status == CloneStatus.AWAITING_CONFIRMATION
        assert event["status"] == "awaiting_confirmation" and event["request_id"] == str(request.id)
        confirmation = event["confirmation"]
        assert confirmation["repo"] == "acme/demo" and confirmation["runner_id"] == str(request.runner_id)
        assert [m["path"] for m in confirmation["machines"]] == ["/home/dev/code/demo"]
        # Neither a job nor a CLONE_REQUEST reaches the machine before the confirmation (D1, RF-09).
        assert sync_runner(runner) == []
    # The machine left before the confirmation: the request is cancelled and the card waits in the queue,
    # with no request of the project left (D8, D22, D23).
    wait_for(lambda: card_of(client, card)["status"] == "queued")
    [request] = clone_requests(project)
    assert request.status == CloneStatus.CANCELLED


def test_without_a_runner_online_the_card_is_queued_and_no_request_opens(client: TestClient) -> None:
    project = _project(client)
    card = _card(client, project["id"])
    assert _move(client, card)["status"] == "queued"
    assert clone_requests(project) == []


def test_a_queued_card_waits_for_the_clone_once_a_machine_without_it_connects(client: TestClient) -> None:
    project = _project(client)
    card = _card(client, project["id"])
    assert _move(client, card)["status"] == "queued"
    with machine_online(client, no_clone_machine(client), "laptop", sync=False) as runner:
        assert sync_runner(runner) == []
        assert card_of(client, card)["status"] == "waiting_clone"
        [request] = clone_requests(project)
        assert request.status == CloneStatus.AWAITING_CONFIRMATION
    # The machine left before the confirmation: the request is cancelled (D8, D22).
    wait_for(lambda: clone_requests(project)[0].status == CloneStatus.CANCELLED)


def test_cards_of_the_same_project_share_one_request(client: TestClient) -> None:
    project = _project(client)
    with machine_online(client, no_clone_machine(client), "laptop", sync=False) as runner:
        cards = [_card(client, project["id"], f"Card {n}") for n in range(3)]
        assert [_move(client, card)["status"] for card in cards] == ["waiting_clone"] * 3
        assert _dispatches(sync_runner(runner)) == []
    assert len(clone_requests(project)) == 1


def test_cancelling_a_waiting_card_leaves_the_request(client: TestClient) -> None:
    project = _project(client)
    with machine_online(client, no_clone_machine(client), "laptop", sync=False):
        card = _card(client, project["id"])
        _move(client, card)
        response = client.post(f"/api/v1/cards/{card['id']}/cancel")
        assert response.status_code == 200, response.text
        cancelled = response.json()
        assert cancelled["status"] == "cancelled"
        # The request stays while the machine is online: another card of the project may still use it.
        [request] = clone_requests(project)
        assert request.status == CloneStatus.AWAITING_CONFIRMATION
    # The machine left before the confirmation: the request is cancelled (D8, D22).
    wait_for(lambda: clone_requests(project)[0].status == CloneStatus.CANCELLED)


def test_a_card_whose_clone_vanished_goes_back_to_waiting_for_it(client: TestClient) -> None:
    """D6: a job that found the clone gone is not a definitive failure: the card waits for a new clone."""
    project = _project(client)
    card = _card(client, project["id"])
    with runner_online(client, project) as runner:
        assert _move(client, card)["status"] == "running"
        [dispatch] = _dispatches(sync_runner(runner))
        # The runner reports the folder gone (RUNNER_REPOS) and the classified failure before the result.
        runner.send_json({"type": "RUNNER_REPOS", "repos": []})
        runner.send_json(
            {
                "type": "JOB_FINISHED",
                "task_id": card["id"],
                "job_id": dispatch["job_id"],
                "status": "failed",
                "error_code": "clone_missing",
            }
        )
        # No re-dispatch to the same machine: it no longer serves the project.
        assert _dispatches(sync_runner(runner)) == []
        assert card_of(client, card)["status"] == "waiting_clone"
        [request] = clone_requests(project)
        assert request.status == CloneStatus.AWAITING_CONFIRMATION


def test_a_clone_missing_result_before_runner_repos_also_forgets_the_machine(client: TestClient) -> None:
    """D6: the orchestrator removes the project from `conn.projects` itself, so a missing RUNNER_REPOS
    cannot leave the card in a dispatch loop on the machine without the clone."""
    project = _project(client)
    card = _card(client, project["id"])
    with runner_online(client, project) as runner:
        assert _move(client, card)["status"] == "running"
        [dispatch] = _dispatches(sync_runner(runner))
        runner.send_json(
            {
                "type": "JOB_FINISHED",
                "task_id": card["id"],
                "job_id": dispatch["job_id"],
                "status": "failed",
                "error_code": "clone_missing",
            }
        )
        assert _dispatches(sync_runner(runner)) == []
        assert card_of(client, card)["status"] == "waiting_clone"
        assert clone_requests(project)[0].status == CloneStatus.AWAITING_CONFIRMATION
