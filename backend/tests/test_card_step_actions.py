"""Restart and stop one agent of a card's chain (feature 016, contracts/card-steps-api.md)."""

import asyncio
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession

from app.core.database import db
from app.models import TaskCard
from app.models.mixins import utcnow
from app.services.errors import CardBusyError
from app.services.orchestrator import orchestrator
from tests.conftest import (
    add_card_run,
    bearer,
    chain_card,
    get_user,
    issue,
    issue_token,
    machine_online,
    make_chain,
    make_project,
    run_db,
    run_in_app,
    set_card,
    set_column_pipelines,
    set_machine_limit,
    sync_runner,
)
from tests.test_websocket_protocol import register

API = "/api/v1"


def _restart(client: TestClient, card_id: str, step: int, agent_id: str, **kwargs: Any) -> Any:
    return client.post(f"{API}/cards/{card_id}/steps/{step}/restart", json={"agent_id": agent_id}, **kwargs)


def _stop(client: TestClient, card_id: str, step: int, agent_id: str, **kwargs: Any) -> Any:
    return client.post(f"{API}/cards/{card_id}/steps/{step}/stop", json={"agent_id": agent_id}, **kwargs)


def _card(client: TestClient, card_id: str) -> dict[str, Any]:
    return client.get(f"{API}/cards/{card_id}").json()


def _runs(client: TestClient, card_id: str) -> list[dict[str, Any]]:
    return client.get(f"{API}/cards/{card_id}/runs").json()


def _sync(runner: WebSocketTestSession) -> None:
    """Round trip that guarantees the runner's earlier messages were handled, and that nothing else was sent."""
    runner.send_json({"type": "HEARTBEAT"})
    assert runner.receive_json() == {"type": "HEARTBEAT_ACK"}


def _failed_at_coder(
    client: TestClient, *, auto_advance: bool = False, chain_previous: bool = True
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any], uuid.UUID]:
    """Planner → Coder → Reviewer in Doing; the last job failed at Coder."""
    project = make_project(client)
    agents = make_chain(client, project["id"], auto_advance=auto_advance, chain_previous=chain_previous)
    card = chain_card(client, project["id"], "failed", last_error="exit 1")
    job = add_card_run(card, 0, agents[0]["id"], "success", output="the plan")
    add_card_run(card, 1, agents[1]["id"], "failed", job_id=job)
    add_card_run(card, 2, agents[2]["id"], "skipped", job_id=job)
    return project, agents, card, job


# ---------- US1: restart ----------


def test_restart_dispatches_from_the_step_with_the_previous_output(client: TestClient) -> None:
    project, agents, card, old_job = _failed_at_coder(client)
    before = _runs(client, card["id"])
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        response = _restart(client, card["id"], 1, agents[1]["id"])
        assert response.status_code == 200, response.text
        restarted = response.json()
        assert restarted["status"] == "running" and restarted["last_error"] is None
        assert restarted["current_job_id"] not in (None, str(old_job))

        dispatch = runner.receive_json()
        assert dispatch["type"] == "JOB_DISPATCH" and dispatch["job_id"] == restarted["current_job_id"]
        assert [(s["step_index"], s["name"]) for s in dispatch["steps"]] == [(1, "Coder"), (2, "Reviewer")]
        assert dispatch["previous_output"] == "the plan"
        assert dispatch["branch_name"] == "feature/fix-login" and dispatch["column"] == "doing"

    runs = _runs(client, card["id"])
    new = [(r["step_index"], r["status"]) for r in runs if r["job_id"] == restarted["current_job_id"]]
    assert new == [(1, "pending"), (2, "pending")] or new == [(1, "skipped"), (2, "skipped")]
    # The previous job is kept as it was (FR-010).
    old = [r for r in runs if r["job_id"] == str(old_job)]
    assert [(r["step_index"], r["status"], r["output"]) for r in old] == [
        (r["step_index"], r["status"], r["output"]) for r in before
    ]


def test_restart_of_an_unchained_step_sends_no_previous_output(client: TestClient) -> None:
    project, agents, card, _ = _failed_at_coder(client, chain_previous=False)
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        assert _restart(client, card["id"], 1, agents[1]["id"]).status_code == 200
        assert runner.receive_json()["previous_output"] is None


def test_restart_of_the_first_step_runs_the_whole_chain(client: TestClient) -> None:
    project, agents, card, _ = _failed_at_coder(client)
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        assert _restart(client, card["id"], 0, agents[0]["id"]).status_code == 200
        dispatch = runner.receive_json()
        assert [s["step_index"] for s in dispatch["steps"]] == [0, 1, 2]
        assert dispatch["previous_output"] is None


def test_single_agent_chain_can_restart(client: TestClient) -> None:
    project = make_project(client)
    (solo,) = make_chain(client, project["id"], ("Solo",))
    card = chain_card(client, project["id"], "failed")
    add_card_run(card, 0, solo["id"], "failed")
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        assert _restart(client, card["id"], 0, solo["id"]).json()["status"] == "running"
        assert [s["name"] for s in runner.receive_json()["steps"]] == ["Solo"]


def test_restart_of_a_successful_step_is_allowed(client: TestClient) -> None:
    project = make_project(client)
    agents = make_chain(client, project["id"], ("Planner", "Coder"))
    card = chain_card(client, project["id"], "ready_for_review")
    job = add_card_run(card, 0, agents[0]["id"], "success", output="plan")
    add_card_run(card, 1, agents[1]["id"], "success", job_id=job)
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        assert _restart(client, card["id"], 1, agents[1]["id"]).status_code == 200
        assert [s["step_index"] for s in runner.receive_json()["steps"]] == [1]


@pytest.mark.parametrize(("auto_advance", "expected"), [(True, ("review", "idle")), (False, ("doing", "ready_for_review"))])
def test_restarted_job_finishes_like_the_automatic_flow(
    client: TestClient, auto_advance: bool, expected: tuple[str, str]
) -> None:
    project, agents, card, _ = _failed_at_coder(client, auto_advance=auto_advance)
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        _restart(client, card["id"], 1, agents[1]["id"])
        job_id = runner.receive_json()["job_id"]
        for step in (1, 2):
            runner.send_json({"type": "AGENT_RUN_STARTED", "job_id": job_id, "step_index": step})
            runner.send_json(
                {"type": "AGENT_RUN_FINISHED", "job_id": job_id, "step_index": step, "status": "success", "output": "ok"}
            )
        runner.send_json({"type": "JOB_FINISHED", "task_id": card["id"], "job_id": job_id, "status": "success"})
        _sync(runner)
    stored = _card(client, card["id"])
    assert (stored["column"], stored["status"]) == expected
    statuses = [(r["step_index"], r["status"]) for r in _runs(client, card["id"]) if r["job_id"] == job_id]
    assert statuses == [(1, "success"), (2, "success")]


@pytest.mark.parametrize(
    ("setup", "step", "agent", "code"),
    [
        ({"status": "idle"}, 1, 1, "card_not_restartable"),
        ({"is_archived": True}, 1, 1, "card_not_restartable"),
        ({"status": "running"}, 1, 1, "card_busy"),
        ({}, 1, 2, "chain_changed"),
        ({}, 5, 1, "chain_changed"),
        ({}, 2, 2, "previous_step_not_done"),
    ],
)
def test_restart_conflicts_leave_the_card_unchanged(
    client: TestClient, setup: dict[str, Any], step: int, agent: int, code: str
) -> None:
    _, agents, card, _ = _failed_at_coder(client)
    if setup:
        set_card(card["id"], **setup)
    before = _card(client, card["id"])
    runs_before = _runs(client, card["id"])
    response = _restart(client, card["id"], step, agents[agent]["id"])
    assert response.status_code == 409 and response.json()["code"] == code, response.text
    assert _card(client, card["id"]) == before
    assert _runs(client, card["id"]) == runs_before


def test_restart_messages_are_in_portuguese(client: TestClient) -> None:
    _, agents, card, _ = _failed_at_coder(client)
    response = _restart(client, card["id"], 2, agents[2]["id"])
    assert response.json()["detail"] == (
        "Só é possível reiniciar um agente cujos agentes anteriores concluíram com sucesso."
    )


def test_restart_in_archived_epic_is_refused(client: TestClient) -> None:
    project, agents, card, _ = _failed_at_coder(client)
    epic = client.post(f"{API}/projects/{project['id']}/epics", json={"title": "D"}).json()
    set_card(card["id"], epic_id=uuid.UUID(epic["id"]))
    client.post(f"{API}/projects/{project['id']}/epics/{epic['id']}/archive", json={"reason": "Done"})
    response = _restart(client, card["id"], 1, agents[1]["id"])
    assert response.status_code == 409 and response.json()["code"] == "epic_archived"


def test_read_only_token_cannot_restart_or_stop(client: TestClient) -> None:
    _, agents, card, _ = _failed_at_coder(client)
    _, token = issue(scope="read")
    assert _restart(client, card["id"], 1, agents[1]["id"], headers=bearer(token)).status_code == 403
    assert _stop(client, card["id"], 1, agents[1]["id"], headers=bearer(token)).status_code == 403
    assert client.get(f"{API}/cards/{card['id']}/chain", headers=bearer(token)).status_code == 200


def test_restart_body_is_validated(client: TestClient) -> None:
    _, _, card, _ = _failed_at_coder(client)
    assert client.post(f"{API}/cards/{card['id']}/steps/1/restart", json={}).status_code == 422
    assert client.post(f"{API}/cards/{card['id']}/steps/1/restart", json={"agent_id": "x"}).status_code == 422


# ---------- US1: queue and concurrency ----------


def test_queued_restart_resumes_when_the_runner_connects(client: TestClient) -> None:
    project, agents, card, _ = _failed_at_coder(client)
    queued = _restart(client, card["id"], 1, agents[1]["id"]).json()
    assert (queued["status"], queued["resume_step_index"]) == ("queued", 1)
    chain = client.get(f"{API}/cards/{card['id']}/chain").json()
    assert chain["resume_step_index"] == 1
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        dispatch = runner.receive_json()
        assert [s["step_index"] for s in dispatch["steps"]] == [1, 2]
        assert dispatch["previous_output"] == "the plan"
        _sync(runner)
        stored = _card(client, card["id"])
        assert stored["resume_step_index"] is None and stored["current_job_id"] == dispatch["job_id"]


def test_queued_restart_fails_when_the_chain_changed(client: TestClient) -> None:
    """Coder is removed while the restart waits: Reviewer moves to step 1, whose last run is Coder's."""
    project, agents, card, _ = _failed_at_coder(client)
    assert _restart(client, card["id"], 1, agents[1]["id"]).json()["status"] == "queued"
    steps = [{"agent_id": agents[0]["id"]}, {"agent_id": agents[2]["id"], "chain_previous": True}]
    set_column_pipelines(client, project["id"], {"doing": (steps, False)})
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        _sync(runner)  # no JOB_DISPATCH before the ack
    stored = _card(client, card["id"])
    assert (stored["status"], stored["resume_step_index"]) == ("failed", None)
    assert "A cadeia da coluna mudou" in stored["last_error"] and "Tentar novamente" in stored["last_error"]


def test_retry_runs_the_whole_chain_over_a_queued_restart(client: TestClient) -> None:
    project, agents, card, _ = _failed_at_coder(client)
    _restart(client, card["id"], 1, agents[1]["id"])
    with client.websocket_connect("/ws/runners") as runner:
        set_card(card["id"], status="failed", resume_step_index=1)
        register(runner, project["runner_token"])
        retried = client.post(f"{API}/cards/{card['id']}/retry").json()
        assert (retried["status"], retried["resume_step_index"]) == ("running", None)
        dispatch = runner.receive_json()
        assert [s["step_index"] for s in dispatch["steps"]] == [0, 1, 2]
        assert dispatch["previous_output"] is None


def test_move_and_cancel_clear_the_resume_step(client: TestClient) -> None:
    _, agents, card, _ = _failed_at_coder(client)
    _restart(client, card["id"], 1, agents[1]["id"])
    moved = client.post(f"{API}/cards/{card['id']}/move", json={"column": "todo"}).json()
    assert (moved["column"], moved["resume_step_index"]) == ("todo", None)

    set_card(card["id"], column="doing", status="running", resume_step_index=1, current_job_id=uuid.uuid4())
    cancelled = client.post(f"{API}/cards/{card['id']}/cancel").json()
    assert (cancelled["status"], cancelled["resume_step_index"]) == ("cancelled", None)


def test_concurrent_restarts_create_a_single_job(client: TestClient) -> None:
    """Two requests read `failed`; the compare-and-set lets only the first one through (R8)."""
    _, agents, card, _ = _failed_at_coder(client)
    card_id, coder = uuid.UUID(card["id"]), uuid.UUID(agents[1]["id"])

    async def race() -> None:
        async with db.session() as first, db.session() as second:
            mine = await first.get(TaskCard, card_id)
            theirs = await second.get(TaskCard, card_id)
            assert mine is not None and theirs is not None
            await orchestrator.restart_step(first, mine, 1, coder)
            with pytest.raises(CardBusyError):
                await orchestrator.restart_step(second, theirs, 1, coder)

    asyncio.run(race())
    assert _card(client, card["id"])["status"] == "queued"


def test_concurrent_restarts_with_runner_dispatch_once(client: TestClient) -> None:
    project, agents, card, _ = _failed_at_coder(client)
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        first = _restart(client, card["id"], 1, agents[1]["id"])
        second = _restart(client, card["id"], 1, agents[1]["id"])
        assert (first.status_code, second.status_code) == (200, 409)
        assert second.json()["code"] == "card_busy"
        assert runner.receive_json()["type"] == "JOB_DISPATCH"
        _sync(runner)
    jobs = {r["job_id"] for r in _runs(client, card["id"])}
    assert len(jobs) == 2  # the failed job and one restart


# ---------- US2: stop ----------


def _running_card(client: TestClient) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    project = make_project(client)
    agents = make_chain(client, project["id"], ("Coder", "Reviewer"))
    card = client.post(f"{API}/projects/{project['id']}/cards", json={"title": "Fix login"}).json()
    return project, agents, card


def test_stop_cancels_the_job_and_skips_the_next_steps(client: TestClient) -> None:
    project, agents, card = _running_card(client)
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        client.post(f"{API}/cards/{card['id']}/move", json={"column": "doing"})
        job_id = runner.receive_json()["job_id"]
        runner.send_json({"type": "AGENT_RUN_STARTED", "job_id": job_id, "step_index": 0})
        _sync(runner)

        pending = _stop(client, card["id"], 1, agents[1]["id"])
        assert pending.status_code == 409 and pending.json()["code"] == "agent_not_running"
        other = _stop(client, card["id"], 0, agents[1]["id"])
        assert other.status_code == 409 and other.json()["code"] == "chain_changed"

        stopped = _stop(client, card["id"], 0, agents[0]["id"])
        assert stopped.status_code == 200, stopped.text
        assert (stopped.json()["status"], stopped.json()["current_job_id"]) == ("cancelled", None)
        assert runner.receive_json() == {"type": "JOB_CANCEL", "task_id": card["id"], "job_id": job_id}

        again = _stop(client, card["id"], 0, agents[0]["id"])
        assert again.status_code == 409 and again.json()["code"] == "agent_not_running"

    runs = _runs(client, card["id"])
    assert [(r["step_index"], r["status"]) for r in runs] == [(0, "cancelled"), (1, "skipped")]
    chain = client.get(f"{API}/cards/{card['id']}/chain").json()
    assert [(s["can_restart"], s["can_stop"]) for s in chain["steps"]] == [(True, False), (False, False)]


def test_stop_when_the_card_is_not_running(client: TestClient) -> None:
    _, agents, card, _ = _failed_at_coder(client)
    response = _stop(client, card["id"], 1, agents[1]["id"])
    assert response.status_code == 409 and response.json()["code"] == "agent_not_running"
    assert response.json()["detail"] == "Este agente não está em execução."


# ---------- US3: latest agent version ----------


def _edit(client: TestClient, project_id: str, agent_id: str, prompt: str) -> None:
    response = client.patch(f"{API}/projects/{project_id}/agents/{agent_id}", json={"prompt": prompt})
    assert response.status_code == 200, response.text


def test_restart_uses_the_current_agent_versions(client: TestClient) -> None:
    project, agents, card, old_job = _failed_at_coder(client)
    set_card(card["id"], status="cancelled")
    _edit(client, project["id"], agents[1]["id"], "Code it carefully")
    _edit(client, project["id"], agents[2]["id"], "Review strictly")
    chain = client.get(f"{API}/cards/{card['id']}/chain").json()
    assert [s["agent_version"] for s in chain["steps"]] == [1, 2, 2]

    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        new_job = _restart(client, card["id"], 1, agents[1]["id"]).json()["current_job_id"]
        dispatch = runner.receive_json()
    assert [(s["version"], s["prompt"]) for s in dispatch["steps"]] == [
        (2, "Code it carefully"),
        (2, "Review strictly"),
    ]
    runs = _runs(client, card["id"])
    assert [r["agent_snapshot"]["version"] for r in runs if r["job_id"] == new_job] == [2, 2]
    assert [r["agent_snapshot"]["version"] for r in runs if r["job_id"] == str(old_job)] == [1, 1, 1]


def test_queued_restart_uses_the_version_at_dispatch(client: TestClient) -> None:
    project, agents, card, _ = _failed_at_coder(client)
    _restart(client, card["id"], 1, agents[1]["id"])
    _edit(client, project["id"], agents[1]["id"], "Edited while queued")
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        dispatch = runner.receive_json()
    assert (dispatch["steps"][0]["version"], dispatch["steps"][0]["prompt"]) == (2, "Edited while queued")


# ---------- retry_of_run_id (registro de chamadas, D6) ----------


def _retry_of(job_id: str) -> dict[int, uuid.UUID | None]:
    """`step_index -> retry_of_run_id` of the runs of a job."""
    from sqlalchemy import select

    from app.models import AgentRun

    async def work(session: Any) -> dict[int, uuid.UUID | None]:
        rows = await session.scalars(select(AgentRun).where(AgentRun.job_id == uuid.UUID(job_id)))
        return {r.step_index: r.retry_of_run_id for r in rows}

    return run_db(work)


def _run_ids(job_id: uuid.UUID) -> dict[int, uuid.UUID]:
    from sqlalchemy import select

    from app.models import AgentRun

    async def work(session: Any) -> dict[int, uuid.UUID]:
        rows = await session.scalars(select(AgentRun).where(AgentRun.job_id == job_id))
        return {r.step_index: r.id for r in rows}

    return run_db(work)


def test_retry_links_every_step_to_the_previous_run_of_the_same_step(client: TestClient) -> None:
    project, _, card, old_job = _failed_at_coder(client)
    old = _run_ids(old_job)
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        retried = client.post(f"{API}/cards/{card['id']}/retry").json()
        runner.receive_json()
    assert _retry_of(retried["current_job_id"]) == {0: old[0], 1: old[1], 2: old[2]}


def test_restart_links_the_restarted_steps_to_their_previous_runs(client: TestClient) -> None:
    project, agents, card, old_job = _failed_at_coder(client)
    old = _run_ids(old_job)
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        restarted = _restart(client, card["id"], 1, agents[1]["id"]).json()
        runner.receive_json()
    assert _retry_of(restarted["current_job_id"]) == {1: old[1], 2: old[2]}


def test_a_second_retry_points_to_the_latest_run(client: TestClient) -> None:
    project, _, card, _ = _failed_at_coder(client)
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        first = client.post(f"{API}/cards/{card['id']}/retry").json()
        runner.receive_json()
        first_runs = _run_ids(uuid.UUID(first["current_job_id"]))
        set_card(card["id"], status="failed")
        second = client.post(f"{API}/cards/{card['id']}/retry").json()
        runner.receive_json()
    assert _retry_of(second["current_job_id"]) == first_runs


def test_queued_restart_keeps_the_link_when_it_resumes(client: TestClient) -> None:
    project, agents, card, old_job = _failed_at_coder(client)
    old = _run_ids(old_job)
    _restart(client, card["id"], 1, agents[1]["id"])
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        dispatch = runner.receive_json()
    assert _retry_of(dispatch["job_id"]) == {1: old[1], 2: old[2]}


def test_moving_the_card_back_does_not_link_runs(client: TestClient) -> None:
    project, _, card, _ = _failed_at_coder(client)
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        assert client.post(f"{API}/cards/{card['id']}/move", json={"column": "todo"}).status_code == 200
        moved = client.post(f"{API}/cards/{card['id']}/move", json={"column": "doing"})
        assert moved.status_code == 200, moved.text
        job = moved.json()["current_job_id"]
    assert job is not None
    assert set(_retry_of(job).values()) == {None}


def test_epic_card_retry_and_restart_return_409(client: TestClient) -> None:
    project = make_project(client)
    agents = make_chain(client, project["id"], ("Coder",), column="doing")
    card = chain_card(client, project["id"], "failed")
    set_card(card["id"], type="epic", status="failed")

    retried = client.post(f"{API}/cards/{card['id']}/retry")
    assert retried.status_code == 409, retried.text
    assert retried.json()["code"] == "epic_card_agent_forbidden"

    restarted = _restart(client, card["id"], 0, agents[0]["id"])
    assert restarted.status_code == 409, restarted.text
    assert restarted.json()["code"] == "epic_card_agent_forbidden"


# ---------- Play: run one agent ----------


def _play(client: TestClient, card_id: str, step: int, agent_id: str, **kwargs: Any) -> Any:
    return client.post(f"{API}/cards/{card_id}/steps/{step}/run", json={"agent_id": agent_id}, **kwargs)


def _play_ready(client: TestClient) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    """Planner succeeded, Coder not run yet, card failed: Coder is runnable on its own."""
    project = make_project(client)
    agents = make_chain(client, project["id"])
    card = chain_card(client, project["id"], "failed")
    add_card_run(card, 0, agents[0]["id"], "success", output="the plan")
    return project, agents, card


def test_play_dispatches_a_single_step_with_the_previous_output_and_isolated_runs(client: TestClient) -> None:
    project, agents, card = _play_ready(client)
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        response = _play(client, card["id"], 1, agents[1]["id"])
        assert response.status_code == 200, response.text
        played = response.json()
        assert played["status"] == "running"
        dispatch = runner.receive_json()
        assert dispatch["type"] == "JOB_DISPATCH" and dispatch["job_id"] == played["current_job_id"]
        assert [(s["step_index"], s["name"], s["agent_id"]) for s in dispatch["steps"]] == [
            (1, "Coder", agents[1]["id"])
        ]
        assert dispatch["previous_output"] == "the plan"
        _sync(runner)

    chain = client.get(f"{API}/cards/{card['id']}/chain").json()
    assert chain["isolated_step_index"] == 1
    new_runs = [r for r in _runs(client, card["id"]) if r["job_id"] == played["current_job_id"]]
    assert len(new_runs) == 1
    assert (new_runs[0]["step_index"], new_runs[0]["isolated"]) == (1, True)
    assert _retry_of(played["current_job_id"]) == {1: None}


def test_play_step_zero_and_missing_previous_success_send_no_input(client: TestClient) -> None:
    project = make_project(client)
    agents = make_chain(client, project["id"])
    card = chain_card(client, project["id"], "failed")
    add_card_run(card, 0, agents[0]["id"], "failed", output="broken")
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        assert _play(client, card["id"], 1, agents[1]["id"]).status_code == 200
        assert runner.receive_json()["previous_output"] is None
        _sync(runner)


def test_play_step_zero_sends_no_previous_output_even_when_chained(client: TestClient) -> None:
    project = make_project(client)
    agents = make_chain(client, project["id"])
    card = chain_card(client, project["id"], "failed")
    add_card_run(card, 0, agents[0]["id"], "cancelled")
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        assert _play(client, card["id"], 0, agents[0]["id"]).status_code == 200
        dispatch = runner.receive_json()
        assert [s["step_index"] for s in dispatch["steps"]] == [0]
        assert dispatch["previous_output"] is None
        _sync(runner)


@pytest.mark.parametrize(
    ("setup", "step", "agent", "code"),
    [
        ({"is_archived": True}, 1, 1, "card_not_restartable"),
        ({"status": "running"}, 1, 1, "card_busy"),
        ({"status": "queued"}, 1, 1, "card_busy"),
        ({"status": "waiting_slot"}, 1, 1, "card_busy"),
        ({"status": "waiting_clone"}, 1, 1, "card_busy"),
        ({}, 1, 2, "chain_changed"),
        ({}, 5, 1, "chain_changed"),
        ({}, 0, 0, "step_not_runnable"),
    ],
)
def test_play_conflicts_leave_the_card_unchanged(
    client: TestClient, setup: dict[str, Any], step: int, agent: int, code: str
) -> None:
    _, agents, card = _play_ready(client)
    if setup:
        set_card(card["id"], **setup)
    before = _card(client, card["id"])
    runs_before = _runs(client, card["id"])
    response = _play(client, card["id"], step, agents[agent]["id"])
    assert response.status_code == 409 and response.json()["code"] == code, response.text
    assert _card(client, card["id"]) == before
    assert _runs(client, card["id"]) == runs_before


def test_play_epic_card_and_read_only_token_are_refused(client: TestClient) -> None:
    project, agents, card = _play_ready(client)
    set_card(card["id"], type="epic")
    response = _play(client, card["id"], 1, agents[1]["id"])
    assert response.status_code == 409 and response.json()["code"] == "epic_card_agent_forbidden"
    set_card(card["id"], type="task")
    _, token = issue(scope="read")
    assert _play(client, card["id"], 1, agents[1]["id"], headers=bearer(token)).status_code == 403


def test_play_body_is_validated(client: TestClient) -> None:
    _, _, card = _play_ready(client)
    assert client.post(f"{API}/cards/{card['id']}/steps/1/run", json={}).status_code == 422
    assert client.post(f"{API}/cards/{card['id']}/steps/1/run", json={"agent_id": "x"}).status_code == 422


def test_queued_play_preserves_the_mark_and_dispatches_when_a_runner_connects(client: TestClient) -> None:
    project, agents, card = _play_ready(client)
    queued = _play(client, card["id"], 1, agents[1]["id"]).json()
    assert queued["status"] == "queued"
    chain = client.get(f"{API}/cards/{card['id']}/chain").json()
    assert (chain["card_status"], chain["isolated_step_index"], chain["resume_step_index"]) == ("queued", 1, None)

    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        dispatch = runner.receive_json()
        assert [(s["step_index"], s["name"]) for s in dispatch["steps"]] == [(1, "Coder")]
        assert dispatch["previous_output"] == "the plan"
        _sync(runner)

    runs = [r for r in _runs(client, card["id"]) if r["job_id"] == dispatch["job_id"]]
    assert [(r["step_index"], r["isolated"]) for r in runs] == [(1, True)]
    assert _retry_of(dispatch["job_id"]) == {1: None}
    chain = client.get(f"{API}/cards/{card['id']}/chain").json()
    assert (chain["card_status"], chain["isolated_step_index"]) == ("running", 1)


def test_play_waits_for_a_slot_with_the_mark_and_dispatches_via_the_queue(client: TestClient) -> None:
    project, agents, card = _play_ready(client)
    blocker = chain_card(client, project["id"], "failed")
    set_machine_limit(1)
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        assert _play(client, blocker["id"], 0, agents[0]["id"]).json()["status"] == "running"
        blocker_dispatch = runner.receive_json()
        played = _play(client, card["id"], 1, agents[1]["id"]).json()
        assert played["status"] == "waiting_slot"
        chain = client.get(f"{API}/cards/{card['id']}/chain").json()
        assert (chain["card_status"], chain["isolated_step_index"], chain["resume_step_index"]) == (
            "waiting_slot",
            1,
            None,
        )
        assert sync_runner(runner) == []

        runner.send_json(
            {
                "type": "JOB_FINISHED",
                "task_id": blocker["id"],
                "job_id": blocker_dispatch["job_id"],
                "status": "failed",
            }
        )
        dispatches = [m for m in sync_runner(runner) if m["type"] == "JOB_DISPATCH"]
    assert len(dispatches) == 1
    assert dispatches[0]["task_id"] == card["id"]
    assert [s["step_index"] for s in dispatches[0]["steps"]] == [1]
    assert dispatches[0]["previous_output"] == "the plan"


def test_play_waits_for_the_clone_with_the_mark(client: TestClient) -> None:
    project, agents, card = _play_ready(client)
    token = issue_token(client, name="laptop-no-clone")["token"]
    with machine_online(client, token, "laptop", sync=False) as runner:
        played = _play(client, card["id"], 1, agents[1]["id"]).json()
        assert played["status"] == "waiting_clone"
        chain = client.get(f"{API}/cards/{card['id']}/chain").json()
        assert (chain["card_status"], chain["isolated_step_index"], chain["resume_step_index"]) == (
            "waiting_clone",
            1,
            None,
        )
        assert sync_runner(runner) == []


def test_clone_missing_returns_the_play_to_the_clone_wait_with_the_mark(client: TestClient) -> None:
    project, agents, card = _play_ready(client)
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        played = _play(client, card["id"], 1, agents[1]["id"]).json()
        dispatch = runner.receive_json()
        runner.send_json(
            {
                "type": "JOB_FINISHED",
                "task_id": card["id"],
                "job_id": dispatch["job_id"],
                "status": "failed",
                "error_code": "clone_missing",
            }
        )
        sync_runner(runner)
        chain = client.get(f"{API}/cards/{card['id']}/chain").json()
        assert (chain["card_status"], chain["isolated_step_index"], chain["resume_step_index"]) == (
            "waiting_clone",
            1,
            None,
        )
        assert _card(client, card["id"])["status"] == "waiting_clone"


def test_queued_play_fails_with_chain_changed_when_the_agent_changes(client: TestClient) -> None:
    project, agents, card = _play_ready(client)
    assert _play(client, card["id"], 1, agents[1]["id"]).json()["status"] == "queued"
    steps = [
        {"agent_id": agents[0]["id"]},
        {"agent_id": agents[2]["id"], "chain_previous": True},
    ]
    set_column_pipelines(client, project["id"], {"doing": (steps, False)})

    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        _sync(runner)

    stored = _card(client, card["id"])
    assert stored["status"] == "failed"
    assert stored["last_error"].startswith("Não foi possível retomar a partir do agente 2: ")
    assert "A cadeia da coluna mudou" in stored["last_error"]
    chain = client.get(f"{API}/cards/{card['id']}/chain").json()
    assert (chain["isolated_step_index"], chain["resume_step_index"]) == (None, None)


def test_concurrent_play_clicks_create_one_job_and_the_second_gets_card_busy(client: TestClient) -> None:
    project, agents, card = _play_ready(client)
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        first = _play(client, card["id"], 1, agents[1]["id"])
        second = _play(client, card["id"], 1, agents[1]["id"])
        assert (first.status_code, second.status_code) == (200, 409)
        assert second.json()["code"] == "card_busy"
        assert runner.receive_json()["type"] == "JOB_DISPATCH"
        _sync(runner)
    jobs = {r["job_id"] for r in _runs(client, card["id"])}
    assert len(jobs) == 2  # the previous job plus one Play job


def test_concurrent_play_compare_and_set_lets_only_one_through(client: TestClient) -> None:
    _, agents, card = _play_ready(client)
    card_id, coder, owner = uuid.UUID(card["id"]), uuid.UUID(agents[1]["id"]), get_user().id

    async def race() -> None:
        async with db.session() as first, db.session() as second:
            mine = await first.get(TaskCard, card_id)
            theirs = await second.get(TaskCard, card_id)
            assert mine is not None and theirs is not None
            await orchestrator.run_step(first, mine, 1, coder, requested_by=owner)
            with pytest.raises(CardBusyError):
                await orchestrator.run_step(second, theirs, 1, coder, requested_by=owner)

    asyncio.run(race())
    chain = client.get(f"{API}/cards/{card['id']}/chain").json()
    assert (chain["card_status"], chain["isolated_step_index"]) == ("queued", 1)


def test_auto_resume_of_a_play_dispatches_only_the_step_without_retry_link(client: TestClient) -> None:
    project, agents, card = _play_ready(client)
    set_card(
        card["id"],
        status="runner_disconnected",
        isolated_step_index=1,
        isolated_agent_id=uuid.UUID(agents[1]["id"]),
        resume_step_index=None,
        runner_disconnected_at=utcnow(),
        requested_by_id=get_user().id,
    )
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        dispatches = [m for m in sync_runner(runner) if m["type"] == "JOB_DISPATCH"]
    [dispatch] = dispatches
    assert [s["step_index"] for s in dispatch["steps"]] == [1]
    assert dispatch["previous_output"] == "the plan"
    assert _retry_of(dispatch["job_id"]) == {1: None}
    runs = [r for r in _runs(client, card["id"]) if r["job_id"] == dispatch["job_id"]]
    assert [(r["step_index"], r["isolated"]) for r in runs] == [(1, True)]


def test_retry_over_a_queued_play_runs_the_whole_chain_and_clears_the_mark(client: TestClient) -> None:
    project, agents, card = _play_ready(client)
    assert _play(client, card["id"], 1, agents[1]["id"]).json()["status"] == "queued"
    retried = client.post(f"{API}/cards/{card['id']}/retry").json()
    assert (retried["status"], retried["resume_step_index"]) == ("queued", None)
    chain = client.get(f"{API}/cards/{card['id']}/chain").json()
    assert chain["isolated_step_index"] is None
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        dispatch = runner.receive_json()
    assert [s["step_index"] for s in dispatch["steps"]] == [0, 1, 2]
    runs = [r for r in _runs(client, card["id"]) if r["job_id"] == dispatch["job_id"]]
    assert [r["isolated"] for r in runs] == [False, False, False]


def test_restart_over_a_queued_play_clears_the_isolated_mark(client: TestClient) -> None:
    project, agents, card = _play_ready(client)
    assert _play(client, card["id"], 1, agents[1]["id"]).json()["status"] == "queued"
    restarted = _restart(client, card["id"], 1, agents[1]["id"]).json()
    assert (restarted["status"], restarted["resume_step_index"]) == ("queued", 1)
    chain = client.get(f"{API}/cards/{card['id']}/chain").json()
    assert chain["isolated_step_index"] is None
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        dispatch = runner.receive_json()
    assert [s["step_index"] for s in dispatch["steps"]] == [1, 2]
    runs = [r for r in _runs(client, card["id"]) if r["job_id"] == dispatch["job_id"]]
    assert [r["isolated"] for r in runs] == [False, False]


def test_move_and_disabling_agentic_execution_clear_the_play_mark(client: TestClient) -> None:
    project, agents, card = _play_ready(client)
    assert _play(client, card["id"], 1, agents[1]["id"]).json()["status"] == "queued"
    moved = client.post(f"{API}/cards/{card['id']}/move", json={"column": "todo"}).json()
    assert moved["status"] == "idle"
    assert client.get(f"{API}/cards/{card['id']}/chain").json()["isolated_step_index"] is None

    project2, agents2, card2 = _play_ready(client)
    assert _play(client, card2["id"], 1, agents2[1]["id"]).json()["status"] == "queued"
    disabled = client.patch(f"{API}/cards/{card2['id']}/agentic-execution", json={"agentic_execution": False}).json()
    assert (disabled["status"], disabled["agentic_execution"]) == ("idle", False)
    chain = client.get(f"{API}/cards/{card2['id']}/chain").json()
    assert chain["isolated_step_index"] is None


def test_stop_cancels_a_running_play_and_clears_the_mark(client: TestClient) -> None:
    project, agents, card = _play_ready(client)
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        played = _play(client, card["id"], 1, agents[1]["id"]).json()
        dispatch = runner.receive_json()
        runner.send_json({"type": "AGENT_RUN_STARTED", "job_id": dispatch["job_id"], "step_index": 1})
        _sync(runner)
        stopped = _stop(client, card["id"], 1, agents[1]["id"])
        assert stopped.status_code == 200, stopped.text
        assert (stopped.json()["status"], stopped.json()["current_job_id"]) == ("cancelled", None)
        assert runner.receive_json() == {"type": "JOB_CANCEL", "task_id": card["id"], "job_id": dispatch["job_id"]}
    assert played["status"] == "running"
    chain = client.get(f"{API}/cards/{card['id']}/chain").json()
    assert (chain["card_status"], chain["isolated_step_index"]) == ("cancelled", None)


def test_clone_refused_fails_the_play_and_clears_the_mark(client: TestClient) -> None:
    project, agents, card = _play_ready(client)
    token = issue_token(client, name="laptop-no-clone")["token"]
    owner = get_user().id

    async def refuse(_session: Any) -> None:
        await orchestrator.fail_waiting_clone(owner, uuid.UUID(project["id"]), "clone refused")

    with machine_online(client, token, "laptop", sync=False):
        assert _play(client, card["id"], 1, agents[1]["id"]).json()["status"] == "waiting_clone"
        run_in_app(client, refuse)
        stored = _card(client, card["id"])
        assert (stored["status"], stored["last_error"]) == ("failed", "clone refused")
        chain = client.get(f"{API}/cards/{card['id']}/chain").json()
        assert chain["isolated_step_index"] is None


def test_play_in_review_column_keeps_ensure_pull_request_and_never_merges(client: TestClient) -> None:
    project = make_project(client)
    (agent,) = make_chain(client, project["id"], ("Reviewer",), column="review")
    card = chain_card(client, project["id"], "failed")
    set_card(card["id"], column="review", branch_name="feature/fix-login")
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        response = _play(client, card["id"], 0, agent["id"])
        assert response.status_code == 200, response.text
        dispatch = runner.receive_json()
        _sync(runner)
    assert dispatch["type"] == "JOB_DISPATCH"
    assert dispatch["actions"] == ["ensure_pull_request"]
    assert "merge_pull_request" not in dispatch["actions"]


def test_queued_play_uses_the_agent_version_at_dispatch(client: TestClient) -> None:
    project, agents, card = _play_ready(client)
    assert _play(client, card["id"], 1, agents[1]["id"]).json()["status"] == "queued"
    _edit(client, project["id"], agents[1]["id"], "Edited while Play is queued")
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        dispatch = runner.receive_json()
    assert [(s["step_index"], s["version"], s["prompt"]) for s in dispatch["steps"]] == [
        (1, 2, "Edited while Play is queued")
    ]


def test_play_after_a_cancelled_run_leaves_retry_of_run_id_null(client: TestClient) -> None:
    project = make_project(client)
    agents = make_chain(client, project["id"])
    card = chain_card(client, project["id"], "failed")
    add_card_run(card, 0, agents[0]["id"], "success", output="the plan")
    add_card_run(card, 1, agents[1]["id"], "cancelled")
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        played = _play(client, card["id"], 1, agents[1]["id"]).json()
        runner.receive_json()
        _sync(runner)
    assert _retry_of(played["current_job_id"]) == {1: None}


@pytest.mark.parametrize(("job_status", "card_status"), [("failed", "failed"), ("cancelled", "cancelled")])
def test_ended_play_reports_clear_the_isolated_mark(
    client: TestClient, job_status: str, card_status: str
) -> None:
    project, agents, card = _play_ready(client)
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        assert _play(client, card["id"], 1, agents[1]["id"]).status_code == 200
        dispatch = runner.receive_json()
        runner.send_json(
            {
                "type": "JOB_FINISHED",
                "task_id": card["id"],
                "job_id": dispatch["job_id"],
                "status": job_status,
            }
        )
        _sync(runner)
    stored = _card(client, card["id"])
    assert stored["status"] == card_status
    chain = client.get(f"{API}/cards/{card['id']}/chain").json()
    assert chain["isolated_step_index"] is None


def test_play_success_without_job_id_neither_archives_nor_advances(client: TestClient) -> None:
    """A legacy JOB_FINISHED without `job_id` still recognizes the Play and keeps D5 (R2)."""
    project = make_project(client)
    (agent,) = make_chain(client, project["id"], ("Deployer",), column="production")
    card = chain_card(client, project["id"], "failed")
    set_card(card["id"], column="production", agentic_execution=True)
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        played = _play(client, card["id"], 0, agent["id"])
        assert played.status_code == 200, played.text
        job = runner.receive_json()
        assert job["type"] == "JOB_DISPATCH"
        runner.send_json({"type": "JOB_FINISHED", "task_id": card["id"], "status": "success"})
        assert sync_runner(runner) == []
    stored = _card(client, card["id"])
    assert (stored["column"], stored["status"], stored["is_archived"]) == (
        "production",
        "ready_for_review",
        False,
    )
    assert client.get(f"{API}/cards/{card['id']}/chain").json()["isolated_step_index"] is None


def test_play_success_without_job_id_does_not_auto_advance(client: TestClient) -> None:
    project = make_project(client)
    agents = make_chain(client, project["id"], ("Planner",), auto_advance=True)
    card = chain_card(client, project["id"], "failed")
    set_card(card["id"], column="doing", agentic_execution=True)
    with client.websocket_connect("/ws/runners") as runner:
        register(runner, project["runner_token"])
        played = _play(client, card["id"], 0, agents[0]["id"])
        assert played.status_code == 200, played.text
        job = runner.receive_json()
        assert job["type"] == "JOB_DISPATCH"
        runner.send_json({"type": "JOB_FINISHED", "task_id": card["id"], "status": "success"})
        assert sync_runner(runner) == []
    stored = _card(client, card["id"])
    assert (stored["column"], stored["status"]) == ("doing", "ready_for_review")
    assert client.get(f"{API}/cards/{card['id']}/chain").json()["isolated_step_index"] is None
