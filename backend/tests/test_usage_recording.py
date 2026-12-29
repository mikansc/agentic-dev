"""Claude usage of each execution is recorded from AGENT_RUN_FINISHED / DISCOVER_FINISHED (feature 020, ADR-0013)."""

import uuid
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import (
    ModelCatalogEntry,
    ModelHarness,
    AgentRun,
    AgentRunStatus,
    DiscoverIdea,
    DiscoverTurn,
    DiscoverTurnKind,
    DiscoverTurnStatus,
    BoardColumn,
    IdeaKind,
    KanbanBoard,
    PipelineScope,
    UsageRecord,
    UsageRecordPromptParts,
    UsageRecordStep,
)
from app.schemas.ws_messages import AgentRunFinished, RunUsage
from app.services import discover
from app.services import usage as usage_service
from app.services.connection_manager import RunnerConnection
from app.services.orchestrator import orchestrator
from tests.conftest import (
    _NullSocket,
    issue_token,
    repo_slug,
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
from tests.test_card_fallback import (
    _dispatch_card,
    _finish_step,
    _register,
    _setup_agent_with_fallback,
    _usage_payload,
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
    conn = RunnerConnection(
        socket=_NullSocket(),
        runner_id=uuid.uuid4(),
        owner_id=uuid.uuid4(),
        token_id=uuid.uuid4(),
        name="fake",
        projects=frozenset({uuid.UUID(project_id)}),
    )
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


async def attach_board(session: AsyncSession, job: uuid.UUID) -> AgentRun:
    """Points the run at its project's board, as a dispatched card run is (`add_card_run` leaves it empty)."""
    run = await session.scalar(select(AgentRun).where(AgentRun.job_id == job))
    assert run is not None
    board = await session.scalar(select(KanbanBoard).where(KanbanBoard.project_id == run.project_id))
    assert board is not None
    run.board_id = board.id
    return run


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
    # The agent_id is cleared by the database (ON DELETE SET NULL);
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
    assert finished["usage_record_id"] == str(records()[0].id)
    assert next(r for r in runs if r["step_index"] == 1)["usage_record_id"] is None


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


# ---------- registro de chamadas: etapa, passos e contadores ----------


def step(tools: list[str], text_chars: int = 0, **tokens: int) -> dict[str, Any]:
    return {
        "model": "claude-opus-5-5", "text_chars": text_chars, "output_tokens": 10,
        "tools": [{"name": name, "target": None} for name in tools], **tokens,
    }


WITH_STEPS: dict[str, Any] = {
    **COMPLETE,
    "steps": [
        step(["Read"], 20),  # mechanical
        step(["Bash", "Edit"], 200),  # mechanical: at the limit
        step(["Read"], 900),  # too much text
        step([], 50),  # no tools
        step(["Read", "Skill"], 0),  # a tool that is not mechanical
    ],
    "output_chars": 321,
    "output_kind": "markdown",
    "tool_signature": ["Read", "Bash", "Edit", "Skill"],
}


def steps_of(record_id: uuid.UUID) -> list[UsageRecordStep]:
    async def work(session: AsyncSession) -> list[UsageRecordStep]:
        rows = await session.scalars(
            select(UsageRecordStep).where(UsageRecordStep.usage_record_id == record_id).order_by(UsageRecordStep.position)
        )
        return list(rows)

    return run_db(work)


def test_column_run_records_stage_steps_and_counters(client: TestClient) -> None:
    project, _, job = card_run(client)
    finish_run(client, project["id"], job, usage=WITH_STEPS)
    [record] = records()
    assert (record.stage_kind, record.stage_key) == ("column", "doing")
    assert record.stage_label  # the column's name, or its key
    assert (record.output_chars, record.output_kind, record.tool_signature) == (321, "markdown", "Read,Bash,Edit,Skill")
    assert (record.steps_reported, record.steps_count, record.mechanical_steps, record.tool_call_count) == (
        True, 5, 2, 6,
    )
    saved = steps_of(record.id)
    assert [s.position for s in saved] == [1, 2, 3, 4, 5]
    assert saved[1].tools == [{"name": "Bash", "target": None}, {"name": "Edit", "target": None}]
    assert (saved[0].model, saved[0].text_chars, saved[0].output_tokens) == ("claude-opus-5-5", 20, 10)


def test_stage_label_and_agent_outlive_the_board_and_the_agent(client: TestClient) -> None:
    project, agent, job = card_run(client)
    run_db(lambda s: attach_board(s, job))
    finish_run(client, project["id"], job, usage=WITH_STEPS)
    [before] = records()
    assert client.delete(f"/api/v1/projects/{project['id']}/agents/{agent['id']}").status_code == 204

    async def delete_board(session: AsyncSession) -> None:
        run = await attach_board(session, job)
        board = await session.get(KanbanBoard, run.board_id)
        await session.delete(board)

    run_db(delete_board)
    [after] = records()
    assert (after.stage_kind, after.stage_key, after.stage_label) == (
        before.stage_kind, before.stage_key, before.stage_label,
    )
    assert (after.agent_name, after.agent_version) == (before.agent_name, before.agent_version)
    assert len(steps_of(after.id)) == 5


def test_column_stage_label_is_the_column_name(client: TestClient) -> None:
    project, _, job = card_run(client)

    async def rename(session: AsyncSession) -> None:
        run = await attach_board(session, job)
        column = await session.scalar(
            select(BoardColumn).where(BoardColumn.board_id == run.board_id, BoardColumn.key == "doing")
        )
        assert column is not None
        column.name = "Em andamento"

    run_db(rename)
    finish_run(client, project["id"], job, usage=COMPLETE)
    [record] = records()
    assert record.stage_label == "Em andamento"


def test_card_generation_run_stage(client: TestClient) -> None:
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
    finish_run(client, project["id"], job, usage=WITH_STEPS)
    [record] = records()
    assert (record.stage_kind, record.stage_key, record.stage_label) == (
        "card_generation", "card_generation", "Geração de cards",
    )
    assert record.steps_count == 5


def _turn_stage(client: TestClient, idea_kind: IdeaKind, turn_kind: DiscoverTurnKind) -> UsageRecord:
    project = make_project(client)
    idea = make_idea(client, project["id"], dispatch=False)

    async def start(session: AsyncSession) -> None:
        found = await discover.lock_idea(session, uuid.UUID(idea["id"]))
        message = (await discover.list_messages(session, found.id))[-1]
        step_ = await discover.discover_step(session, found.project_id, found.kind)
        assert step_ is not None
        found.kind = idea_kind
        await discover.start_turn(session, found, turn_kind, message, step_)

    run_in_app(client, start)
    finish_discover_turn(client, idea, "ok", usage=WITH_STEPS)
    [record] = records()
    return record


def test_conversation_turns_record_the_stage_of_the_conversation(client: TestClient) -> None:
    record = _turn_stage(client, IdeaKind.PRODUCT, DiscoverTurnKind.CHAT)
    assert (record.stage_kind, record.stage_key, record.stage_label) == ("discover", "discover", "Discover")
    assert (record.steps_reported, record.steps_count) == (True, 5)


def test_closing_a_conversation_stays_in_its_stage(client: TestClient) -> None:
    assert _turn_stage(client, IdeaKind.PRODUCT, DiscoverTurnKind.CLOSE).stage_kind == "discover"


def test_technical_refinement_and_its_closing_share_a_stage(client: TestClient) -> None:
    record = _turn_stage(client, IdeaKind.TECHNICAL, DiscoverTurnKind.TECH_CLOSE)
    assert (record.stage_kind, record.stage_key) == ("technical", "technical")


def test_partial_run_keeps_the_collected_steps_without_cost(client: TestClient) -> None:
    """CA-05: a run without `result` still saves what it did."""
    project, _, job = card_run(client)
    partial = {**WITH_STEPS, "state": "partial", "cost_usd": None, "duration_ms": None, "num_turns": None}
    finish_run(client, project["id"], job, status="cancelled", usage=partial)
    [record] = records()
    assert (record.state, record.run_status, record.cost_usd) == ("partial", "cancelled", None)
    assert (record.steps_reported, record.steps_count) == (True, 5)
    assert len(steps_of(record.id)) == 5


def test_failed_run_is_recorded_with_its_status(client: TestClient) -> None:
    project, _, job = card_run(client)
    finish_run(client, project["id"], job, status="failed", error="boom", usage=WITH_STEPS)
    [record] = records()
    assert (record.run_status, record.state, record.steps_count) == ("failed", "complete", 5)


def test_custom_command_without_stream_json_has_no_steps(client: TestClient) -> None:
    project, _, job = card_run(client)
    finish_run(client, project["id"], job)
    [record] = records()
    assert record.state == "none"
    assert (record.steps_reported, record.steps_count, record.mechanical_steps, record.tool_call_count) == (
        False, None, None, None,
    )
    assert (record.stage_kind, record.stage_key) == ("column", "doing")
    assert steps_of(record.id) == []


def test_old_runner_without_steps_keeps_the_totals(client: TestClient) -> None:
    """CA-06: the call is recorded with totals and flagged as having no per-step detail."""
    project, _, job = card_run(client)
    finish_run(client, project["id"], job, usage=COMPLETE)
    [record] = records()
    assert (record.state, record.input_tokens, record.cost_usd) == ("complete", 1200, Decimal("0.4213"))
    assert (record.steps_reported, record.steps_count, record.output_chars, record.tool_signature) == (
        False, None, None, None,
    )
    assert steps_of(record.id) == []


def test_second_finish_does_not_duplicate_steps(client: TestClient) -> None:
    """CA-14."""
    project, _, job = card_run(client)
    finish_run(client, project["id"], job, usage=WITH_STEPS)
    finish_run(client, project["id"], job, usage=WITH_STEPS)
    [record] = records()
    assert len(steps_of(record.id)) == 5


def test_a_recording_failure_is_logged_and_does_not_change_the_run(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA-15."""
    project, _, job = card_run(client)

    async def boom(*args: object, **kwargs: object) -> None:
        raise RuntimeError("db is sad")

    logged: list[str] = []
    monkeypatch.setattr(usage_service, "run_stage", boom)
    # The logger is replaced instead of captured: other tests change the logging configuration.
    monkeypatch.setattr(usage_service.logger, "exception", lambda message, *a, **k: logged.append(message))
    finish_run(client, project["id"], job, usage=WITH_STEPS, output="done")
    assert records() == []
    assert logged == ["Could not record usage"]

    async def status(session: AsyncSession) -> tuple[str, str]:
        run = await session.scalar(select(AgentRun).where(AgentRun.job_id == job))
        assert run is not None
        return run.status, run.output

    assert run_db(status) == ("success", "done")


def test_call_carries_the_retry_of_run_id_of_its_run(client: TestClient) -> None:
    project, agent, job = card_run(client)
    card_id = run_db(lambda s: _card_of(s, job))
    original = run_db(lambda s: _run_id(s, job))
    retry_job = add_card_run({"id": card_id, "project_id": project["id"]}, 0, agent["id"], "running")

    async def link(session: AsyncSession) -> None:
        run = await session.scalar(select(AgentRun).where(AgentRun.job_id == retry_job))
        assert run is not None
        run.retry_of_run_id = original

    run_db(link)
    finish_run(client, project["id"], retry_job, usage=COMPLETE)
    [record] = records()
    assert record.retry_of_run_id == original


def test_call_without_a_retry_link_has_no_retry_of(client: TestClient) -> None:
    project, agent, job = card_run(client)
    finish_run(client, project["id"], job, usage=COMPLETE)
    [record] = records()
    assert record.retry_of_run_id is None


async def _run_id(session: AsyncSession, job: uuid.UUID) -> uuid.UUID:
    run = await session.scalar(select(AgentRun).where(AgentRun.job_id == job))
    assert run is not None
    return run.id


# ---------- calculated cost (D7) ----------


def add_priced_model(
    identifier: str,
    price_in: str | None,
    price_out: str | None,
    harness: ModelHarness = ModelHarness.CLAUDE,
) -> None:
    async def work(session: AsyncSession) -> None:
        session.add(
            ModelCatalogEntry(
                title=identifier,
                identifier=identifier,
                harness=harness,
                input_price_per_mtok=None if price_in is None else Decimal(price_in),
                output_price_per_mtok=None if price_out is None else Decimal(price_out),
            )
        )
        await session.commit()

    run_db(work)


def set_price(identifier: str, price_in: str, price_out: str) -> None:
    async def work(session: AsyncSession) -> None:
        entry = await session.scalar(select(ModelCatalogEntry).where(ModelCatalogEntry.identifier == identifier))
        assert entry is not None
        entry.input_price_per_mtok, entry.output_price_per_mtok = Decimal(price_in), Decimal(price_out)
        await session.commit()

    run_db(work)


def million_usage(model: str = "glm-5", state: str = "complete", **model_extra: int) -> dict[str, Any]:
    line = {"model": model, "input_tokens": 2_000_000, "output_tokens": 1_000_000, "cache_read_tokens": 0,
            "cache_write_tokens": 0, "cost_usd": 0.5, **model_extra}
    return {**COMPLETE, "state": state, "cost_usd": 0.5 if state == "complete" else None, "models": [line]}


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (DiscoverTurnStatus.SUCCEEDED, "success"),
        (DiscoverTurnStatus.FAILED, "failed"),
        (DiscoverTurnStatus.CANCELLED, "cancelled"),
    ],
)
def test_turn_run_status_uses_the_run_vocabulary(status: DiscoverTurnStatus, expected: str) -> None:
    assert usage_service.turn_run_status(DiscoverTurn(status=status)) == expected


@pytest.mark.parametrize("status", [DiscoverTurnStatus.RUNNING, DiscoverTurnStatus.WAITING_CLONE])
def test_turn_run_status_rejects_a_turn_that_is_not_finished(status: DiscoverTurnStatus) -> None:
    with pytest.raises(AssertionError):
        usage_service.turn_run_status(DiscoverTurn(status=status))


def test_calculate_cost_ignores_cache_tokens() -> None:
    assert usage_service.calculate_cost(2_000_000, 1_000_000, Decimal(3), Decimal(15)) == Decimal(21)
    assert usage_service.calculate_cost(0, 0, Decimal(0), Decimal(0)) == Decimal(0)


def test_priced_model_cost_is_calculated_and_recorded(client: TestClient) -> None:
    add_priced_model("glm-5", "3", "15")
    project, _, job = card_run(client)
    finish_run(client, project["id"], job, usage=million_usage(cache_read_tokens=9_000_000, cache_write_tokens=9_000_000))
    [record] = records()
    [line] = record.models
    assert (line.cost_usd, line.cost_source) == (Decimal(21), "calculated")
    assert (record.cost_usd, record.cost_source) == (Decimal(21), "calculated")


def test_price_change_does_not_touch_recorded_cost(client: TestClient) -> None:
    add_priced_model("glm-5", "3", "15")
    project, _, job = card_run(client)
    finish_run(client, project["id"], job, usage=million_usage())
    set_price("glm-5", "30", "150")
    [record] = records()
    assert record.models[0].cost_usd == Decimal(21)
    other = chain_card(client, project["id"], status="running")
    second = add_card_run(other, 0, make_agent(client, project["id"], name="Other")["id"], "running")
    finish_run(client, project["id"], second, usage=million_usage())
    assert sorted(r.cost_usd for r in records()) == [Decimal(21), Decimal(210)]


def test_model_without_both_prices_keeps_the_cli_cost(client: TestClient) -> None:
    add_priced_model("glm-5", "3", None)
    project, _, job = card_run(client)
    finish_run(client, project["id"], job, usage=million_usage())
    [record] = records()
    assert (record.models[0].cost_usd, record.models[0].cost_source) == (Decimal("0.5"), "cli")
    assert (record.cost_usd, record.cost_source) == (Decimal("0.5"), "cli")


def test_model_missing_from_the_catalog_keeps_the_cli_cost(client: TestClient) -> None:
    project, _, job = card_run(client)
    finish_run(client, project["id"], job, usage=million_usage(model="unlisted"))
    [record] = records()
    assert (record.models[0].cost_usd, record.models[0].cost_source) == (Decimal("0.5"), "cli")


def test_calculated_cost_is_kept_when_the_state_is_not_complete(client: TestClient) -> None:
    add_priced_model("glm-5", "3", "15")
    project, _, job = card_run(client)
    finish_run(client, project["id"], job, status="cancelled", usage=million_usage(state="partial"))
    [record] = records()
    assert (record.state, record.cost_usd) == ("partial", None)
    assert (record.models[0].cost_usd, record.models[0].cost_source) == (Decimal(21), "calculated")


def test_record_total_is_the_sum_of_the_model_lines(client: TestClient) -> None:
    add_priced_model("glm-5", "3", "15")
    project, _, job = card_run(client)
    usage = million_usage()
    usage["models"].append({"model": "claude-opus-5-5", "input_tokens": 10, "output_tokens": 10,
                            "cache_read_tokens": 0, "cache_write_tokens": 0, "cost_usd": 0.25})
    finish_run(client, project["id"], job, usage=usage)
    [record] = records()
    assert {m.model: (m.cost_usd, m.cost_source) for m in record.models} == {
        "glm-5": (Decimal(21), "calculated"),
        "claude-opus-5-5": (Decimal("0.25"), "cli"),
    }
    assert record.cost_usd == Decimal("21.25")


# ---------- feature 034: UsageSource.BACKEND recording & dashboard aggregation (T007, T043) ----------


def record_backend(
    project_id: str,
    usage: Any,
    *,
    epic_id: str | None = None,
    run_status: str = "success",
    occurred_at: Any = None,
    safely: bool = True,
) -> UsageRecord | None:
    async def work(session: AsyncSession) -> UsageRecord | None:
        fn = usage_service.record_backend_usage_safely if safely else usage_service.record_backend_usage
        kwargs: dict[str, Any] = {
            "project_id": uuid.UUID(project_id),
            "usage": usage,
            "epic_id": uuid.UUID(epic_id) if epic_id is not None else None,
            "run_status": run_status,
        }
        if occurred_at is not None:
            kwargs["occurred_at"] = occurred_at
        return await fn(session, **kwargs)

    return run_db(work)


def test_backend_usage_with_catalog_price_calculates_cost_and_marks_complete(client: TestClient) -> None:
    add_priced_model("gpt-4o-mini", "0.15", "0.60")
    project = make_project(client)
    epic_id = str(_new_epic(client, project["id"]))
    call_usage = usage_service.BackendCallUsage(
        model="gpt-4o-mini",
        input_tokens=1_000_000,
        output_tokens=500_000,
        cache_read_tokens=200_000,
        cache_write_tokens=50_000,
        provider_cost_usd=9.99,  # catalog price takes precedence over provider estimate
        duration_ms=840,
        output_chars=512,
        output_kind="json",
    )
    created = record_backend(project["id"], call_usage, epic_id=epic_id)
    assert created is not None
    [record] = records()
    assert (record.source, record.state, record.run_status) == ("backend", "complete", "success")
    assert (record.agent_run_id, record.discover_turn_id, record.retry_of_run_id) == (None, None, None)
    assert (record.project_id, record.epic_id) == (uuid.UUID(project["id"]), uuid.UUID(epic_id))
    assert (record.agent_id, record.agent_name, record.agent_version) == (None, "Normalização estruturada", None)
    assert (record.stage_kind, record.stage_key, record.stage_label) == (
        "structured_fallback",
        "structured_fallback",
        "Normalização estruturada",
    )
    assert (record.input_tokens, record.output_tokens, record.cache_read_tokens, record.cache_write_tokens) == (
        1_000_000,
        500_000,
        200_000,
        50_000,
    )
    assert (record.cost_usd, record.cost_source) == (Decimal("0.45"), "calculated")
    assert (record.duration_ms, record.num_turns, record.output_chars, record.output_kind, record.tool_signature) == (
        840,
        1,
        512,
        "json",
        None,
    )
    assert (record.steps_reported, record.steps_count, record.mechanical_steps, record.tool_call_count) == (
        True,
        1,
        0,
        0,
    )
    assert not record.origin_reported  # a platform call has no agent steps to attribute
    assert all(getattr(record, name) is None for name in ORIGIN_COUNTERS)
    [line] = record.models
    assert (line.model, line.cost_usd, line.cost_source) == ("gpt-4o-mini", Decimal("0.45"), "calculated")
    [saved_step] = steps_of(record.id)
    assert (saved_step.position, saved_step.model, saved_step.text_chars, saved_step.tools) == (
        1,
        "gpt-4o-mini",
        512,
        [],
    )
    assert (saved_step.input_tokens, saved_step.output_tokens) == (1_000_000, 500_000)


def test_backend_usage_without_catalog_price_uses_provider_cost(client: TestClient) -> None:
    project = make_project(client)
    call_usage = usage_service.BackendCallUsage(
        model="openrouter/deepseek-r1",
        input_tokens=2000,
        output_tokens=600,
        provider_cost_usd=0.0042,
        duration_ms=1200,
        output_chars=240,
    )
    record_backend(project["id"], call_usage)
    [record] = records()
    assert (record.source, record.state, record.cost_usd, record.cost_source) == (
        "backend",
        "complete",
        Decimal("0.0042"),
        "cli",
    )
    [line] = record.models
    assert (line.model, line.cost_usd, line.cost_source) == ("openrouter/deepseek-r1", Decimal("0.0042"), "cli")


def test_backend_usage_unpriced_is_recorded_as_partial_without_cost(client: TestClient) -> None:
    add_priced_model("ollama-local", "0.5", None)  # incomplete catalog pricing falls back
    project = make_project(client)
    call_usage = usage_service.BackendCallUsage(
        model="ollama-local",
        input_tokens=1500,
        output_tokens=350,
        provider_cost_usd=None,
        duration_ms=950,
        output_chars=None,
    )
    record_backend(project["id"], call_usage, run_status="failed")
    [record] = records()
    assert (record.source, record.state, record.run_status, record.cost_usd, record.cost_source) == (
        "backend",
        "partial",
        "failed",
        None,
        "cli",
    )
    assert record.models[0].cost_usd is None
    [saved_step] = steps_of(record.id)
    assert (saved_step.position, saved_step.input_tokens, saved_step.output_tokens, saved_step.text_chars) == (
        1,
        1500,
        350,
        None,
    )


def test_record_backend_usage_safely_isolates_errors_in_savepoint(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = make_project(client)
    logged: list[str] = []
    monkeypatch.setattr(usage_service.logger, "exception", lambda message, *a, **k: logged.append(message))

    async def boom(*args: object, **kwargs: object) -> UsageRecord:
        raise RuntimeError("catalog exploded")

    monkeypatch.setattr(usage_service, "record_backend_usage", boom)

    async def work(session: AsyncSession) -> UsageRecord | None:
        # Outer transaction work before savepoint failure must survive intact.
        epic = await session.get(KanbanBoard, (await session.scalar(select(KanbanBoard.id))))
        assert epic is not None
        epic.description = "outer-survives"
        return await usage_service.record_backend_usage_safely(
            session,
            project_id=uuid.UUID(project["id"]),
            usage=usage_service.BackendCallUsage(model="gpt-4o-mini", input_tokens=10, output_tokens=5),
        )

    assert run_db(work) is None
    assert records() == []
    assert len(logged) == 1

    async def read_desc(session: AsyncSession) -> str | None:
        board = await session.scalar(select(KanbanBoard).where(KanbanBoard.project_id == uuid.UUID(project["id"])))
        assert board is not None
        return board.description

    assert run_db(read_desc) == "outer-survives"


def test_dashboard_summary_and_agent_options_treat_backend_as_non_deleted_and_filterable(
    client: TestClient,
) -> None:
    from datetime import UTC, datetime

    at = datetime(2026, 10, 10, 15, 0, tzinfo=UTC)
    project, agent, job = card_run(client)
    finish_run(client, project["id"], job, usage=COMPLETE)

    # Also create a deleted agent that happens to share the same label, to prove keys do not collide.
    same_name_agent = make_agent(client, project["id"], name="Normalização estruturada")
    other_card = chain_card(client, project["id"], status="running")
    deleted_job = add_card_run(other_card, 0, same_name_agent["id"], "running")
    finish_run(client, project["id"], deleted_job, usage=COMPLETE)
    assert client.delete(f"/api/v1/projects/{project['id']}/agents/{same_name_agent['id']}").status_code == 204

    # Fix timestamps into the queried window (and clear agent_id when SQLite FK pragma is off).
    async def move_dates(session: AsyncSession) -> None:
        for row in await session.scalars(select(UsageRecord)):
            row.occurred_at = at
            if row.agent_id in (None, uuid.UUID(same_name_agent["id"])):
                row.agent_id = None
                row.agent_name = "Normalização estruturada"
        await session.commit()

    run_db(move_dates)

    add_priced_model("gpt-4o-mini", "1", "2")
    record_backend(
        project["id"],
        usage_service.BackendCallUsage(model="gpt-4o-mini", input_tokens=1_000_000, output_tokens=500_000),
        occurred_at=at,
    )

    params = {"from": "2026-10-01", "to": "2026-10-30", "tz": "America/Sao_Paulo"}
    backend_key = f"backend:{project['id']}:Normalização estruturada"
    deleted_key = f"deleted:{project['id']}:Normalização estruturada"

    # 1. Source filter `source=backend` isolates the platform call.
    only_backend = client.get("/api/v1/usage/summary", params={**params, "source": "backend"})
    assert only_backend.status_code == 200, only_backend.text
    backend_body = only_backend.json()
    assert backend_body["totals"]["runs"] == 1
    assert backend_body["totals"]["cost_usd"] == 2.0
    [backend_agent_row] = backend_body["agents"]
    assert (
        backend_agent_row["key"],
        backend_agent_row["agent_id"],
        backend_agent_row["name"],
        backend_agent_row["deleted"],
    ) == (backend_key, None, "Normalização estruturada", False)

    # 2. Unfiltered summary distinguishes `backend:` (deleted=False) from `deleted:` (deleted=True).
    all_summary = client.get("/api/v1/usage/summary", params={**params, "project_id": project["id"]}).json()
    by_key = {row["key"]: row for row in all_summary["agents"]}
    assert by_key[backend_key]["deleted"] is False
    assert by_key[deleted_key]["deleted"] is True

    # 3. Filtering by `agent=backend:...` vs `agent=deleted:...` returns disjoint totals.
    by_backend_key = client.get("/api/v1/usage/summary", params={**params, "agent": backend_key}).json()
    assert (by_backend_key["totals"]["runs"], by_backend_key["totals"]["cost_usd"]) == (1, 2.0)
    by_deleted_key = client.get("/api/v1/usage/summary", params={**params, "agent": deleted_key}).json()
    assert (by_deleted_key["totals"]["runs"], by_deleted_key["totals"]["cost_usd"]) == (1, 0.4213)

    # 4. Invalid `backend:` keys are rejected with 422.
    assert client.get("/api/v1/usage/summary", params={**params, "agent": "backend:not-a-uuid:x"}).status_code == 422
    assert client.get("/api/v1/usage/summary", params={**params, "agent": f"backend:{project['id']}:"}).status_code == 422

    # 5. `/api/v1/usage/agents` lists the platform entry with `deleted=False`.
    options = client.get("/api/v1/usage/agents", params={"project_id": project["id"]}).json()
    options_by_key = {opt["key"]: opt for opt in options}
    assert options_by_key[backend_key] == {
        "key": backend_key,
        "name": "Normalização estruturada",
        "project_id": project["id"],
        "project_name": project["name"],
        "is_global": False,
        "deleted": False,
    }
    assert options_by_key[deleted_key]["deleted"] is True


def test_epic_usage_and_agent_calls_include_backend_records(client: TestClient) -> None:
    from datetime import UTC, datetime

    at = datetime(2026, 10, 10, 15, 0, tzinfo=UTC)
    project, _, job = card_run(client)
    epic_id = _new_epic(client, project["id"])
    set_card(run_db(lambda s: _card_of(s, job)), epic_id=epic_id)
    finish_run(client, project["id"], job, usage=COMPLETE)

    async def set_run_at(session: AsyncSession) -> None:
        for row in await session.scalars(select(UsageRecord)):
            row.occurred_at = at

    run_db(set_run_at)

    priced_record = record_backend(
        project["id"],
        usage_service.BackendCallUsage(
            model="claude-haiku-4-5",
            input_tokens=800,
            output_tokens=200,
            provider_cost_usd=0.0787,
            duration_ms=420,
            output_chars=128,
        ),
        epic_id=str(epic_id),
        occurred_at=at,
    )
    assert priced_record is not None
    record_backend(
        project["id"],
        usage_service.BackendCallUsage(
            model="ollama/qwen2.5",
            input_tokens=500,
            output_tokens=100,
            provider_cost_usd=None,
        ),
        epic_id=str(epic_id),
        occurred_at=at,
    )

    # Epic usage sums card + backend records (priced and unpriced).
    epic_resp = client.get(f"/api/v1/projects/{project['id']}/epics/{epic_id}/usage")
    assert epic_resp.status_code == 200, epic_resp.text
    epic_body = epic_resp.json()
    assert epic_body["runs"] == 3
    assert epic_body["no_data_runs"] == 1
    assert epic_body["cost_usd"] == 0.5  # 0.4213 + 0.0787
    assert epic_body["tokens"]["input"] == 1200 + 800 + 500
    assert epic_body["tokens"]["output"] == 3400 + 200 + 100

    # Agent calls list & detail expose `structured_fallback` and filter by `backend:` key.
    params = {"from": "2026-10-01", "to": "2026-10-30", "tz": "America/Sao_Paulo"}
    backend_key = f"backend:{project['id']}:Normalização estruturada"
    calls_resp = client.get(
        f"/api/v1/projects/{project['id']}/agent-calls",
        params={**params, "stage_kind": "structured_fallback", "agent": backend_key},
    )
    assert calls_resp.status_code == 200, calls_resp.text
    calls_page = calls_resp.json()
    assert calls_page["total"] == 2
    priced_item = next(i for i in calls_page["items"] if i["id"] == str(priced_record.id))
    assert (
        priced_item["source"],
        priced_item["agent_id"],
        priced_item["agent_name"],
        priced_item["stage_kind"],
        priced_item["stage_key"],
        priced_item["stage_label"],
        priced_item["steps_reported"],
        priced_item["steps_count"],
    ) == (
        "backend",
        None,
        "Normalização estruturada",
        "structured_fallback",
        "structured_fallback",
        "Normalização estruturada",
        True,
        1,
    )

    detail_resp = client.get(f"/api/v1/projects/{project['id']}/agent-calls/{priced_record.id}")
    assert detail_resp.status_code == 200, detail_resp.text
    detail = detail_resp.json()
    assert detail["models"] == [
        {
            "model": "claude-haiku-4-5",
            "input_tokens": 800,
            "output_tokens": 200,
            "cache_read_tokens": 0,
            "cache_write_tokens": 0,
            "cost_usd": 0.0787,
        }
    ]
    assert detail["steps"] == [
        {
            "position": 1,
            "model": "claude-haiku-4-5",
            "tokens": {"input": 800, "output": 200, "cache_read": 0, "cache_write": 0, "total": 1000},
            "text_chars": 128,
            "tools": [],
            "origin": None,
            "tokens_reported": True,
        }
    ]


# ---------- repository of the call (epic 1e9a218d, D18) ----------


def test_card_usage_carries_the_card_repository(client: TestClient) -> None:
    project = make_project(
        client,
        repositories=[{"repo_url": "https://github.com/acme/api"}, {"repo_url": "https://github.com/acme/web"}],
    )
    web = project["repositories"][1]["id"]
    agent = make_agent(client, project["id"], name="Implementer")
    response = client.post(f"/api/v1/projects/{project['id']}/cards", json={"title": "Web", "repository_id": web})
    assert response.status_code == 201, response.text
    card = response.json()
    set_card(card["id"], column="doing", status="running")
    job = add_card_run(card, 0, agent["id"], "running")
    finish_run(client, project["id"], job, usage=COMPLETE)
    [record] = records()
    assert (record.source, record.repository_id) == ("card", uuid.UUID(web))


def test_project_level_usage_has_no_repository(client: TestClient) -> None:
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
    idea = make_idea(client, project["id"], dispatch=False)
    run_in_app(client, lambda s: _start_chat(s, idea["id"]))
    finish_discover_turn(client, idea, "ok", usage=COMPLETE)

    async def backend_call(session: AsyncSession) -> None:
        await usage_service.record_backend_usage(
            session, project_id=uuid.UUID(project["id"]), usage=usage_service.BackendCallUsage(model="m")
        )

    run_db(backend_call)
    assert sorted((r.source, r.repository_id) for r in records()) == [
        ("backend", None), ("discover", None), ("epic", None),
    ]


# ---------- origem do passo: agente principal × subagente (epic f8e061c6, D3, D4, D10) ----------

ORIGIN_COUNTERS = [
    f"{side}_{name}"
    for side in ("main", "subagent")
    for name in ("steps", "input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")
]


def made(origin: Any, input_tokens: int, output_tokens: int = 0, cache_read: int = 0, cache_write: int = 0) -> dict[str, Any]:
    """A step by `origin` (`None` and the string `"-"` mean: sent as null, and left out of the payload)."""
    body: dict[str, Any] = {
        "model": "claude-opus-5-5", "input_tokens": input_tokens, "output_tokens": output_tokens,
        "cache_read_tokens": cache_read, "cache_write_tokens": cache_write, "text_chars": 0, "tools": [],
    }
    if origin != "-":
        body["origin"] = origin
    return body


def usage_of(*steps: dict[str, Any]) -> dict[str, Any]:
    return {**COMPLETE, "steps": list(steps)}


def counters_of(record: UsageRecord) -> dict[str, Any]:
    return {name: getattr(record, name) for name in ORIGIN_COUNTERS}


def test_a_call_with_subagents_splits_steps_and_tokens_by_origin(client: TestClient) -> None:
    project, _, job = card_run(client)
    usage = usage_of(
        made("main", 1, 2, 3, 4), made("subagent", 10, 20, 30, 40), made("subagent", 100, 200, 300, 400), made("main", 1000, 2000, 3000, 4000)
    )
    finish_run(client, project["id"], job, usage=usage)
    [record] = records()
    assert record.origin_reported is True
    assert counters_of(record) == {
        "main_steps": 2, "main_input_tokens": 1001, "main_output_tokens": 2002,
        "main_cache_read_tokens": 3003, "main_cache_write_tokens": 4004,
        "subagent_steps": 2, "subagent_input_tokens": 110, "subagent_output_tokens": 220,
        "subagent_cache_read_tokens": 330, "subagent_cache_write_tokens": 440,
    }
    assert [step_.origin for step_ in steps_of(record.id)] == ["main", "subagent", "subagent", "main"]
    # The split is of the steps; the call's own totals are the runner's, untouched.
    assert (record.input_tokens, record.steps_count) == (1200, 4)


def test_an_updated_runner_without_subagents_records_zero_for_the_subagent(client: TestClient) -> None:
    project, _, job = card_run(client)
    finish_run(client, project["id"], job, usage=usage_of(made("main", 5, 6, 7, 8), made("main", 1)))
    [record] = records()
    assert record.origin_reported is True
    assert counters_of(record) == {
        "main_steps": 2, "main_input_tokens": 6, "main_output_tokens": 6, "main_cache_read_tokens": 7,
        "main_cache_write_tokens": 8,
        "subagent_steps": 0, "subagent_input_tokens": 0, "subagent_output_tokens": 0,
        "subagent_cache_read_tokens": 0, "subagent_cache_write_tokens": 0,
    }


def test_an_old_runner_without_origin_is_accepted_and_the_call_is_not_identified(client: TestClient) -> None:
    project, _, job = card_run(client)
    finish_run(client, project["id"], job, usage=WITH_STEPS)  # steps without `origin`, as before this epic
    [record] = records()
    assert (record.steps_reported, record.steps_count, record.state) == (True, 5, "complete")
    assert record.origin_reported is False
    assert all(value is None for value in counters_of(record).values())
    assert {step_.origin for step_ in steps_of(record.id)} == {None}


def test_a_call_without_steps_is_not_identified(client: TestClient) -> None:
    project, _, job = card_run(client)
    finish_run(client, project["id"], job, usage=usage_of())  # an empty list of steps
    [record] = records()
    assert (record.steps_reported, record.steps_count, record.origin_reported) == (True, 0, False)
    assert all(value is None for value in counters_of(record).values())


def test_one_step_without_origin_makes_the_whole_call_unidentified(client: TestClient) -> None:
    project, _, job = card_run(client)
    finish_run(client, project["id"], job, usage=usage_of(made("main", 1), made("-", 2), made("subagent", 3)))
    [record] = records()
    assert record.origin_reported is False
    assert all(value is None for value in counters_of(record).values())
    # What is known stays per step, ready for the next card to show.
    assert [step_.origin for step_ in steps_of(record.id)] == ["main", None, "subagent"]


def test_a_call_whose_steps_were_cut_at_the_cap_is_not_identified(client: TestClient) -> None:
    """The runner keeps only the first 500 steps and sets `truncated`: the split of the rest is unknown."""
    project, _, job = card_run(client)
    finish_run(client, project["id"], job, usage={**usage_of(*[made("main", 1)] * 500), "truncated": True})
    [record] = records()
    assert (record.steps_count, record.origin_reported) == (500, False)
    assert all(value is None for value in counters_of(record).values())
    assert {step_.origin for step_ in steps_of(record.id)} == {"main"}


def test_a_call_truncated_below_the_step_cap_keeps_its_origin(client: TestClient) -> None:
    """`truncated` also covers cut tools and targets: with fewer than 500 steps, no step was dropped."""
    project, _, job = card_run(client)
    finish_run(client, project["id"], job, usage={**usage_of(made("main", 1), made("subagent", 2)), "truncated": True})
    [record] = records()
    assert record.origin_reported is True
    assert (record.main_steps, record.subagent_steps, record.subagent_input_tokens) == (1, 1, 2)


def test_an_invalid_origin_does_not_reject_the_run_and_leaves_the_step_unknown(client: TestClient) -> None:
    project, _, job = card_run(client)
    finish_run(client, project["id"], job, usage=usage_of(made("main", 1), made("Subagente", 2), made(7, 3)), output="done")
    [record] = records()
    assert (record.state, record.origin_reported) == ("complete", False)
    assert [step_.origin for step_ in steps_of(record.id)] == ["main", None, None]

    async def status(session: AsyncSession) -> str:
        run = await session.scalar(select(AgentRun).where(AgentRun.job_id == job))
        assert run is not None
        return run.status

    assert run_db(status) == "success"


def test_a_replayed_discover_turn_adds_the_steps_of_both_runs(client: TestClient) -> None:
    """The runner sends one usage for a replayed turn (`merge_usage`): the steps of both runs, renumbered."""
    project = make_project(client)
    idea = make_idea(client, project["id"], dispatch=False)
    run_in_app(client, lambda session: _start_chat(session, idea["id"]))
    first_run = [made("main", 1), made("subagent", 10)]
    second_run = [made("main", 100), made("subagent", 1000)]
    finish_discover_turn(client, idea, "ok", usage=usage_of(*first_run, *second_run))
    [record] = records()
    assert (record.source, record.origin_reported) == ("discover", True)
    assert (record.main_steps, record.subagent_steps) == (2, 2)
    assert (record.main_input_tokens, record.subagent_input_tokens) == (101, 1010)


def test_a_discover_turn_with_one_run_of_an_old_runner_is_not_identified(client: TestClient) -> None:
    project = make_project(client)
    idea = make_idea(client, project["id"], dispatch=False)
    run_in_app(client, lambda session: _start_chat(session, idea["id"]))
    finish_discover_turn(client, idea, "ok", usage=usage_of(made("main", 1), made("-", 10)))
    [record] = records()
    assert record.origin_reported is False
    assert all(value is None for value in counters_of(record).values())


def test_a_failure_computing_the_origin_keeps_the_call_unidentified(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    project, _, job = card_run(client)

    def boom(*_args: object) -> None:
        raise RuntimeError("boom")

    logged: list[str] = []
    monkeypatch.setattr(usage_service, "_origin_counters", boom)
    monkeypatch.setattr(usage_service.logger, "warning", lambda message, *a, **k: logged.append(message))
    finish_run(client, project["id"], job, usage=usage_of(made("main", 1), made("subagent", 2)), output="done")
    [record] = records()
    # The call is recorded, with its steps and totals; only the split is lost.
    assert (record.state, record.input_tokens, record.steps_count) == ("complete", 1200, 2)
    assert record.origin_reported is False
    assert all(value is None for value in counters_of(record).values())
    assert [step_.origin for step_ in steps_of(record.id)] == ["main", "subagent"]
    assert logged == ["Could not compute the origin of the steps of a call"]


def test_a_second_finish_keeps_the_counters_of_the_first(client: TestClient) -> None:
    project, _, job = card_run(client)
    finish_run(client, project["id"], job, usage=usage_of(made("main", 1), made("subagent", 2)))
    finish_run(client, project["id"], job, usage=usage_of(made("main", 50), made("main", 60), made("main", 70)))
    [record] = records()
    assert (record.main_steps, record.subagent_steps, record.main_input_tokens) == (1, 1, 1)


def test_fallback_attempts_are_identified_each_by_its_own_steps(client: TestClient) -> None:
    """The primary is Claude (with origin); the fallback, on agy, reports steps without it."""
    project = make_project(client)
    primary, fallback = _setup_agent_with_fallback(client, project)
    token = issue_token(client, name="v17")["token"]
    primary_usage = {**_usage_payload(primary["identifier"], 10, 5), "steps": [made("main", 4), made("subagent", 6)]}
    fallback_usage = {**_usage_payload(fallback["identifier"], 10, 5), "steps": [made("-", 10)]}
    with client.websocket_connect("/ws/runners") as ws:
        _register(ws, token, repos=[repo_slug(project["repo_url"])], harnesses=["claude", "agy"])
        _, dispatch = _dispatch_card(client, project, ws)
        _finish_step(
            ws,
            dispatch,
            usage=fallback_usage,
            fallback={
                "status": "success", "model": fallback["identifier"], "title": fallback["title"],
                "harness": "agy", "effort": "low",
            },
            primary_attempt={
                "model": primary["identifier"], "harness": "claude", "error": "rate limit exceeded",
                "reason_code": "quota_or_rate_limit", "reason_summary": "Cota ou limite de taxa",
                "usage": primary_usage, "logs": "", "logs_truncated": False,
            },
        )
    attempt1, attempt2 = sorted(records(), key=lambda record: record.attempt_index)
    assert (attempt1.attempt_index, attempt1.origin_reported) == (1, True)
    assert (attempt1.main_input_tokens, attempt1.subagent_input_tokens) == (4, 6)
    assert (attempt2.attempt_index, attempt2.origin_reported) == (2, False)
    assert all(value is None for value in counters_of(attempt2).values())


# ---------- size of the prompt parts of a card call (epic f8e061c6, D8/D10) ----------

PARTS = {"scheme": 1, "agent": 10, "card": 20, "epic": 0, "instructions": 400, "handoff": 5, "chained": 7}
PARTS_V2 = {"scheme": 2, "agent": 10, "card": 20, "epic": 0, "instructions": 400, "context": 55, "platform_notices": 12}
PARTS_ROW = ("scheme", "agent_chars", "card_chars", "epic_chars", "instructions_chars", "handoff_chars", "chained_chars")


def prompt_parts_of() -> dict[uuid.UUID, tuple[int, ...]]:
    """The saved rows by call, as (scheme, agent, card, epic, instructions, handoff, chained)."""

    async def work(session: AsyncSession) -> dict[uuid.UUID, tuple[int, ...]]:
        rows = await session.scalars(select(UsageRecordPromptParts))
        return {row.usage_record_id: tuple(getattr(row, name) for name in PARTS_ROW) for row in rows}

    return run_db(work)


def test_a_card_call_with_prompt_parts_saves_one_row_with_the_sizes(client: TestClient) -> None:
    project, _, job = card_run(client)
    finish_run(client, project["id"], job, usage={**COMPLETE, "prompt_parts": PARTS})
    [record] = records()
    assert prompt_parts_of() == {record.id: (1, 10, 20, 0, 400, 5, 7)}


def test_a_card_call_with_prompt_parts_scheme_2_saves_context_and_platform_notices(client: TestClient) -> None:
    project, _, job = card_run(client)
    finish_run(client, project["id"], job, usage={**COMPLETE, "prompt_parts": PARTS_V2})
    [record] = records()

    async def work(session: AsyncSession) -> UsageRecordPromptParts | None:
        return await session.get(UsageRecordPromptParts, record.id)

    row = run_db(work)
    assert row is not None
    assert (row.scheme, row.agent_chars, row.card_chars, row.epic_chars, row.instructions_chars) == (2, 10, 20, 0, 400)
    assert (row.handoff_chars, row.chained_chars) == (0, 0)
    assert (row.context_chars, row.platform_notices_chars) == (55, 12)


def test_a_card_call_without_prompt_parts_saves_no_row_and_no_estimate(client: TestClient) -> None:
    """Old runner, new instance: the call is recorded as before, with no row."""
    project, _, job = card_run(client)
    finish_run(client, project["id"], job, usage=COMPLETE)
    [record] = records()
    assert record.state == "complete"
    assert prompt_parts_of() == {}


@pytest.mark.parametrize("value", [None, "x", {**PARTS, "scheme": 0}, {**PARTS, "card": -1}, {"scheme": 1, "agent": 1}])
def test_invalid_prompt_parts_save_no_row_and_the_call_is_still_recorded(client: TestClient, value: Any) -> None:
    project, _, job = card_run(client)
    finish_run(client, project["id"], job, usage={**COMPLETE, "prompt_parts": value})
    [record] = records()
    assert (record.state, record.input_tokens) == ("complete", 1200)
    assert prompt_parts_of() == {}


def test_a_run_without_usage_saves_no_row(client: TestClient) -> None:
    project, _, job = card_run(client)
    finish_run(client, project["id"], job)
    [record] = records()
    assert record.state == "none"
    assert prompt_parts_of() == {}


def test_each_attempt_of_a_fallback_saves_its_own_sizes(client: TestClient) -> None:
    project = make_project(client)
    primary, fallback = _setup_agent_with_fallback(client, project)
    token = issue_token(client, name="v17")["token"]
    primary_usage = {**_usage_payload(primary["identifier"], 10, 5), "prompt_parts": PARTS}
    fallback_usage = {
        **_usage_payload(fallback["identifier"], 10, 5), "prompt_parts": {**PARTS, "instructions": 455},
    }
    with client.websocket_connect("/ws/runners") as ws:
        _register(ws, token, repos=[repo_slug(project["repo_url"])], harnesses=["claude", "agy"])
        _, dispatch = _dispatch_card(client, project, ws)
        _finish_step(
            ws,
            dispatch,
            usage=fallback_usage,
            fallback={
                "status": "success", "model": fallback["identifier"], "title": fallback["title"],
                "harness": "agy", "effort": "low",
            },
            primary_attempt={
                "model": primary["identifier"], "harness": "claude", "error": "rate limit exceeded",
                "reason_code": "quota_or_rate_limit", "reason_summary": "Cota ou limite de taxa",
                "usage": primary_usage, "logs": "", "logs_truncated": False,
            },
        )
    attempt1, attempt2 = sorted(records(), key=lambda record: record.attempt_index)
    saved = prompt_parts_of()
    assert saved[attempt1.id][4] == 400
    assert saved[attempt2.id][4] == 455
    assert len(saved) == 2


def test_prompt_parts_are_only_saved_for_card_calls(client: TestClient) -> None:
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
    finish_run(client, project["id"], job, usage={**COMPLETE, "prompt_parts": PARTS})
    idea = make_idea(client, project["id"], dispatch=False)
    run_in_app(client, lambda s: _start_chat(s, idea["id"]))
    finish_discover_turn(client, idea, "ok", usage={**COMPLETE, "prompt_parts": PARTS})
    assert sorted(record.source for record in records()) == ["discover", "epic"]
    assert prompt_parts_of() == {}


def test_the_row_follows_the_call_under_foreign_keys(client: TestClient) -> None:
    """With the foreign key enforced (as in Postgres) the call is inserted first, and deleting it deletes the row."""
    project, _, job = card_run(client)

    async def record_with_foreign_keys(session: AsyncSession) -> uuid.UUID:
        await session.execute(text("PRAGMA foreign_keys = ON"))
        assert await session.scalar(text("PRAGMA foreign_keys")) == 1
        run = await session.scalar(select(AgentRun).where(AgentRun.job_id == job))
        assert run is not None
        usage = RunUsage.model_validate({**COMPLETE, "prompt_parts": PARTS})
        record = await usage_service.record_usage(session, run_status="success", usage=usage, run=run)
        assert record is not None
        await session.commit()
        return record.id

    record_id = run_db(record_with_foreign_keys)
    assert prompt_parts_of() == {record_id: (1, 10, 20, 0, 400, 5, 7)}

    async def delete_call(session: AsyncSession) -> None:
        await session.execute(text("PRAGMA foreign_keys = ON"))
        assert await session.scalar(text("PRAGMA foreign_keys")) == 1
        await session.execute(text("DELETE FROM usage_records WHERE id = :id"), {"id": record_id.hex})

    run_db(delete_call)
    assert prompt_parts_of() == {}


def test_discover_turn_records_usage_per_attempt_and_is_idempotent(client: TestClient) -> None:
    """Epic 3d2a411e (D5): a discover turn accepts attempt_index 1 and 2 independently, deduplicating each pair."""
    project = make_project(client)
    idea = make_idea(client, project["id"], dispatch=False)
    run_in_app(client, lambda s: _start_chat(s, idea["id"]))

    async def work(session: AsyncSession) -> tuple[uuid.UUID | None, uuid.UUID | None, uuid.UUID | None, uuid.UUID]:
        row = await session.scalar(select(DiscoverTurn).where(DiscoverTurn.idea_id == uuid.UUID(idea["id"])))
        assert row is not None
        usage = RunUsage.model_validate(COMPLETE)
        first = await usage_service.record_usage(
            session,
            run_status="failed",
            usage=usage,
            turn=row,
            project_id=uuid.UUID(project["id"]),
            idea_kind=IdeaKind.PRODUCT,
            attempt_index=1,
            harness_override="claude",
        )
        dup_first = await usage_service.record_usage(
            session,
            run_status="failed",
            usage=usage,
            turn=row,
            project_id=uuid.UUID(project["id"]),
            idea_kind=IdeaKind.PRODUCT,
            attempt_index=1,
            harness_override="claude",
        )
        second = await usage_service.record_usage(
            session,
            run_status="success",
            usage=usage,
            turn=row,
            project_id=uuid.UUID(project["id"]),
            idea_kind=IdeaKind.PRODUCT,
            attempt_index=2,
            harness_override="agy",
        )
        await session.commit()
        return (
            first.id if first else None,
            dup_first.id if dup_first else None,
            second.id if second else None,
            row.id,
        )

    first_id, dup_id, second_id, turn_id = run_db(work)
    assert first_id is not None
    assert dup_id is None
    assert second_id is not None
    assert first_id != second_id

    saved = sorted(records(), key=lambda r: r.attempt_index)
    assert [(r.discover_turn_id, r.attempt_index, r.run_status) for r in saved] == [
        (turn_id, 1, "failed"),
        (turn_id, 2, "success"),
    ]


# ---------- Codex usage pricing & partial estimate (D10) ----------


def _codex_usage(
    model: str = "gpt-5-codex",
    *,
    input_tokens: int = 1_000_000,
    output_tokens: int = 500_000,
    cache_read_tokens: int = 2_000_000,
) -> dict[str, Any]:
    """Usage payload shaped like `runner/agentic_runner/harnesses/codex.py` emits: complete, no cost, cached input split."""
    return {
        "state": "complete",
        "cost_usd": None,
        "duration_ms": 1200,
        "num_turns": 2,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cache_read_tokens": cache_read_tokens,
        "cache_write_tokens": 0,
        "models": [
            {
                "model": model,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "cache_read_tokens": cache_read_tokens,
                "cache_write_tokens": 0,
                "cost_usd": None,
            }
        ],
    }


def test_codex_priced_model_charges_cache_read_tokens_as_input(client: TestClient) -> None:
    """D10: Codex separates cached input tokens; when priced in the catalog they are billed at the input rate."""
    add_priced_model("gpt-5-codex", "2", "10", harness=ModelHarness.CODEX)
    project, _, job = card_run(client)

    async def set_codex_snapshot(session: AsyncSession) -> None:
        run = await session.scalar(select(AgentRun).where(AgentRun.job_id == job))
        assert run is not None
        run.agent_snapshot = {**run.agent_snapshot, "harness": "codex"}
        await session.commit()

    run_db(set_codex_snapshot)
    finish_run(client, project["id"], job, usage=_codex_usage())
    [record] = records()
    [line] = record.models
    # (1M input + 2M cache_read) * $2/M + 0.5M output * $10/M = $6 + $5 = $11
    assert (record.state, record.cost_usd, record.cost_source) == ("complete", Decimal(11), "calculated")
    assert (line.model, line.cost_usd, line.cost_source) == ("gpt-5-codex", Decimal(11), "calculated")
    assert (record.input_tokens, record.output_tokens, record.cache_read_tokens, record.cache_write_tokens) == (
        1_000_000,
        500_000,
        2_000_000,
        0,
    )


def test_codex_without_catalog_price_records_partial_estimate_with_tokens(client: TestClient) -> None:
    """D10: without catalog prices, a complete Codex run keeps all tokens and becomes `partial` with cost=None."""
    project, _, job = card_run(client)

    async def set_codex_snapshot(session: AsyncSession) -> None:
        run = await session.scalar(select(AgentRun).where(AgentRun.job_id == job))
        assert run is not None
        run.agent_snapshot = {**run.agent_snapshot, "harness": "codex"}
        await session.commit()

    run_db(set_codex_snapshot)
    finish_run(client, project["id"], job, usage=_codex_usage(model="gpt-5-codex-unpriced"))
    [record] = records()
    [line] = record.models
    assert (record.state, record.cost_usd) == ("partial", None)
    assert (line.model, line.cost_usd) == ("gpt-5-codex-unpriced", None)
    assert (record.input_tokens, record.output_tokens, record.cache_read_tokens) == (1_000_000, 500_000, 2_000_000)


def test_codex_mixed_priced_and_unpriced_models_is_partial_without_total(client: TestClient) -> None:
    """RF-25: a Codex run with only some models priced must not claim a (understated) total cost."""
    add_priced_model("gpt-5-codex", "2", "10", harness=ModelHarness.CODEX)
    project, _, job = card_run(client)

    async def set_codex_snapshot(session: AsyncSession) -> None:
        run = await session.scalar(select(AgentRun).where(AgentRun.job_id == job))
        assert run is not None
        run.agent_snapshot = {**run.agent_snapshot, "harness": "codex"}
        await session.commit()

    run_db(set_codex_snapshot)
    usage = _codex_usage(model="gpt-5-codex")
    unpriced = _codex_usage(model="gpt-5-codex-unpriced")["models"][0]
    usage["models"].append(unpriced)
    usage["input_tokens"] *= 2
    usage["output_tokens"] *= 2
    usage["cache_read_tokens"] *= 2
    finish_run(client, project["id"], job, usage=usage)
    [record] = records()
    by_model = {line.model: line for line in record.models}
    assert (record.state, record.cost_usd) == ("partial", None)
    assert by_model["gpt-5-codex"].cost_usd == Decimal(11)
    assert by_model["gpt-5-codex-unpriced"].cost_usd is None
    assert record.input_tokens == 2_000_000


def test_non_codex_harness_does_not_charge_cache_read_tokens(client: TestClient) -> None:
    """D7 preserved: `agy` and `claude` still ignore `cache_read_tokens` even with the same payload shape."""
    add_priced_model("shared-model", "2", "10", harness=ModelHarness.CLAUDE)
    project, _, job = card_run(client)
    finish_run(client, project["id"], job, usage=_codex_usage(model="shared-model"))
    [record] = records()
    # 1M input * $2/M + 0.5M output * $10/M = $2 + $5 = $7 (2M cache_read ignored)
    assert (record.state, record.cost_usd, record.cost_source) == ("complete", Decimal(7), "calculated")


def test_codex_fallback_attempts_are_recorded_separately_and_grouped_by_model(client: TestClient) -> None:
    """D10: primary (claude) and fallback (codex) are recorded as separate attempts and grouped by model."""
    from datetime import UTC, datetime

    add_priced_model("claude-primary", "3", "15", harness=ModelHarness.CLAUDE)
    add_priced_model("gpt-5-codex", "2", "10", harness=ModelHarness.CODEX)
    project, _, job = card_run(client)
    at = datetime(2026, 10, 15, 12, 0, tzinfo=UTC)

    async def work(session: AsyncSession) -> None:
        run = await session.scalar(select(AgentRun).where(AgentRun.job_id == job))
        assert run is not None
        run.started_at = at
        await usage_service.record_usage(
            session,
            run_status="failed",
            usage=RunUsage.model_validate(_codex_usage(model="claude-primary")),
            run=run,
            attempt_index=1,
            harness_override="claude",
        )
        await usage_service.record_usage(
            session,
            run_status="success",
            usage=RunUsage.model_validate(_codex_usage(model="gpt-5-codex")),
            run=run,
            attempt_index=2,
            harness_override="codex",
        )
        await session.commit()

    run_db(work)
    attempt1, attempt2 = sorted(records(), key=lambda r: r.attempt_index)
    # Attempt 1 (claude): 1M*$3 + 0.5M*$15 = $10.50 (2M cache_read ignored)
    assert (attempt1.attempt_index, attempt1.run_status, attempt1.cost_usd) == (1, "failed", Decimal("10.5"))
    # Attempt 2 (codex): (1M+2M)*$2 + 0.5M*$10 = $11.00 (2M cache_read charged as input)
    assert (attempt2.attempt_index, attempt2.run_status, attempt2.cost_usd) == (2, "success", Decimal(11))

    summary = client.get(
        "/api/v1/usage/summary",
        params={"from": "2026-10-01", "to": "2026-10-30", "tz": "America/Sao_Paulo", "project_id": project["id"]},
    )
    assert summary.status_code == 200, summary.text
    body = summary.json()
    assert body["totals"]["runs"] == 2
    assert body["totals"]["cost_usd"] == 21.5
    by_model = {row["model"]: row for row in body["models"]}
    assert set(by_model) == {"claude-primary", "gpt-5-codex"}
    assert (by_model["claude-primary"]["cost_usd"], by_model["claude-primary"]["cost_source"]) == (10.5, "calculated")
    assert (by_model["gpt-5-codex"]["cost_usd"], by_model["gpt-5-codex"]["cost_source"]) == (11.0, "calculated")
    assert "harness" not in by_model["gpt-5-codex"]

