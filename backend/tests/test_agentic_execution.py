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
    assert [c["agentic_execution"] for c in board if c["type"] != "epic"] == [True]
    epic_cards = client.get(f"{API}/epics/{epic['id']}/cards").json()
    assert [c["agentic_execution"] for c in epic_cards if c["type"] != "epic"] == [True]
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


# ---------- end of a job ----------


def _advancing_board(client: TestClient, project: dict[str, Any]) -> None:
    """Doing auto-advances into Review, which has its own agent."""
    doing = make_agent(client, project["id"], **{**AGENT, "name": "Implementer"})
    review = make_agent(client, project["id"], **{**AGENT, "name": "Reviewer"})
    set_column_pipelines(
        client,
        project["id"],
        {
            "doing": ([{"agent_id": doing["id"]}], True),
            "review": ([{"agent_id": review["id"]}], False),
        },
    )


@pytest.mark.parametrize(
    ("flag", "column", "status", "dispatches"),
    [(True, "review", "running", 1), (False, "doing", "ready_for_review", 0)],
)
def test_successful_job_advances_only_with_the_flag_on(
    client: TestClient, flag: bool, column: str, status: str, dispatches: int
) -> None:
    project = make_project(client)
    _advancing_board(client, project)
    card = _create(client, project["id"], agentic_execution=flag)
    set_card(card["id"], column="doing", status="failed")

    with client.websocket_connect("/ws/runners") as runner:
        register_runner(runner, project["runner_token"])
        # Retry is manual, so it runs even with the flag off.
        assert client.post(f"{API}/cards/{card['id']}/retry").json()["status"] == "running"
        job = runner.receive_json()
        assert (job["type"], job["column"]) == ("JOB_DISPATCH", "doing")
        runner.send_json(
            {"type": "JOB_FINISHED", "task_id": card["id"], "job_id": job["job_id"], "status": "success"}
        )
        sent = _dispatches(sync_runner(runner))

    stored = client.get(f"{API}/cards/{card['id']}").json()
    assert (stored["column"], stored["status"]) == (column, status)
    assert len(sent) == dispatches
    if flag:
        assert sent[0]["column"] == "review"


@pytest.mark.parametrize(("result", "status"), [("failed", "failed"), ("cancelled", "cancelled")])
def test_failure_and_cancellation_do_not_advance_with_the_flag_off(
    client: TestClient, result: str, status: str
) -> None:
    project = make_project(client)
    _advancing_board(client, project)
    card = _create(client, project["id"], agentic_execution=False)
    set_card(card["id"], column="doing", status="failed")

    with client.websocket_connect("/ws/runners") as runner:
        register_runner(runner, project["runner_token"])
        assert client.post(f"{API}/cards/{card['id']}/retry").json()["status"] == "running"
        job = runner.receive_json()
        runner.send_json(
            {
                "type": "JOB_FINISHED",
                "task_id": card["id"],
                "job_id": job["job_id"],
                "status": result,
                "error": "exit 1",
            }
        )
        sent = _dispatches(sync_runner(runner))

    stored = client.get(f"{API}/cards/{card['id']}").json()
    assert (stored["column"], stored["status"]) == ("doing", status)
    assert sent == []


# ---------- dedicated endpoint (D5) ----------


def _set_flag(client: TestClient, card_id: str, value: bool) -> dict[str, Any]:
    response = client.patch(f"{API}/cards/{card_id}/agentic-execution", json={"agentic_execution": value})
    assert response.status_code == 200, response.text
    return response.json()


def test_dedicated_endpoint_changes_the_flag_outside_the_backlog(client: TestClient) -> None:
    project = make_project(client)
    card = _create(client, project["id"])
    set_card(card["id"], column="doing", status="ready_for_review")

    updated = _set_flag(client, card["id"], False)

    assert (updated["column"], updated["agentic_execution"]) == ("doing", False)
    assert client.get(f"{API}/cards/{card['id']}").json()["agentic_execution"] is False
    # Enabling it back keeps the card where it is and does not require a Backlog card.
    assert _set_flag(client, card["id"], True)["agentic_execution"] is True


@pytest.mark.parametrize("body", [{}, {"agentic_execution": None}, {"agentic_execution": True, "extra": 1}])
def test_dedicated_endpoint_validates_the_body(client: TestClient, body: dict[str, Any]) -> None:
    card = _create(client, make_project(client)["id"])
    response = client.patch(f"{API}/cards/{card['id']}/agentic-execution", json=body)
    assert response.status_code == 422, response.text


def test_dedicated_endpoint_refuses_archived_cards(client: TestClient) -> None:
    project = make_project(client)
    card = _create(client, project["id"])
    set_card(card["id"], is_archived=True)

    response = client.patch(f"{API}/cards/{card['id']}/agentic-execution", json={"agentic_execution": False})

    assert response.status_code == 409, response.text
    assert response.json()["code"] == "card_not_editable"
    assert client.get(f"{API}/cards/{card['id']}").json()["agentic_execution"] is True


@pytest.mark.parametrize("body", [{"title": "New"}, {"description": "New"}, {"epic_id": None}])
def test_general_patch_keeps_title_description_and_epic_restricted_to_the_backlog(
    client: TestClient, body: dict[str, Any]
) -> None:
    project = make_project(client)
    card = _create(client, project["id"])
    set_card(card["id"], column="doing")

    response = client.patch(f"{API}/cards/{card['id']}", json=body)

    assert response.status_code == 409, response.text
    assert response.json()["code"] == "card_not_editable"


def test_enabling_the_flag_does_not_dispatch(client: TestClient) -> None:
    project = make_project(client)
    _with_agent(client, project)
    card = _create(client, project["id"], agentic_execution=False)
    set_card(card["id"], column="doing")

    with client.websocket_connect("/ws/runners") as runner:
        register_runner(runner, project["runner_token"])
        updated = _set_flag(client, card["id"], True)
        sent = _dispatches(sync_runner(runner))

    assert (updated["column"], updated["status"], updated["agentic_execution"]) == ("doing", "idle", True)
    assert sent == []
    assert _runs(client, card["id"]) == []


# ---------- editing the type does not touch the job (D2) ----------


def test_type_only_edit_does_not_interrupt_a_running_job(client: TestClient) -> None:
    project = make_project(client)
    _advancing_board(client, project)
    card = _create(client, project["id"])
    set_card(card["id"], column="doing", status="failed")

    with client.websocket_connect("/ws/runners") as runner:
        register_runner(runner, project["runner_token"])
        assert client.post(f"{API}/cards/{card['id']}/retry").json()["status"] == "running"
        job = runner.receive_json()
        assert (job["type"], job["column"]) == ("JOB_DISPATCH", "doing")

        updated = client.patch(f"{API}/cards/{card['id']}", json={"type": "bug"})
        assert updated.status_code == 200, updated.text
        assert (updated.json()["type"], updated.json()["status"]) == ("bug", "running")
        assert updated.json()["current_job_id"] == job["job_id"]
        # The running job is neither cancelled nor dispatched again.
        assert [
            message for message in sync_runner(runner) if message["type"] in ("JOB_CANCEL", "JOB_DISPATCH")
        ] == []

        runner.send_json(
            {"type": "JOB_FINISHED", "task_id": card["id"], "job_id": job["job_id"], "status": "success"}
        )
        sent = _dispatches(sync_runner(runner))

    # The job ran to completion and advanced the card into Review as usual.
    stored = client.get(f"{API}/cards/{card['id']}").json()
    assert (stored["type"], stored["column"], stored["status"]) == ("bug", "review", "running")
    assert [message["column"] for message in sent] == ["review"]


# ---------- turning the flag off cancels the wait (D4) ----------


def _stored(client: TestClient, card_id: str) -> tuple[CardStatus, Any, int | None, bool]:
    async def work(session: Any) -> tuple[CardStatus, Any, int | None, bool]:
        card = await session.get(TaskCard, uuid.UUID(card_id))
        assert card is not None
        return card.status, card.queued_at, card.resume_step_index, card.agentic_execution

    return run_in_app(client, work)


@pytest.mark.parametrize("status", ["queued", "waiting_slot"])
def test_disabling_the_flag_cancels_the_wait_and_leaves_the_card_idle(
    client: TestClient, status: str
) -> None:
    project = make_project(client)
    card = _create(client, project["id"])
    set_card(card["id"], column="doing", status=status, queued_at=utcnow(), resume_step_index=1)

    updated = _set_flag(client, card["id"], False)

    assert updated["agentic_execution"] is False
    assert client.get(f"{API}/cards/{card['id']}").json()["status"] == "idle"
    assert _stored(client, card["id"]) == (CardStatus.IDLE, None, None, False)


def test_disabling_a_waiting_slot_card_broadcasts_the_slot_queue(client: TestClient) -> None:
    project = make_project(client)
    card = _create(client, project["id"])
    set_card(card["id"], column="doing", status="waiting_slot", queued_at=utcnow())

    with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
        _set_flag(client, card["id"], False)
        received = [browser.receive_json() for _ in range(3)]

    types = [message["type"] for message in received]
    assert "CARD_UPDATED" in types
    slot_queue = next(message for message in received if message["type"] == "SLOT_QUEUE")
    assert slot_queue["items"] == []


def test_disabling_the_flag_does_not_interrupt_a_running_job(client: TestClient) -> None:
    project = make_project(client)
    _advancing_board(client, project)
    card = _create(client, project["id"])
    set_card(card["id"], column="doing", status="failed")

    with client.websocket_connect("/ws/runners") as runner:
        register_runner(runner, project["runner_token"])
        # Retry is manual, so the job starts even though the endpoint will turn the flag off.
        assert client.post(f"{API}/cards/{card['id']}/retry").json()["status"] == "running"
        job = runner.receive_json()
        assert (job["type"], job["column"]) == ("JOB_DISPATCH", "doing")

        updated = _set_flag(client, card["id"], False)
        assert updated["status"] == "running"
        assert [m["type"] for m in sync_runner(runner) if m["type"] == "JOB_CANCEL"] == []

        runner.send_json(
            {"type": "JOB_FINISHED", "task_id": card["id"], "job_id": job["job_id"], "status": "success"}
        )
        sent = _dispatches(sync_runner(runner))

    stored = client.get(f"{API}/cards/{card['id']}").json()
    # The job ran to completion and did not advance the card into Review.
    assert (stored["column"], stored["status"], stored["agentic_execution"]) == (
        "doing",
        "ready_for_review",
        False,
    )
    assert sent == []


# ---------- Play (isolated step) ----------


@pytest.mark.parametrize("flag", [True, False])
def test_play_runs_with_the_flag_and_never_advances_or_changes_it(client: TestClient, flag: bool) -> None:
    project = make_project(client)
    _advancing_board(client, project)
    card = _create(client, project["id"], agentic_execution=flag)
    set_card(card["id"], column="doing", status="failed")
    agent_id = client.get(f"{API}/cards/{card['id']}/chain").json()["steps"][0]["agent_id"]

    with client.websocket_connect("/ws/runners") as runner:
        register_runner(runner, project["runner_token"])
        played = client.post(f"{API}/cards/{card['id']}/steps/0/run", json={"agent_id": agent_id})
        assert played.status_code == 200, played.text
        assert played.json()["status"] == "running"
        job = runner.receive_json()
        assert (job["type"], job["column"]) == ("JOB_DISPATCH", "doing")
        runner.send_json(
            {"type": "JOB_FINISHED", "task_id": card["id"], "job_id": job["job_id"], "status": "success"}
        )
        sent = _dispatches(sync_runner(runner))

    assert sent == []
    stored = client.get(f"{API}/cards/{card['id']}").json()
    assert (stored["column"], stored["status"], stored["agentic_execution"]) == (
        "doing",
        "ready_for_review",
        flag,
    )
    assert client.get(f"{API}/cards/{card['id']}/chain").json()["isolated_step_index"] is None


def test_play_success_in_the_final_column_neither_archives_nor_advances(client: TestClient) -> None:
    project = make_project(client)
    (agent,) = make_chain(client, project["id"], ("Deployer",), column="production")
    card = chain_card(client, project["id"], "failed")
    set_card(card["id"], column="production", agentic_execution=True)

    with client.websocket_connect("/ws/runners") as runner:
        register_runner(runner, project["runner_token"])
        played = client.post(
            f"{API}/cards/{card['id']}/steps/0/run", json={"agent_id": agent["id"]}
        )
        assert played.status_code == 200, played.text
        job = runner.receive_json()
        runner.send_json(
            {"type": "JOB_FINISHED", "task_id": card["id"], "job_id": job["job_id"], "status": "success"}
        )
        assert _dispatches(sync_runner(runner)) == []

    stored = client.get(f"{API}/cards/{card['id']}").json()
    assert (stored["column"], stored["status"], stored["is_archived"]) == (
        "production",
        "ready_for_review",
        False,
    )
    assert client.get(f"{API}/cards/{card['id']}/chain").json()["isolated_step_index"] is None
