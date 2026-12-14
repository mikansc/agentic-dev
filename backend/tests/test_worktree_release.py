"""Job worktrees end with the cycle of their card or epic (feature 028, US5; research R2, R4)."""

from typing import Any

from fastapi.testclient import TestClient

from app.schemas.ws_messages import RUNNER_PROTOCOL_VERSION
from tests.conftest import (
    make_chain,
    make_project,
    machine_token,
    register_runner,
    set_card,
    sync_runner,
)

REASON = "Replaced by another epic"


def _card(client: TestClient, project_id: str, title: str = "Fix login", board_id: str | None = None) -> dict[str, Any]:
    body = {"title": title, **({"board_id": board_id} if board_id else {})}
    response = client.post(f"/api/v1/projects/{project_id}/cards", json=body)
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


def _epic(client: TestClient, project_id: str, title: str = "Auth") -> dict[str, Any]:
    response = client.post(f"/api/v1/projects/{project_id}/epics", json={"title": title})
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


def _epic_card(client: TestClient, epic_id: str, title: str) -> dict[str, Any]:
    response = client.post(f"/api/v1/epics/{epic_id}/cards", json={"title": title})
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


def _releases(messages: list[dict[str, Any]]) -> list[tuple[str, str]]:
    return [(m["kind"], m["id"]) for m in messages if m["type"] == "WORKTREE_RELEASE"]


def test_archiving_a_card_releases_its_worktree_on_every_runner(client: TestClient) -> None:
    project = make_project(client)
    card = _card(client, project["id"])
    with client.websocket_connect("/ws/runners") as first, client.websocket_connect("/ws/runners") as second:
        register_runner(first, project["runner_token"], "a")
        register_runner(second, machine_token(client, project, "b"), "b")
        # Production has no agents: entering it archives the card.
        moved = client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "production"})
        assert moved.status_code == 200 and moved.json()["is_archived"] is True
        sent = [sync_runner(first), sync_runner(second)]
    for messages in sent:
        assert _releases(messages) == [("card", card["id"])]
        [release] = [m for m in messages if m["type"] == "WORKTREE_RELEASE"]
        assert release["project_id"] == project["id"]


def test_deleting_a_card_releases_its_worktree(client: TestClient) -> None:
    project = make_project(client)
    card = _card(client, project["id"])
    with client.websocket_connect("/ws/runners") as first, client.websocket_connect("/ws/runners") as second:
        register_runner(first, project["runner_token"], "a")
        register_runner(second, machine_token(client, project, "b"), "b")
        assert client.delete(f"/api/v1/cards/{card['id']}").status_code == 204
        sent = [sync_runner(first), sync_runner(second)]
    assert [_releases(m) for m in sent] == [[("card", card["id"])]] * 2


def test_archiving_an_epic_releases_it_and_its_cards(client: TestClient) -> None:
    project = make_project(client)
    epic = _epic(client, project["id"])
    cards = [_epic_card(client, epic["id"], t) for t in ("One", "Two")]
    with client.websocket_connect("/ws/runners") as runner:
        register_runner(runner, project["runner_token"])
        response = client.post(
            f"/api/v1/projects/{project['id']}/epics/{epic['id']}/archive", json={"reason": REASON}
        )
        assert response.status_code == 200, response.text
        released = _releases(sync_runner(runner))
    assert released[0] == ("epic", epic["id"])
    assert sorted(released[1:]) == sorted(("card", c["id"]) for c in [epic["cards"][0], *cards])


def test_deleting_an_epic_releases_it_and_its_cards(client: TestClient) -> None:
    project = make_project(client)
    epic = _epic(client, project["id"])
    card = _epic_card(client, epic["id"], "One")
    with client.websocket_connect("/ws/runners") as runner:
        register_runner(runner, project["runner_token"])
        response = client.request(
            "DELETE",
            f"/api/v1/projects/{project['id']}/epics/{epic['id']}",
            json={"confirm_title": epic["title"]},
        )
        assert response.status_code == 204, response.text
        released = _releases(sync_runner(runner))
    assert released[0] == ("epic", epic["id"])
    assert sorted(released[1:]) == sorted(("card", c["id"]) for c in [epic["cards"][0], card])


def test_cancelling_stopping_or_force_moving_keeps_the_worktree(client: TestClient) -> None:
    """A cancelled job is retryable: its uncommitted work stays in the worktree (R4)."""
    project = make_project(client)
    agents = make_chain(client, project["id"], ("Dev",))
    with client.websocket_connect("/ws/runners") as runner:
        register_runner(runner, project["runner_token"])
        messages: list[dict[str, Any]] = []

        def running(title: str) -> dict[str, Any]:
            card = _card(client, project["id"], title)
            assert client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"}).status_code == 200
            sent = sync_runner(runner)
            [dispatch] = [m for m in sent if m["type"] == "JOB_DISPATCH"]
            runner.send_json({"type": "AGENT_RUN_STARTED", "job_id": dispatch["job_id"], "step_index": 0})
            messages.extend(sent + sync_runner(runner))
            return card

        cancelled = running("Cancel")
        assert client.post(f"/api/v1/cards/{cancelled['id']}/cancel").status_code == 200
        stopped = running("Stop")
        response = client.post(f"/api/v1/cards/{stopped['id']}/steps/0/stop", json={"agent_id": agents[0]["id"]})
        assert response.status_code == 200, response.text
        forced = running("Force")
        response = client.post(f"/api/v1/cards/{forced['id']}/move", json={"column": "review", "force": True})
        assert response.status_code == 200, response.text
        messages.extend(sync_runner(runner))
    assert _releases(messages) == []
    assert "JOB_CANCEL" in {m["type"] for m in messages}


def test_runner_receives_worktree_sync_before_the_queue_is_dispatched(client: TestClient) -> None:
    project = make_project(client)
    make_chain(client, project["id"], ("Dev",))
    other_board = client.post(f"/api/v1/projects/{project['id']}/boards", json={"name": "Speckit", "prefix": "SPEC"})
    assert other_board.status_code == 201, other_board.text
    queued = _card(client, project["id"], "Queued")
    assert client.post(f"/api/v1/cards/{queued['id']}/move", json={"column": "doing"}).json()["status"] == "queued"
    on_other_board = _card(client, project["id"], "Spec", other_board.json()["id"])
    archived = _card(client, project["id"], "Archived")
    set_card(archived["id"], is_archived=True)
    kept_epic = _epic(client, project["id"], "Kept")
    kept_card = _epic_card(client, kept_epic["id"], "Kept card")
    gone_epic = _epic(client, project["id"], "Gone")
    gone_card = _epic_card(client, gone_epic["id"], "Gone card")
    archived_epic = client.post(
        f"/api/v1/projects/{project['id']}/epics/{gone_epic['id']}/archive", json={"reason": REASON}
    )
    assert archived_epic.status_code == 200, archived_epic.text

    with client.websocket_connect("/ws/runners") as ws:
        ws.send_json(
            {
                "type": "RUNNER_REGISTER",
                "token": project["runner_token"],
                "runner_name": "dev-laptop",
                "repos": ["acme/demo"],
                "protocol_version": RUNNER_PROTOCOL_VERSION,
            }
        )
        assert ws.receive_json()["type"] == "RUNNER_REGISTERED"
        sync = ws.receive_json()
        dispatch = ws.receive_json()
    assert sync["type"] == "WORKTREE_SYNC" and sync["project_id"] == project["id"]
    assert sorted(sync["cards"]) == sorted(
        [queued["id"], on_other_board["id"], kept_epic["cards"][0]["id"], kept_card["id"]]
    )
    assert archived["id"] not in sync["cards"] and gone_card["id"] not in sync["cards"]
    assert sync["epics"] == [kept_epic["id"]]
    assert (dispatch["type"], dispatch["task_id"]) == ("JOB_DISPATCH", queued["id"])
