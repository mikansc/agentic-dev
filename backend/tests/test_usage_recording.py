"""Claude usage of each execution is recorded from AGENT_RUN_FINISHED / DISCOVER_FINISHED (feature 020, ADR-0013)."""

import uuid
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import AgentRun, DiscoverIdea, AgentRunStatus, PipelineScope, UsageRecord
from app.schemas.ws_messages import AgentRunFinished
from app.services.connection_manager import RunnerConnection
from app.services.orchestrator import orchestrator
from tests.conftest import (
    _NullSocket,
    add_card_run,
    chain_card,
    finish_discover_turn,
    make_agent,
    make_idea,
    make_project,
    run_db,
    run_in_app,
    set_card,
)
from tests.test_discover_orchestration import _start_chat

COMPLETE: dict[str, Any] = {
    "state": "complete",
    "input_tokens": 1200,
    "output_tokens": 3400,
    "cache_read_tokens": 85000,
    "cache_write_tokens": 9100,
    "cost_usd": 0.4213,
    "duration_ms": 61234,
    "num_turns": 7,
    "models": [
        {"model": "claude-opus-5-5", "input_tokens": 1100, "output_tokens": 3300,
         "cache_read_tokens": 85000, "cache_write_tokens": 9100, "cost_usd": 0.4101},
        {"model": "claude-haiku-5-5", "input_tokens": 100, "output_tokens": 100,
         "cache_read_tokens": 0, "cache_write_tokens": 0, "cost_usd": 0.0112},
    ],
}


def finish_run(client: TestClient, project_id: str, job_id: uuid.UUID, status: str = "success", **extra: Any) -> None:
    """Sends AGENT_RUN_FINISHED for step 0 of `job_id` straight into the orchestrator."""
    conn = RunnerConnection(socket=_NullSocket(), runner_id=uuid.uuid4(), project_id=uuid.UUID(project_id), name="fake")
    msg = AgentRunFinished.model_validate(
        {"type": "AGENT_RUN_FINISHED", "job_id": str(job_id), "step_index": 0, "status": status, **extra}
    )
    assert client.portal is not None
    client.portal.call(orchestrator.handle_agent_run_finished, conn, msg)


def records() -> list[UsageRecord]:
    async def work(session: AsyncSession) -> list[UsageRecord]:
        rows = await session.scalars(select(UsageRecord).options(selectinload(UsageRecord.models)))
        return list(rows)

    return run_db(work)


def card_run(client: TestClient) -> tuple[dict[str, Any], dict[str, Any], uuid.UUID]:
    project = make_project(client)
    agent = make_agent(client, project["id"], name="Implementer")
    card = chain_card(client, project["id"], status="running")
    job = add_card_run(card, 0, agent["id"], "running")
    return project, agent, job


def test_complete_usage_is_recorded_with_models(client: TestClient) -> None:
    project, agent, job = card_run(client)
    finish_run(client, project["id"], job, usage=COMPLETE)
    [record] = records()
    assert (record.source, record.state, record.run_status) == ("card", "complete", "success")
    assert (record.input_tokens, record.output_tokens, record.cache_read_tokens, record.cache_write_tokens) == (
        1200, 3400, 85000, 9100,
    )
    assert record.cost_usd == Decimal("0.4213")
    assert (record.duration_ms, record.num_turns) == (61234, 7)
    assert (record.agent_id, record.agent_name, record.agent_version) == (uuid.UUID(agent["id"]), "agent", 1)
    assert record.project_id == uuid.UUID(project["id"])
    assert record.occurred_at is not None
    assert sorted((m.model, m.cost_usd) for m in record.models) == [
        ("claude-haiku-5-5", Decimal("0.0112")),
        ("claude-opus-5-5", Decimal("0.4101")),
    ]


def test_missing_usage_is_recorded_as_no_data(client: TestClient) -> None:
    project, _, job = card_run(client)
    finish_run(client, project["id"], job, status="failed", error="boom")
    [record] = records()
    assert (record.state, record.run_status, record.input_tokens, record.cost_usd, record.models) == (
        "none", "failed", 0, None, [],
    )


def test_partial_usage_has_no_cost(client: TestClient) -> None:
    project, _, job = card_run(client)
    partial = {**COMPLETE, "state": "partial", "cost_usd": None, "duration_ms": None, "num_turns": None,
               "models": [{**COMPLETE["models"][0], "cost_usd": None}]}
    finish_run(client, project["id"], job, status="cancelled", usage=partial)
    [record] = records()
    assert (record.state, record.run_status, record.input_tokens, record.cost_usd) == ("partial", "cancelled", 1200, None)
    assert record.models[0].cost_usd is None


def test_invalid_values_are_sanitized_without_failing_the_run(client: TestClient) -> None:
    project, _, job = card_run(client)
    bad = {**COMPLETE, "input_tokens": -3, "output_tokens": "lots", "cost_usd": -1.0,
           "models": [{"model": "m", "input_tokens": -1, "cost_usd": -2}]}
    finish_run(client, project["id"], job, usage=bad, output="done")
    [record] = records()
    assert (record.state, record.input_tokens, record.output_tokens, record.cost_usd) == ("partial", 0, 0, None)
    assert (record.models[0].input_tokens, record.models[0].cost_usd) == (0, None)

    async def run_status(session: AsyncSession) -> tuple[str, str]:
        run = await session.scalar(select(AgentRun).where(AgentRun.job_id == job))
        assert run is not None
        return run.status, run.output

    assert run_db(run_status) == ("success", "done")


def test_second_finish_does_not_duplicate(client: TestClient) -> None:
    project, _, job = card_run(client)
    finish_run(client, project["id"], job, usage=COMPLETE)
    finish_run(client, project["id"], job, usage=COMPLETE)
    assert len(records()) == 1


def test_epic_runs_are_recorded_as_epic(client: TestClient) -> None:
    project = make_project(client)
    agent = make_agent(client, project["id"], name="Analyst")
    epic = client.post(f"/api/v1/projects/{project['id']}/epics", json={"title": "D"}).json()
    job = uuid.uuid4()

    async def work(session: AsyncSession) -> None:
        session.add(AgentRun(
            project_id=uuid.UUID(project["id"]), job_id=job, epic_id=uuid.UUID(epic["id"]),
            scope=PipelineScope.CARD_GENERATION, target="card_generation", step_index=0,
            agent_id=uuid.UUID(agent["id"]), agent_snapshot={"name": "Analyst", "version": 2},
            status=AgentRunStatus.RUNNING,
        ))

    run_db(work)
    finish_run(client, project["id"], job, usage=COMPLETE)
    [record] = records()
    assert (record.source, record.agent_name, record.agent_version) == ("epic", "Analyst", 2)


def test_discover_turns_are_recorded(client: TestClient) -> None:
    project = make_project(client)
    idea = make_idea(client, project["id"], dispatch=False)
    run_in_app(client, lambda s: _start_chat(s, idea["id"]))
    finish_discover_turn(client, idea, "ok", usage=COMPLETE)
    [record] = records()
    assert (record.source, record.state, record.discover_turn_id is not None, record.agent_run_id) == (
        "discover", "complete", True, None,
    )
    assert record.cost_usd == Decimal("0.4213")


def _new_epic(client: TestClient, project_id: str) -> uuid.UUID:
    return uuid.UUID(client.post(f"/api/v1/projects/{project_id}/epics", json={"title": "E"}).json()["id"])


def test_standalone_card_usage_has_no_epic(client: TestClient) -> None:
    project, _, job = card_run(client)
    finish_run(client, project["id"], job, usage=COMPLETE)
    [record] = records()
    assert record.epic_id is None


def test_epic_card_usage_carries_the_card_epic(client: TestClient) -> None:
    project, _, job = card_run(client)
    epic_id = _new_epic(client, project["id"])
    set_card(run_db(lambda s: _card_of(s, job)), epic_id=epic_id)
    finish_run(client, project["id"], job, usage=COMPLETE)
    [record] = records()
    assert (record.source, record.epic_id) == ("card", epic_id)


def test_epic_run_usage_carries_the_run_epic(client: TestClient) -> None:
    project = make_project(client)
    agent = make_agent(client, project["id"], name="Analyst")
    epic_id = _new_epic(client, project["id"])
    job = uuid.uuid4()

    async def work(session: AsyncSession) -> None:
        session.add(AgentRun(
            project_id=uuid.UUID(project["id"]), job_id=job, epic_id=epic_id,
            scope=PipelineScope.CARD_GENERATION, target="card_generation", step_index=0,
            agent_id=uuid.UUID(agent["id"]), agent_snapshot={"name": "Analyst", "version": 2},
            status=AgentRunStatus.RUNNING,
        ))

    run_db(work)
    finish_run(client, project["id"], job, usage=COMPLETE)
    [record] = records()
    assert (record.source, record.epic_id) == ("epic", epic_id)


def test_discover_turn_usage_carries_the_idea_epic_once_it_has_one(client: TestClient) -> None:
    project = make_project(client)
    idea = make_idea(client, project["id"], dispatch=False)
    run_in_app(client, lambda s: _start_chat(s, idea["id"]))
    epic_id = _new_epic(client, project["id"])

    async def link(session: AsyncSession) -> None:
        stored = await session.get(DiscoverIdea, uuid.UUID(idea["id"]))
        assert stored is not None
        stored.epic_id = epic_id

    run_db(link)
    finish_discover_turn(client, idea, "ok", usage=COMPLETE)
    [record] = records()
    assert (record.source, record.epic_id) == ("discover", epic_id)


def test_second_finish_keeps_the_first_epic(client: TestClient) -> None:
    project, _, job = card_run(client)
    finish_run(client, project["id"], job, usage=COMPLETE)
    set_card(run_db(lambda s: _card_of(s, job)), epic_id=_new_epic(client, project["id"]))
    finish_run(client, project["id"], job, usage=COMPLETE)
    [record] = records()
    assert record.epic_id is None


def test_deleting_the_agent_keeps_the_record(client: TestClient) -> None:
    project, agent, job = card_run(client)
    finish_run(client, project["id"], job, usage=COMPLETE)
    assert client.delete(f"/api/v1/projects/{project['id']}/agents/{agent['id']}").status_code == 204
    # The agent_id is cleared by the database (ON DELETE SET NULL, checked in test_migration_0011);
    # the name the dashboard shows stays on the record.
    [record] = records()
    assert record.agent_name == "agent"


# ---------- US3: usage in the card ----------


def test_card_runs_carry_their_usage(client: TestClient) -> None:
    project, agent, job = card_run(client)
    finish_run(client, project["id"], job, usage=COMPLETE)
    card_id = run_db(lambda s: _card_of(s, job))
    add_card_run({"id": card_id, "project_id": project["id"]}, 1, agent["id"], "pending", job_id=job)
    runs = client.get(f"/api/v1/cards/{card_id}/runs").json()
    finished = next(r for r in runs if r["step_index"] == 0)
    assert finished["usage"]["state"] == "complete"
    assert finished["usage"]["cost_usd"] == 0.4213
    assert [m["model"] for m in finished["usage"]["models"]] == ["claude-haiku-5-5", "claude-opus-5-5"]
    assert next(r for r in runs if r["step_index"] == 1)["usage"] is None


async def _card_of(session: AsyncSession, job: uuid.UUID) -> str:
    run = await session.scalar(select(AgentRun).where(AgentRun.job_id == job))
    assert run is not None
    return str(run.card_id)


def test_finished_run_is_broadcast_with_its_usage(client: TestClient) -> None:
    from tests.test_websocket_protocol import AGENT, receive_until, register, run_event, setup_board

    project, card = setup_board(client, {"doing": {"agents": [AGENT]}})
    with (
        client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser,
        client.websocket_connect("/ws/runners") as runner,
    ):
        register(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        job_id = runner.receive_json()["job_id"]
        receive_until(browser, run_event(0, "pending"))
        runner.send_json({"type": "AGENT_RUN_STARTED", "job_id": job_id, "step_index": 0})
        runner.send_json(
            {"type": "AGENT_RUN_FINISHED", "job_id": job_id, "step_index": 0, "status": "success", "usage": COMPLETE}
        )
        run = receive_until(browser, run_event(0, "success"))["run"]
    assert run["usage"]["state"] == "complete" and run["usage"]["input_tokens"] == 1200
