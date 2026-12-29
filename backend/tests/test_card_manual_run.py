"""Executar agentes manualmente em card sem execução ativa: POST /cards/{card_id}/run
(RF-16, RF-19, CA-09, US-05, D6, D10, D11).

The manual run executes the whole chain of the card's current column regardless of the agentic flag,
and it is a new execution: its runs do not point to the ones they redo. Only the active statuses
(running, queued, waiting_slot, waiting_clone) refuse the run.
"""

import asyncio
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db
from app.models import AgentRun, AgentRunContext, CardStatus, Epic, EpicStatus, TaskCard
from app.models.mixins import utcnow
from app.services.errors import ConflictError
from app.services.orchestrator import orchestrator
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


def _card_state(card_id: str) -> TaskCard:
    async def work(session: AsyncSession) -> TaskCard:
        found = await session.get(TaskCard, uuid.UUID(card_id))
        assert found is not None
        return found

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


def test_manual_run_frees_the_card_from_the_automatic_resume_limit(client: TestClient) -> None:
    """R1: a card that ran out of auto-resume attempts gets a fresh budget from a manual run."""
    project = make_project(client)
    make_chain(client, project["id"], ("Coder",), column="doing")
    card = _create(client, project["id"], agentic_execution=True)
    set_card(
        card["id"],
        column="doing",
        status="runner_disconnected",
        runner_disconnected_at=utcnow(),
        auto_resume_attempts=3,
        auto_resume_window_started_at=utcnow(),
    )

    response = client.post(f"{API}/cards/{card['id']}/run")
    assert response.status_code == 200, response.text

    state = _card_state(card["id"])
    assert state.status == CardStatus.QUEUED
    assert (state.auto_resume_attempts, state.auto_resume_window_started_at) == (0, None)


def test_manual_run_clears_the_previous_error_when_it_waits_for_a_runner(client: TestClient) -> None:
    """R2: a failed card re-queued by Executar agentes must not keep showing the old error."""
    project = make_project(client)
    make_chain(client, project["id"], ("Coder",), column="doing")
    card = _create(client, project["id"], agentic_execution=True)
    set_card(card["id"], column="doing", status="failed", last_error="exit 1")

    response = client.post(f"{API}/cards/{card['id']}/run")

    assert response.status_code == 200, response.text
    stored = client.get(f"{API}/cards/{card['id']}").json()
    assert (stored["status"], stored["last_error"]) == ("queued", None)


def test_manual_run_records_the_context_of_a_run_it_inserted(client: TestClient, foreign_keys: None) -> None:
    """The dispatch adds the runs and the registry of the context the first one receives in one flush, and no writing
    relationship orders them (`AgentRun.context` is view-only). PostgreSQL refused the registry inserted first, and
    the run answered 500 with nothing dispatched."""
    project = make_project(client)
    make_chain(client, project["id"], ("Planner",), column="doing")
    card = _create(client, project["id"], agentic_execution=False)
    set_card(card["id"], column="doing", status="idle")

    with client.websocket_connect("/ws/runners") as runner:
        register_runner(runner, project["runner_token"])
        response = client.post(f"{API}/cards/{card['id']}/run")
        assert response.status_code == 200, response.text
        [dispatch] = _dispatches(sync_runner(runner))

    [run] = _runs(card["id"])
    assert run.job_id == uuid.UUID(dispatch["job_id"])

    async def registries(session: AsyncSession) -> list[uuid.UUID]:
        return list((await session.scalars(select(AgentRunContext.agent_run_id))).all())

    assert run_db(registries) == [run.id]


# ---------- refusals: the card stays as it was ----------


@pytest.mark.parametrize(
    "status", ["idle", "failed", "runner_disconnected", "cancelled", "success", "ready_for_review"]
)
def test_manual_run_dispatches_from_any_non_active_status(client: TestClient, status: str) -> None:
    """D10: terminal statuses and idle are all eligible, even with the agentic flag on."""
    project = make_project(client)
    agents = make_chain(client, project["id"], ("Planner", "Coder", "Reviewer"), column="doing")
    card = _create(client, project["id"], agentic_execution=True)
    set_card(card["id"], column="doing", status=status)

    with client.websocket_connect("/ws/runners") as runner:
        register_runner(runner, project["runner_token"])
        response = client.post(f"{API}/cards/{card['id']}/run")
        assert response.status_code == 200, response.text
        [dispatch] = _dispatches(sync_runner(runner))

    body = response.json()
    assert (body["column"], body["status"]) == ("doing", "running")
    assert body["agentic_execution"] is True
    assert [step["step_index"] for step in dispatch["steps"]] == [0, 1, 2]
    assert [step["agent_id"] for step in dispatch["steps"]] == [agent["id"] for agent in agents]
    runs = _runs(card["id"])
    assert len(runs) == 3
    assert {run.job_id for run in runs} == {uuid.UUID(dispatch["job_id"])}


def test_manual_run_dispatches_the_whole_chain_after_a_failure_with_the_flag_on(client: TestClient) -> None:
    """The user example: an enabled card failed in one step and Executar agentes re-runs from step 0."""
    project = make_project(client)
    agents = make_chain(client, project["id"], ("Planner", "Coder", "Reviewer"), column="doing")
    card = _create(client, project["id"], agentic_execution=True)
    set_card(card["id"], column="doing", status="failed", last_error="exit 1")
    previous_job = add_card_run(card, 0, agents[0]["id"], "success", output="the plan")
    add_card_run(card, 1, agents[1]["id"], "failed", job_id=previous_job)
    add_card_run(card, 2, agents[2]["id"], "skipped", job_id=previous_job)

    with client.websocket_connect("/ws/runners") as runner:
        register_runner(runner, project["runner_token"])
        response = client.post(f"{API}/cards/{card['id']}/run")
        assert response.status_code == 200, response.text
        [dispatch] = _dispatches(sync_runner(runner))

    assert [step["step_index"] for step in dispatch["steps"]] == [0, 1, 2]
    assert "previous_output" not in dispatch
    new_runs = [run for run in _runs(card["id"]) if run.job_id != previous_job]
    assert len(new_runs) == 3
    assert {run.job_id for run in new_runs} == {uuid.UUID(dispatch["job_id"])}
    assert all(run.retry_of_run_id is None for run in new_runs)
    stored = client.get(f"{API}/cards/{card['id']}").json()
    assert stored["agentic_execution"] is True


@pytest.mark.parametrize("status", ["running", "queued", "waiting_slot", "waiting_clone"])
def test_manual_run_refuses_a_card_with_an_active_run(client: TestClient, status: str) -> None:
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


def test_concurrent_manual_runs_create_a_single_job(client: TestClient) -> None:
    """D11: two requests read `failed`; the compare-and-set lets only the first one dispatch."""
    project = make_project(client)
    make_chain(client, project["id"], ("Coder",), column="doing")
    card = _create(client, project["id"], agentic_execution=True)
    set_card(card["id"], column="doing", status="failed")
    card_id = uuid.UUID(card["id"])

    async def race() -> None:
        async with db.session() as first, db.session() as second:
            mine = await first.get(TaskCard, card_id)
            theirs = await second.get(TaskCard, card_id)
            assert mine is not None and theirs is not None
            await orchestrator.run_card(first, mine)
            with pytest.raises(ConflictError):
                await orchestrator.run_card(second, theirs)

    asyncio.run(race())
    stored = client.get(f"{API}/cards/{card['id']}").json()
    assert stored["status"] == "queued"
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
