"""What the clone's result does to the cards waiting for it (epic 3a00a718, D10, RF-16, RF-20, RF-23)."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.models import CloneStatus
from tests.conftest import machine_online, repo_slug, sync_runner
from tests.test_clone_confirmation_api import confirm, pending
from tests.test_dispatch_requester import _card, _dispatches, _move, _project
from tests.test_waiting_clone import card_of, clone_requests, no_clone_machine


def _confirmed(client: TestClient, project: dict[str, Any], runner: Any) -> str:
    request = pending(client, project)
    assert request is not None
    assert confirm(client, project, request["request_id"]).status_code == 200
    [clone] = sync_runner(runner)
    assert clone["type"] == "CLONE_REQUEST"
    request_id: str = request["request_id"]
    return request_id


def _cloned(runner: Any, project: dict[str, Any], request_id: str) -> list[dict[str, Any]]:
    """The runner's success: RUNNER_REPOS with the new clone first, then CLONE_RESULT (RF-15)."""
    runner.send_json({"type": "RUNNER_REPOS", "repos": [repo_slug(project["repo_url"])]})
    runner.send_json(
        {"type": "CLONE_RESULT", "request_id": request_id, "project_id": project["id"], "status": "success", "cloned": True}
    )
    return sync_runner(runner)


def test_the_cards_run_on_their_own_once_the_clone_is_in_place(client: TestClient) -> None:
    project = _project(client)
    with machine_online(client, no_clone_machine(client), "laptop", sync=False) as runner:
        cards = [_card(client, project["id"], f"Card {n}") for n in range(3)]
        for card in cards:
            _move(client, card)
        request_id = _confirmed(client, project, runner)
        # Three cards, one request and one clone (CA-05); then all three go on, oldest first (CA-01).
        dispatches = _dispatches(_cloned(runner, project, request_id))
        # The machine's default limit is two jobs: the third waits for a slot, not for the clone.
        assert [card_of(client, card)["status"] for card in cards] == ["running", "running", "waiting_slot"]
    assert [d["task_id"] for d in dispatches] == [card["id"] for card in cards[:2]]
    assert [r.status for r in clone_requests(project)] == [CloneStatus.SUCCEEDED]


@pytest.mark.parametrize(
    ("category", "message"),
    [
        ("auth_permission", "Autenticação ou permissão. Rode `gh auth login` ou configure sua chave SSH."),
        ("network", "Rede. Confira a conexão da máquina com a internet e clone de novo."),
    ],
)
def test_a_definitive_failure_fails_the_cards_with_the_classified_message(
    client: TestClient, category: str, message: str
) -> None:
    project = _project(client)
    with machine_online(client, no_clone_machine(client), "laptop", sync=False) as runner:
        card = _card(client, project["id"])
        _move(client, card)
        request_id = _confirmed(client, project, runner)
        runner.send_json(
            {
                "type": "CLONE_RESULT",
                "request_id": request_id,
                "project_id": project["id"],
                "status": "failed",
                "category": category,
                "message": message,
            }
        )
        assert _dispatches(sync_runner(runner)) == []
    failed = card_of(client, card)
    assert failed["status"] == "failed"
    label = project["repositories"][0]["label"]
    assert failed["last_error"] == f"Não foi possível clonar {label}: {message}"
    # The normal retry asks for the clone again (RF-08, RF-20).
    retried = client.post(f"/api/v1/cards/{card['id']}/retry")
    assert retried.status_code == 200 and retried.json()["status"] == "queued"


def test_cancelling_every_card_does_not_stop_the_clone(client: TestClient) -> None:
    project = _project(client)
    with machine_online(client, no_clone_machine(client), "laptop", sync=False) as runner:
        card = _card(client, project["id"])
        _move(client, card)
        request_id = _confirmed(client, project, runner)
        assert client.post(f"/api/v1/cards/{card['id']}/cancel").status_code == 200
        # No JOB_CANCEL or anything else reaches the runner: the clone goes on (RF-23, CA-13).
        assert sync_runner(runner) == []
        assert _dispatches(_cloned(runner, project, request_id)) == []
        [machine] = client.get(f"/api/v1/projects/{project['id']}/clones").json()["machines"]
        assert machine["cloned"] is True and machine["clone"]["status"] == "succeeded"
    assert card_of(client, card)["status"] == "cancelled"
