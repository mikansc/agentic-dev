"""Executar agentes manualmente em card parado: POST /cards/{card_id}/run (RF-16, RF-19, CA-09, US-05, D6).

The manual run executes the whole chain of the card's current column even with the agentic flag off,
and it is a new execution: its runs do not point to the ones they redo.
"""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AgentRun, Epic, EpicStatus
from tests.conftest import (
    add_card_run,
    get_user,
    make_chain,
    make_project,
    register_runner,
    run_db,
    set_card,
    sync_runner,
)

API = "/api/v1"


def _create(client: TestClient, project_id: str, **body: Any) -> dict[str, Any]:
    response = client.post(f"{API}/projects/{project_id}/cards", json={"title": "Fix login", **body})
    assert response.status_code == 201, response.text
    return response.json()


def _epic(client: TestClient, project_id: str) -> dict[str, Any]:
    response = client.post(f"{API}/projects/{project_id}/epics", json={"title": "Auth"})
    assert response.status_code == 201, response.text
    return response.json()


def _dispatches(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [message for message in messages if message["type"] == "JOB_DISPATCH"]


def _runs(card_id: str) -> list[AgentRun]:
    async def work(session: AsyncSession) -> list[AgentRun]:
        return list((await session.scalars(select(AgentRun).where(AgentRun.card_id == uuid.UUID(card_id)))).all())

    return run_db(work)


def _set_feature_branch(epic_id: str, branch: str) -> None:
    async def work(session: AsyncSession) -> None:
        epic = await session.get(Epic, uuid.UUID(epic_id))
        assert epic is not None
        epic.feature_branch = branch

    run_db(work)


# ---------- the manual run itself ----------


def test_manual_run_with_the_flag_off_dispatches_the_whole_chain(client: TestClient) -> None:
    project = make_project(client)
    agents = make_chain(client, project["id"], ("Planner", "Coder", "Reviewer"), column="doing")
    card = _create(client, project["id"], agentic_execution=False)
    set_card(card["id"], column="doing", status="idle")

    with client.websocket_connect("/ws/runners") as runner:
        register_runner(runner, project["runner_token"])
        response = client.post(f"{API}/cards/{card['id']}/run")
        assert response.status_code == 200, response.text
        [dispatch] = _dispatches(sync_runner(runner))

    body = response.json()
    assert (body["column"], body["status"]) == ("doing", "running")
    # The flag is neither read nor changed by the manual run.
    assert body["agentic_execution"] is False
    assert [step["agent_id"] for step in dispatch["steps"]] == [agent["id"] for agent in agents]
    assert [step["step_index"] for step in dispatch["steps"]] == [0, 1, 2]
    stored = client.get(f"{API}/cards/{card['id']}").json()
    assert stored["agentic_execution"] is False
    runs = _runs(card["id"])
    assert len(runs) == 3
    assert {run.job_id for run in runs} == {uuid.UUID(dispatch["job_id"])}


def test_the_flag_stays_off_after_the_manual_run(client: TestClient) -> None:
    project = make_project(client)
    make_chain(client, project["id"], ("Coder",), column="doing")
    card = _create(client, project["id"], agentic_execution=False)
    set_card(card["id"], column="doing", status="idle")

    with client.websocket_connect("/ws/runners") as runner:
        register_runner(runner, project["runner_token"])
        assert client.post(f"{API}/cards/{card['id']}/run").status_code == 200
        [dispatch] = _dispatches(sync_runner(runner))
        runner.send_json(
            {"type": "JOB_FINISHED", "task_id": card["id"], "job_id": dispatch["job_id"], "status": "success"}
        )
        sync_runner(runner)

    stored = client.get(f"{API}/cards/{card['id']}").json()
    assert stored["agentic_execution"] is False


def test_manual_run_is_not_a_reexecution(client: TestClient) -> None:
    project = make_project(client)
    (agent,) = make_chain(client, project["id"], ("Coder",), column="doing")
    card = _create(client, project["id"], agentic_execution=False)
    set_card(card["id"], column="doing", status="idle")
    previous_job = add_card_run(card, 0, agent["id"], "failed")

    with client.websocket_connect("/ws/runners") as runner:
        register_runner(runner, project["runner_token"])
        assert client.post(f"{API}/cards/{card['id']}/run").status_code == 200
        [dispatch] = _dispatches(sync_runner(runner))

    new_runs = [run for run in _runs(card["id"]) if run.job_id != previous_job]
    assert len(new_runs) == 1
    assert new_runs[0].job_id == uuid.UUID(dispatch["job_id"])
    assert all(run.retry_of_run_id is None for run in new_runs)


def test_manual_run_records_who_triggered_it(client: TestClient) -> None:
    project = make_project(client)
    make_chain(client, project["id"], ("Coder",), column="doing")
    card = _create(client, project["id"], agentic_execution=False)
    set_card(card["id"], column="doing", status="idle")

    with client.websocket_connect("/ws/runners") as runner:
        register_runner(runner, project["runner_token"])
        response = client.post(f"{API}/cards/{card['id']}/run")
        _dispatches(sync_runner(runner))

    assert response.status_code == 200, response.text
    assert response.json()["requested_by"]["id"] == str(get_user().id)


# ---------- refusals: the card stays as it was ----------


@pytest.mark.parametrize(
    "status", ["running", "queued", "waiting_slot", "failed", "success", "ready_for_review", "cancelled"]
)
def test_manual_run_refuses_a_card_that_is_not_idle(client: TestClient, status: str) -> None:
    project = make_project(client)
    make_chain(client, project["id"], ("Coder",), column="doing")
    card = _create(client, project["id"], agentic_execution=False)
    set_card(card["id"], column="doing", status=status)

    response = client.post(f"{API}/cards/{card['id']}/run")

    assert response.status_code == 409, response.text
    assert response.json()["code"] == "conflict"
    stored = client.get(f"{API}/cards/{card['id']}").json()
    assert stored["status"] == status
    assert _runs(card["id"]) == []


@pytest.mark.parametrize("column", ["doing", "production"])
def test_manual_run_refuses_a_column_without_agents(client: TestClient, column: str) -> None:
    project = make_project(client)
    card = _create(client, project["id"], agentic_execution=False)
    set_card(card["id"], column=column, status="idle")

    response = client.post(f"{API}/cards/{card['id']}/run")

    assert response.status_code == 409, response.text
    assert response.json()["code"] == "conflict"
    stored = client.get(f"{API}/cards/{card['id']}").json()
    assert (stored["column"], stored["status"], stored["is_archived"]) == (column, "idle", False)
    assert _runs(card["id"]) == []


def test_manual_run_refuses_a_final_column_with_only_the_merge_action(client: TestClient) -> None:
    """D13: the final column's merge-only action is not a chain of agents."""
    project = make_project(client)
    epic = _epic(client, project["id"])
    card = _create(client, project["id"], epic_id=epic["id"], agentic_execution=False)
    _set_feature_branch(epic["id"], "epic/auth")
    set_card(card["id"], column="production", status="idle")

    response = client.post(f"{API}/cards/{card['id']}/run")

    assert response.status_code == 409, response.text
    assert response.json()["code"] == "conflict"
    stored = client.get(f"{API}/cards/{card['id']}").json()
    assert (stored["column"], stored["status"], stored["is_archived"]) == ("production", "idle", False)


def test_manual_run_refuses_an_archived_card(client: TestClient) -> None:
    project = make_project(client)
    make_chain(client, project["id"], ("Coder",), column="production")
    card = _create(client, project["id"], agentic_execution=False)
    set_card(card["id"], column="production", status="idle")
    assert client.post(f"{API}/cards/{card['id']}/archive").status_code == 200

    response = client.post(f"{API}/cards/{card['id']}/run")

    assert response.status_code == 409, response.text
    assert response.json()["code"] == "conflict"
    stored = client.get(f"{API}/cards/{card['id']}").json()
    assert stored["is_archived"] is True
    assert _runs(card["id"]) == []


def test_epic_card_move_to_agent_column_stays_idle_without_job_or_queue(client: TestClient) -> None:
    project = make_project(client)
    make_chain(client, project["id"], ("Coder",), column="doing")
    card = _epic(client, project["id"])["cards"][0]

    with client.websocket_connect("/ws/runners") as runner:
        register_runner(runner, project["runner_token"])
        moved = client.post(f"{API}/cards/{card['id']}/move", json={"column": "doing"})
        assert moved.status_code == 200, moved.text
        messages = sync_runner(runner)

    assert _dispatches(messages) == []
    stored = moved.json()
    assert stored["column"] == "doing"
    assert stored["status"] == "idle"
    assert stored["current_job_id"] is None
    assert _runs(card["id"]) == []


def test_epic_card_move_to_final_column_archives_without_pr_merge(client: TestClient) -> None:
    project = make_project(client)
    epic = _epic(client, project["id"])
    card = epic["cards"][0]

    async def mark_executing(session: AsyncSession) -> None:
        stored_epic = await session.get(Epic, uuid.UUID(epic["id"]))
        assert stored_epic is not None
        stored_epic.status = EpicStatus.EXECUTING

    run_db(mark_executing)

    with client.websocket_connect("/ws/runners") as runner:
        register_runner(runner, project["runner_token"])
        moved = client.post(f"{API}/cards/{card['id']}/move", json={"column": "production"})
        assert moved.status_code == 200, moved.text
        messages = sync_runner(runner)

    assert _dispatches(messages) == []
    stored = moved.json()
    assert stored["column"] == "production"
    assert stored["is_archived"] is True
    assert stored["status"] == "success"
    assert _runs(card["id"]) == []


def test_epic_card_manual_run_returns_409(client: TestClient) -> None:
    project = make_project(client)
    make_chain(client, project["id"], ("Coder",), column="doing")
    card = _epic(client, project["id"])["cards"][0]
    set_card(card["id"], column="doing", status="idle")

    response = client.post(f"{API}/cards/{card['id']}/run")

    assert response.status_code == 409, response.text
    assert response.json()["code"] == "epic_card_agent_forbidden"
    assert _runs(card["id"]) == []


def test_epic_card_agentic_execution_patch_rejects_true_and_allows_false(client: TestClient) -> None:
    project = make_project(client)
    card = _epic(client, project["id"])["cards"][0]

    enable = client.patch(f"{API}/cards/{card['id']}/agentic-execution", json={"agentic_execution": True})
    assert enable.status_code == 409, enable.text
    assert enable.json()["code"] == "epic_card_agent_forbidden"

    disable = client.patch(f"{API}/cards/{card['id']}/agentic-execution", json={"agentic_execution": False})
    assert disable.status_code == 200, disable.text
    assert disable.json()["agentic_execution"] is False
