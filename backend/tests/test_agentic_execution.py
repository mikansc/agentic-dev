"""Execução agêntica por card: the flag blocks only automatic dispatches (RF-12/14/15/16/20, D2-D4)."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.models import CardStatus, TaskCard
from app.models.mixins import utcnow
from app.services.orchestrator import orchestrator
from tests.conftest import (
    add_card_run,
    chain_card,
    make_agent,
    make_chain,
    make_project,
    register_runner,
    run_in_app,
    set_card,
    set_column_pipelines,
    sync_runner,
)

API = "/api/v1"
AGENT = {"name": "Backend Senior Developer", "prompt": "Implement it", "skills": []}


def _create(client: TestClient, project_id: str, **body: Any) -> dict[str, Any]:
    response = client.post(f"{API}/projects/{project_id}/cards", json={"title": "Fix login", **body})
    assert response.status_code == 201, response.text
    return response.json()


def _epic(client: TestClient, project_id: str) -> dict[str, Any]:
    response = client.post(f"{API}/projects/{project_id}/epics", json={"title": "Auth"})
    assert response.status_code == 201, response.text
    return response.json()


# ---------- reads and creation ----------


def test_card_reads_expose_the_flag_true_by_default(client: TestClient) -> None:
    project = make_project(client)
    epic = _epic(client, project["id"])
    card = _create(client, project["id"], epic_id=epic["id"])

    assert card["agentic_execution"] is True
    detail = client.get(f"{API}/cards/{card['id']}").json()
    assert detail["agentic_execution"] is True
    board = client.get(f"{API}/projects/{project['id']}/board").json()
    assert [c["agentic_execution"] for c in board] == [True]
    epic_cards = client.get(f"{API}/epics/{epic['id']}/cards").json()
    assert [c["agentic_execution"] for c in epic_cards] == [True]
    by_key = client.get(f"{API}/projects/{project['id']}/cards/by-key/{card['key'].lower()}").json()
    assert by_key["agentic_execution"] is True


def test_create_card_accepts_the_flag_off(client: TestClient) -> None:
    project = make_project(client)
    card = _create(client, project["id"], agentic_execution=False)

    assert card["agentic_execution"] is False
    assert client.get(f"{API}/cards/{card['id']}").json()["agentic_execution"] is False


# ---------- automatic dispatches ----------


def _with_agent(client: TestClient, project: dict[str, Any], column: str = "doing") -> dict[str, Any]:
    agent = make_agent(client, project["id"], **AGENT)
    set_column_pipelines(client, project["id"], {column: ([{"agent_id": agent["id"]}], True)})
    return agent


def _dispatches(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [message for message in messages if message["type"] == "JOB_DISPATCH"]


def _runs(client: TestClient, card_id: str) -> list[dict[str, Any]]:
    return client.get(f"{API}/cards/{card_id}/runs").json()


@pytest.mark.parametrize(("flag", "status"), [(True, "queued"), (False, "idle")])
def test_create_card_in_an_agent_column_respects_the_flag(
    client: TestClient, flag: bool, status: str
) -> None:
    project = make_project(client)
    _with_agent(client, project, "backlog")

    with client.websocket_connect("/ws/runners") as runner:
        register_runner(runner, project["runner_token"])
        card = _create(client, project["id"], agentic_execution=flag)
        sent = _dispatches(sync_runner(runner))

    # A new card has no requester yet, so even with the flag on it waits as `queued` (AD-137);
    # with the flag off it never enters the queue.
    assert sent == []
    stored = client.get(f"{API}/cards/{card['id']}").json()
    assert (stored["column"], stored["status"]) == ("backlog", status)
    assert _runs(client, card["id"]) == []


@pytest.mark.parametrize(("flag", "status", "dispatches"), [(True, "running", 1), (False, "idle", 0)])
def test_move_to_a_column_with_agents_respects_the_flag(
    client: TestClient, flag: bool, status: str, dispatches: int
) -> None:
    project = make_project(client)
    _with_agent(client, project)
    card = _create(client, project["id"], agentic_execution=flag)

    with client.websocket_connect("/ws/runners") as runner:
        register_runner(runner, project["runner_token"])
        moved = client.post(f"{API}/cards/{card['id']}/move", json={"column": "doing"}).json()
        sent = _dispatches(sync_runner(runner))

    assert (moved["column"], moved["status"]) == ("doing", status)
    assert len(sent) == dispatches
    assert len(_runs(client, card["id"])) == dispatches


def test_blocked_automatic_trigger_clears_the_queue(client: TestClient) -> None:
    project = make_project(client)
    _with_agent(client, project)
    card = _create(client, project["id"], agentic_execution=False)

    async def work(session: Any) -> tuple[CardStatus, Any, int | None]:
        stored = await session.get(TaskCard, uuid.UUID(card["id"]))
        assert stored is not None
        stored.column = "doing"
        stored.status = CardStatus.WAITING_SLOT
        stored.queued_at = utcnow()
        stored.resume_step_index = 1
        await session.flush()
        await orchestrator.trigger_column(session, stored, origin="auto")
        return stored.status, stored.queued_at, stored.resume_step_index

    assert run_in_app(client, work) == (CardStatus.IDLE, None, None)


def test_retry_runs_agents_with_the_flag_off(client: TestClient) -> None:
    project = make_project(client)
    make_chain(client, project["id"], ("Coder",), column="doing")
    card = chain_card(client, project["id"], "failed")
    set_card(card["id"], agentic_execution=False)

    with client.websocket_connect("/ws/runners") as runner:
        register_runner(runner, project["runner_token"])
        retried = client.post(f"{API}/cards/{card['id']}/retry")
        assert retried.status_code == 200, retried.text
        assert retried.json()["status"] == "running"
        assert len(_dispatches([runner.receive_json()])) == 1


def test_restart_runs_agents_with_the_flag_off(client: TestClient) -> None:
    project = make_project(client)
    (agent,) = make_chain(client, project["id"], ("Coder",), column="doing")
    card = chain_card(client, project["id"], "failed")
    set_card(card["id"], agentic_execution=False)
    add_card_run(card, 0, agent["id"], "failed")

    with client.websocket_connect("/ws/runners") as runner:
        register_runner(runner, project["runner_token"])
        restarted = client.post(
            f"{API}/cards/{card['id']}/steps/0/restart", json={"agent_id": agent["id"]}
        )
        assert restarted.status_code == 200, restarted.text
        assert restarted.json()["status"] == "running"
        assert len(_dispatches([runner.receive_json()])) == 1
