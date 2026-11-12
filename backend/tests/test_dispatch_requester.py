"""Jobs go to the runners of the user who triggered them (AD-137, epic D1, D2, D6, D17).

`requested_by_id` is recorded at every dispatch (move, retry, restart, approve, send a message) and kept by
the automatic steps; the dispatch picks among that user's machines.
"""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import DiscoverTurn, TaskCard
from app.services import repo_access
from tests.conftest import (
    finish_discover_turn,
    get_user,
    make_agent,
    make_project,
    run_db,
    runner_online,
    set_column_pipelines,
    sync_runner,
)

TEXT_REPLY = {"type": "text", "text": "Entendi. Quem vai exportar?"}


def _project(client: TestClient, *, auto_advance: bool = False) -> dict[str, Any]:
    """A project whose default board runs one agent in `doing` (and in `review`, for auto-advance)."""
    project = make_project(client)
    dev = make_agent(client, project["id"], name="Dev", skills=[])
    reviewer = make_agent(client, project["id"], name="Reviewer", skills=[])
    set_column_pipelines(
        client,
        project["id"],
        {"doing": ([{"agent_id": dev["id"]}], auto_advance), "review": ([{"agent_id": reviewer["id"]}], False)},
    )
    return project


def _card(client: TestClient, project_id: str, title: str = "Fix login") -> dict[str, Any]:
    response = client.post(f"/api/v1/projects/{project_id}/cards", json={"title": title})
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


def _move(client: TestClient, card: dict[str, Any], column: str = "doing") -> dict[str, Any]:
    response = client.post(f"/api/v1/cards/{card['id']}/move", json={"column": column})
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


def _dispatches(messages: list[dict[str, Any]], kind: str = "JOB_DISPATCH") -> list[dict[str, Any]]:
    return [m for m in messages if m["type"] == kind]


def _requester(card: dict[str, Any]) -> uuid.UUID | None:
    async def work(session: AsyncSession) -> uuid.UUID | None:
        row = await session.get(TaskCard, uuid.UUID(card["id"]))
        assert row is not None
        return row.requested_by_id

    return run_db(work)


def _turn_requester(turn_id: str) -> uuid.UUID | None:
    async def work(session: AsyncSession) -> uuid.UUID | None:
        turn = await session.get(DiscoverTurn, uuid.UUID(turn_id))
        assert turn is not None
        return turn.requested_by_id

    return run_db(work)


# ---------- requested_by_id (D1) ----------


def test_move_and_retry_record_who_triggered_the_card(client: TestClient) -> None:
    project = _project(client)
    card = _card(client, project["id"])
    assert _requester(card) is None

    _move(client, card)
    assert _requester(card) == get_user().id

    response = client.post(f"/api/v1/cards/{card['id']}/retry")
    assert response.status_code == 200, response.text
    assert _requester(card) == get_user().id


def test_auto_advance_keeps_the_previous_requester(client: TestClient) -> None:
    project = _project(client, auto_advance=True)
    with runner_online(client, project) as runner:
        card = _card(client, project["id"])
        _move(client, card)
        [dispatch] = _dispatches(sync_runner(runner))
        runner.send_json(
            {"type": "JOB_FINISHED", "task_id": card["id"], "job_id": dispatch["job_id"], "status": "success"}
        )
        [advanced] = _dispatches(sync_runner(runner))

    assert advanced["column"] == "review"
    assert _requester(card) == get_user().id


def test_discover_turns_record_who_sent_the_message(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        response = client.post(f"/api/v1/projects/{project['id']}/ideas", json={"text": "Quero exportar PDF"})
        assert response.status_code == 201, response.text
        idea = response.json()
        first = idea["active_turn"]["id"]
        sync_runner(runner)
        finish_discover_turn(client, idea, TEXT_REPLY, runner=runner)
        reply = client.post(f"/api/v1/ideas/{idea['id']}/messages", json={"text": "Só admins"})
        assert reply.status_code == 202, reply.text

    assert _turn_requester(first) == get_user().id
    assert _turn_requester(reply.json()["active_turn"]["id"]) == get_user().id


# ---------- repository access at dispatch (D2) ----------


def _access(monkeypatch: pytest.MonkeyPatch, answer: str) -> list[str]:
    """Makes GitHub answer `answer` for every user; returns the repositories asked about."""
    asked: list[str] = []

    async def check(session: AsyncSession, user: Any, repo_url: str) -> str:
        asked.append(repo_url)
        return answer

    monkeypatch.setattr(repo_access, "check_access", check)
    return asked


def test_denied_access_refuses_the_dispatch_in_portuguese(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _project(client)
    card = _card(client, project["id"])
    asked = _access(monkeypatch, "denied")
    with runner_online(client, project) as runner:
        moved = client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        retried = client.post(f"/api/v1/cards/{card['id']}/retry")
        idea = client.post(f"/api/v1/projects/{project['id']}/ideas", json={"text": "Quero exportar PDF"})
        sent = sync_runner(runner)

    assert moved.status_code == 403, moved.text
    assert moved.json()["code"] == "repo_access_denied"
    assert moved.json()["detail"] == repo_access.DISPATCH_DENIED
    assert retried.status_code == 403 and idea.status_code == 403
    assert asked and set(asked) == {project["repo_url"]}
    assert _dispatches(sent) == [] and _dispatches(sent, "DISCOVER_DISPATCH") == []
    assert client.get(f"/api/v1/cards/{card['id']}").json()["column"] == "backlog"


def test_unknown_access_does_not_block_the_dispatch(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _project(client)
    card = _card(client, project["id"])
    _access(monkeypatch, "unknown")
    with runner_online(client, project) as runner:
        _move(client, card)
        [dispatch] = _dispatches(sync_runner(runner))

    assert dispatch["task_id"] == card["id"]
