"""Column handoff in card dispatches (feature 027: US1, US4, US5; research R4–R9)."""

import json
import uuid
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from litellm.types.utils import (
    ChatCompletionMessageToolCall,
    Choices,
    Function,
    Message,
    ModelResponse,
    Usage,
)
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from app.core.crypto import encrypt
from app.models import (
    Agent,
    AgentRun,
    AgentRunContext,
    AppSettings,
    CardHandoff,
    HandoffOrigin,
    InstructorMode,
    ModelCatalogEntry,
    ModelHarness,
    ProviderKind,
    ProviderProfile,
    TaskCard,
    UsageRecord,
    UsageSource,
)
from app.models.app_settings import SINGLETON_ID
from app.schemas.handoff import HandoffContent
from app.services import handoffs as handoff_service
from app.services import structured_output
from tests.conftest import (
    default_board,
    get_user,
    make_agent,
    make_epic,
    make_project,
    run_db,
    receive_until,
    run_in_app,
    runner_online,
    set_card,
    set_column_pipelines,
    sync_runner,
)

CONTENT = {"summary": "Built the login", "decisions": ["JWT"], "pending": ["tests"], "risks": []}


def _setup(
    client: TestClient,
    flags: dict[str, dict[str, bool]],
    *,
    agents: tuple[str, ...] = ("doing", "review"),
    auto_advance: tuple[str, ...] = (),
) -> tuple[dict[str, Any], dict[str, Any]]:
    """A project whose default board has two agents in each of `agents`, with handoff `flags`."""
    project = make_project(client)
    board = default_board(client, project["id"])
    # Agents are not shared between columns: an agent never consumes what it produced itself (epic 04edd5a0, D9).
    pipelines = {}
    for column in agents:
        col_flags = flags.get(column, {})
        produces = bool(col_flags.get("handoff_produces"))
        steps = []
        for idx, n in enumerate(("first", "second")):
            overrides: dict[str, Any] = {}
            if produces and idx == 1:
                overrides["context_manifest"] = {
                    "schema_version": 1,
                    "read": {
                        "card": True,
                        "epic": True,
                        "scope": False,
                        "source": "all_producers",
                        "default_fields": ["summary", "decisions", "pending", "risks", "refs"],
                        "extras": [],
                    },
                    "produce": {
                        "default_fields": ["summary", "decisions", "pending", "risks", "refs"],
                        "extras": [],
                    },
                }
            steps.append({"agent_id": make_agent(client, project["id"], name=f"{column}-{n}", **overrides)["id"]})
        pipelines[column] = (steps, column in auto_advance)
    set_column_pipelines(client, project["id"], pipelines)
    current = client.get(f"/api/v1/boards/{board['id']}/columns").json()
    columns = [
        {
            "key": c["key"],
            "name": c["name"],
            "auto_advance": flags.get(c["key"], {}).get("auto_advance", c["auto_advance"]),
        }
        for c in current["columns"]
    ]
    response = client.put(
        f"/api/v1/boards/{board['id']}/columns", json={"expected_version": current["columns_version"], "columns": columns}
    )
    assert response.status_code == 200, response.text
    card = client.post(f"/api/v1/projects/{project['id']}/cards", json={"title": "Login"}).json()
    return project, card


def _context(dispatch: dict[str, Any]) -> str | None:
    """The rendered context the first step of a dispatch receives (epic 04edd5a0, D5, D11)."""
    return dispatch["context_text"]


def _move(client: TestClient, runner: Any, card: dict[str, Any], column: str) -> dict[str, Any] | None:
    assert client.post(f"/api/v1/cards/{card['id']}/move", json={"column": column}).status_code == 200
    sent = [m for m in sync_runner(runner) if m["type"] == "JOB_DISPATCH"]
    return sent[0] if sent else None


def _finish(
    runner: Any,
    card: dict[str, Any],
    dispatch: dict[str, Any],
    *,
    handoff: dict[str, Any] | None = None,
    job_status: str = "success",
    last_output: str = "ok",
    last_warnings: list[dict[str, str]] | None = None,
    commit_hash: str | None = None,
    pr_url: str | None = None,
    system_refs: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Reports every step as successful (the last one with `handoff`) and the job; returns what the
    cloud sent meanwhile (e.g. the next column's dispatch)."""
    steps = dispatch["steps"]
    for step in steps:
        is_last = step is steps[-1]
        message: dict[str, Any] = {
            "type": "AGENT_RUN_FINISHED",
            "job_id": dispatch["job_id"],
            "step_index": step["step_index"],
            "agent_run_id": step["agent_run_id"],
            "status": "success",
            "output": last_output if is_last else "ok",
        }
        if is_last and last_warnings is not None:
            message["warnings"] = last_warnings
        if handoff is not None and is_last:
            message["handoff"] = handoff
        if system_refs is not None and is_last:
            message["handoff_system_refs"] = system_refs
        runner.send_json(message)
    job_msg: dict[str, Any] = {
        "type": "JOB_FINISHED",
        "task_id": card["id"],
        "job_id": dispatch["job_id"],
        "status": job_status,
    }
    if commit_hash is not None:
        job_msg["commit_hash"] = commit_hash
    if pr_url is not None:
        job_msg["pr_url"] = pr_url
    runner.send_json(job_msg)
    return sync_runner(runner)


def _versions(card_id: str) -> list[tuple[str, int, str]]:
    async def work(session: AsyncSession) -> list[tuple[str, int, str]]:
        rows = (
            await session.scalars(
                select(CardHandoff).where(CardHandoff.card_id == uuid.UUID(card_id)).order_by(CardHandoff.created_at)
            )
        ).all()
        return [(h.column_key, h.version, h.origin.value) for h in rows]

    return run_db(work)


def _job_runs(job_id: str) -> list[AgentRun]:
    async def work(session: AsyncSession) -> list[AgentRun]:
        rows = await session.scalars(
            select(AgentRun).where(AgentRun.job_id == uuid.UUID(job_id)).order_by(AgentRun.step_index)
        )
        return list(rows)

    return run_db(work)


def _first_run(job_id: str) -> AgentRun:
    async def work(session: AsyncSession) -> AgentRun:
        run = await session.scalar(
            select(AgentRun).where(AgentRun.job_id == uuid.UUID(job_id)).order_by(AgentRun.step_index).limit(1)
        )
        assert run is not None
        return run

    return run_db(work)


def _contexts(run_ids: list[uuid.UUID]) -> dict[uuid.UUID, AgentRunContext]:
    async def work(session: AsyncSession) -> dict[uuid.UUID, AgentRunContext]:
        rows = await session.scalars(
            select(AgentRunContext)
            .where(AgentRunContext.agent_run_id.in_(run_ids))
            .options(undefer(AgentRunContext.text))
        )
        return {c.agent_run_id: c for c in rows}

    return run_db(work)


def _human_version(client: TestClient, card: dict[str, Any], column: str, content: dict[str, Any]) -> CardHandoff:
    async def work(session: AsyncSession) -> CardHandoff:
        stored = await session.get(TaskCard, uuid.UUID(card["id"]))
        assert stored is not None
        return await handoff_service.create_version(
            session, stored, column, HandoffContent.model_validate(content), origin=HandoffOrigin.HUMAN
        )

    return run_in_app(client, work)


# ---------- US1: production and consumption ----------


def test_producing_column_saves_a_version_the_consumer_receives(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True}, "review": {"handoff_consumes": True}})
    with runner_online(client, project) as runner:
        doing = _move(client, runner, card, "doing")
        assert doing is not None
        assert (doing["steps"][-1]["produces"], doing["context_text"]) == (True, None)
        _finish(runner, card, doing, handoff={**CONTENT, "extra": 1})
        assert _versions(card["id"]) == [("doing", 1, "agent")]

        review = _move(client, runner, card, "review")
    assert review is not None
    assert review["steps"][-1]["produces"] is False
    text = _context(review)
    assert text is not None and text.startswith("## Handoff da coluna Doing")
    assert "Built the login" in text and "- JWT" in text
    first = _first_run(review["job_id"])
    assert first.consumed_handoff_id is not None


def test_runs_list_shows_the_consumed_version(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True}, "review": {"handoff_consumes": True}})
    with runner_online(client, project) as runner:
        doing = _move(client, runner, card, "doing")
        assert doing is not None
        _finish(runner, card, doing, handoff=CONTENT)
        _move(client, runner, card, "review")
    runs = client.get(f"/api/v1/cards/{card['id']}/runs").json()
    consumed = [r["consumed_handoff"] for r in runs if r["target"] == "review"]
    # Only the first run records the version at dispatch; the next ones are recorded as the chain goes (D9, D21).
    assert len(consumed) == 2
    assert [c for c in consumed if c is not None] == [consumed[0]]
    assert consumed[0]["column_key"] == "doing" and consumed[0]["version"] == 1


def test_auto_advance_dispatches_the_next_column_with_the_new_version(client: TestClient) -> None:
    project, card = _setup(
        client,
        {"doing": {"handoff_produces": True, "auto_advance": True}, "review": {"handoff_consumes": True}},
        auto_advance=("doing",),
    )
    with runner_online(client, project) as runner:
        doing = _move(client, runner, card, "doing")
        assert doing is not None
        sent = _finish(runner, card, doing, handoff=CONTENT)
    review = next(m for m in sent if m["type"] == "JOB_DISPATCH")
    assert review["column"] == "review" and "Built the login" in _context(review)


def test_consumer_gets_only_the_most_recent_other_column(client: TestClient) -> None:
    project, card = _setup(
        client,
        {
            "doing": {"handoff_produces": True},
            "review": {"handoff_produces": True, "handoff_consumes": True},
            "staging": {"handoff_consumes": True},
        },
        agents=("doing", "review", "staging"),
    )
    with runner_online(client, project) as runner:
        doing = _move(client, runner, card, "doing")
        assert doing is not None
        _finish(runner, card, doing, handoff=CONTENT)
        review = _move(client, runner, card, "review")
        assert review is not None and "## Handoff da coluna Doing" in _context(review)
        _finish(runner, card, review, handoff={**CONTENT, "summary": "Reviewed"})
        staging = _move(client, runner, card, "staging")
    assert staging is not None
    assert _context(staging).startswith("## Handoff da coluna Review")
    assert "Reviewed" in _context(staging)


def test_card_moved_back_gets_the_later_columns_handoff(client: TestClient) -> None:
    project, card = _setup(
        client,
        {"doing": {"handoff_produces": True, "handoff_consumes": True}, "review": {"handoff_produces": True}},
    )
    _human_version(client, card, "todo", CONTENT)  # something for doing to consume the first time
    with runner_online(client, project) as runner:
        doing = _move(client, runner, card, "doing")
        assert doing is not None
        _finish(runner, card, doing, handoff=CONTENT)
        review = _move(client, runner, card, "review")
        assert review is not None
        _finish(runner, card, review, handoff={**CONTENT, "summary": "Needs fixes"})
        back = _move(client, runner, card, "doing")
    assert back is not None
    assert _context(back).startswith("## Handoff da coluna Review") and "Needs fixes" in _context(back)


def test_columns_without_flags_dispatch_as_before(client: TestClient) -> None:
    project, card = _setup(client, {})
    with runner_online(client, project) as runner:
        doing = _move(client, runner, card, "doing")
        assert doing is not None
        _finish(runner, card, doing)
    assert (doing["steps"][-1]["produces"], doing["context_text"]) == (False, None)
    assert _versions(card["id"]) == []
    assert client.get(f"/api/v1/cards/{card['id']}").json()["status"] == "ready_for_review"


def test_success_without_a_valid_handoff_fails_the_card(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True}})
    with runner_online(client, project) as runner:
        doing = _move(client, runner, card, "doing")
        assert doing is not None
        # The cloud validates again: a blank summary is refused even if the runner let it through.
        _finish(runner, card, doing, handoff={**CONTENT, "summary": " "})
    stored = client.get(f"/api/v1/cards/{card['id']}").json()
    assert stored["status"] == "failed"
    assert "não entregou um handoff válido" in stored["last_error"]
    assert _versions(card["id"]) == []
    last = [r for r in client.get(f"/api/v1/cards/{card['id']}/runs").json() if r["step_index"] == 1][0]
    assert last["status"] == "failed" and last["error"].startswith("Invalid handoff:")


# ---------- US4: consuming without a handoff ----------


def test_consumer_without_handoff_dispatches_without_one(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True}, "review": {"handoff_consumes": True}})
    with runner_online(client, project) as runner:
        dispatch = _move(client, runner, card, "review")
    assert dispatch is not None and dispatch["context_text"] is None
    stored = client.get(f"/api/v1/cards/{card['id']}").json()
    assert (stored["column"], stored["status"]) == ("review", "running")
    assert stored["last_error"] is None
    assert _first_run(dispatch["job_id"]).consumed_handoff_id is None


def test_own_columns_handoff_does_not_count(client: TestClient) -> None:
    project, card = _setup(client, {"review": {"handoff_produces": True, "handoff_consumes": True}})
    _human_version(client, card, "review", CONTENT)
    with runner_online(client, project) as runner:
        dispatch = _move(client, runner, card, "review")
    assert dispatch is not None and dispatch["context_text"] is None  # its own column's version is not input for it


def test_retry_after_creating_a_handoff_dispatches_it(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True}, "review": {"handoff_consumes": True}})
    with runner_online(client, project) as runner:
        first = _move(client, runner, card, "review")
        assert first is not None and first["context_text"] is None
        _finish(runner, card, first, job_status="failed")
        _human_version(client, card, "doing", CONTENT)
        assert client.post(f"/api/v1/cards/{card['id']}/retry").status_code == 200
        sent = [m for m in sync_runner(runner) if m["type"] == "JOB_DISPATCH"]
    assert "## Handoff da coluna Doing" in _context(sent[0])


def test_queued_card_is_checked_when_the_runner_comes_online(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True}, "review": {"handoff_consumes": True}})
    set_card(card["id"], column="review", status="queued", requested_by_id=get_user().id)
    with runner_online(client, project) as runner:
        sent = [m for m in sync_runner(runner) if m["type"] == "JOB_DISPATCH"]
    assert [m["context_text"] for m in sent] == [None]
    assert client.get(f"/api/v1/cards/{card['id']}").json()["last_error"] is None


# ---------- US5: lifecycle ----------


def test_each_producing_step_saves_its_version_as_it_ends_whatever_happens_to_the_job(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True}, "review": {"handoff_consumes": True}})
    with runner_online(client, project) as runner:
        first = _move(client, runner, card, "doing")
        assert first is not None
        _finish(runner, card, first, handoff=CONTENT)
        assert client.post(f"/api/v1/cards/{card['id']}/retry").status_code == 409  # not retryable after success
        set_card(card["id"], status="failed")
        for job_status in ("success", "failed", "cancelled"):
            assert client.post(f"/api/v1/cards/{card['id']}/retry").status_code == 200
            dispatch = next(m for m in sync_runner(runner) if m["type"] == "JOB_DISPATCH")
            # The step's handoff is saved when the step ends: a failed or cancelled job keeps it (RF-08, D7).
            _finish(runner, card, dispatch, handoff={**CONTENT, "summary": job_status}, job_status=job_status)
            if job_status != "cancelled":
                set_card(card["id"], status="failed")
        review = _move(client, runner, card, "review")
    assert _versions(card["id"]) == [("doing", n, "agent") for n in (1, 2, 3, 4)]
    assert review is not None and "cancelled" in _context(review)


def test_restart_from_a_later_step_sends_the_handoff(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True}, "review": {"handoff_consumes": True}})
    with runner_online(client, project) as runner:
        doing = _move(client, runner, card, "doing")
        assert doing is not None
        _finish(runner, card, doing, handoff=CONTENT)
        review = _move(client, runner, card, "review")
        assert review is not None
        _finish(runner, card, review)
        chain = client.get(f"/api/v1/cards/{card['id']}/chain").json()
        second = chain["steps"][1]
        response = client.post(
            f"/api/v1/cards/{card['id']}/steps/1/restart", json={"agent_id": second["agent_id"]}
        )
        assert response.status_code == 200, response.text
        restarted = next(m for m in sync_runner(runner) if m["type"] == "JOB_DISPATCH")
    # A restart from step N > 0 delivers the handoff too and the run records the version it received (D5).
    assert [s["step_index"] for s in restarted["steps"]] == [1]
    assert "## Handoff da coluna Doing" in _context(restarted)
    assert _first_run(restarted["job_id"]).consumed_handoff_id is not None


def test_every_run_of_a_consuming_job_records_the_context_it_received(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True}, "review": {"handoff_consumes": True}})
    with runner_online(client, project) as runner:
        doing = _move(client, runner, card, "doing")
        assert doing is not None
        _finish(runner, card, doing, handoff=CONTENT)
        review = _move(client, runner, card, "review")
        assert review is not None
        first = review["steps"][0]
        runner.send_json(
            {
                "type": "AGENT_RUN_FINISHED",
                "job_id": review["job_id"],
                "step_index": first["step_index"],
                "agent_run_id": first["agent_run_id"],
                "status": "success",
                "output": "ok",
            }
        )
        reply = receive_until(runner, "STEP_CONTEXT")
    second = review["steps"][1]
    assert (reply["job_id"], reply["step_index"], reply["agent_run_id"]) == (
        review["job_id"], second["step_index"], second["agent_run_id"]
    )
    assert "## Handoff da coluna Doing" in reply["context_text"]
    runs = _job_runs(review["job_id"])
    assert [str(r.id) for r in runs] == [first["agent_run_id"], second["agent_run_id"]]
    contexts = _contexts([r.id for r in runs])
    assert contexts[runs[0].id].text == review["context_text"]
    assert contexts[runs[1].id].text == reply["context_text"]
    assert contexts[runs[1].id].chars == len(reply["context_text"])
    assert runs[0].consumed_handoff_id is not None and runs[1].consumed_handoff_id is None
    # The producing column's runs received nothing, and still have their registry row.
    empty = _contexts([r.id for r in _job_runs(doing["job_id"])])
    assert len(empty) == 2 and all(c.chars == 0 and c.text is None for c in empty.values())


def test_restart_of_a_consumer_sends_the_newest_version(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True}, "review": {"handoff_consumes": True}})
    with runner_online(client, project) as runner:
        doing = _move(client, runner, card, "doing")
        assert doing is not None
        _finish(runner, card, doing, handoff=CONTENT)
        review = _move(client, runner, card, "review")
        assert review is not None
        _finish(runner, card, review)
        edited = _human_version(client, card, "doing", {**CONTENT, "pending": []})
        chain = client.get(f"/api/v1/cards/{card['id']}/chain").json()
        response = client.post(
            f"/api/v1/cards/{card['id']}/steps/0/restart", json={"agent_id": chain["steps"][0]["agent_id"]}
        )
        assert response.status_code == 200, response.text
        restarted = next(m for m in sync_runner(runner) if m["type"] == "JOB_DISPATCH")
    assert "## Handoff da coluna Doing" in _context(restarted) and "(nenhum)" in _context(restarted)
    assert _first_run(restarted["job_id"]).consumed_handoff_id == edited.id


def test_versions_are_never_deleted(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True}})
    with runner_online(client, project) as runner:
        doing = _move(client, runner, card, "doing")
        assert doing is not None
        _finish(runner, card, doing, handoff=CONTENT)
        set_card(card["id"], status="failed")
        assert client.post(f"/api/v1/cards/{card['id']}/retry").status_code == 200
        dispatch = next(m for m in sync_runner(runner) if m["type"] == "JOB_DISPATCH")
        assert client.post(f"/api/v1/cards/{card['id']}/cancel").status_code == 200
        sync_runner(runner)
        runner.send_json(
            {"type": "JOB_FINISHED", "task_id": card["id"], "job_id": dispatch["job_id"], "status": "cancelled"}
        )
        sync_runner(runner)

    async def count(session: AsyncSession) -> int:
        return int(await session.scalar(select(func.count()).select_from(CardHandoff)) or 0)

    assert run_db(count) == 1


# ---------- Feature 034 US1 (T011): backend handoff normalization fallback ----------


def _seed_structured_model(
    *,
    identifier: str = "gemini-2.5-flash",
    provider: ProviderKind = ProviderKind.GEMINI,
    harness: ModelHarness = ModelHarness.LITELLM,
    instructor_mode: InstructorMode = InstructorMode.AUTO,
    set_as_global: bool = False,
    assign_to_agent_id: str | None = None,
    input_price_per_mtok: Decimal | None = Decimal("0.15"),
    output_price_per_mtok: Decimal | None = Decimal("0.60"),
) -> uuid.UUID:
    async def work(session: AsyncSession) -> uuid.UUID:
        profile = ProviderProfile(
            name=f"Normalizer-{uuid.uuid4().hex[:8]}",
            provider=provider,
            base_url="https://api.anthropic.com" if provider == ProviderKind.ANTHROPIC else None,
            token_encrypted=encrypt("sk-handoff-normalizer-secret"),
        )
        session.add(profile)
        await session.flush()

        model = ModelCatalogEntry(
            title=f"Model {identifier}",
            identifier=identifier,
            harness=harness,
            instructor_mode=instructor_mode,
            provider_profile_id=profile.id,
            input_price_per_mtok=input_price_per_mtok,
            output_price_per_mtok=output_price_per_mtok,
        )
        session.add(model)
        await session.flush()

        if set_as_global:
            settings_row = await session.get(AppSettings, SINGLETON_ID)
            if settings_row is None:
                session.add(AppSettings(id=SINGLETON_ID, structured_output_model_id=model.id))
            else:
                settings_row.structured_output_model_id = model.id

        if assign_to_agent_id is not None:
            agent = await session.get(Agent, uuid.UUID(assign_to_agent_id))
            assert agent is not None
            agent.model_id = model.id

        await session.commit()
        return model.id

    return run_db(work)


def _instructor_union_response(
    outcome_body: dict[str, Any],
    *,
    kwargs: dict[str, Any],
    prompt_tokens: int = 120,
    completion_tokens: int = 35,
) -> ModelResponse:
    wrapped = {"content": outcome_body}
    usage = Usage(
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=prompt_tokens + completion_tokens,
    )
    if "tools" in kwargs and kwargs["tools"]:
        tool_name = kwargs["tools"][0]["function"]["name"]
        tc = ChatCompletionMessageToolCall(
            id="call_norm_1",
            type="function",
            function=Function(name=tool_name, arguments=json.dumps(wrapped)),
        )
        return ModelResponse(
            id="resp_norm_tools",
            choices=[Choices(index=0, message=Message(role="assistant", content=None, tool_calls=[tc]))],
            usage=usage,
        )
    return ModelResponse(
        id="resp_norm_json",
        choices=[Choices(index=0, message=Message(role="assistant", content=json.dumps(wrapped)))],
        usage=usage,
    )


def _backend_usage_records(project_id: str) -> list[UsageRecord]:
    async def work(session: AsyncSession) -> list[UsageRecord]:
        rows = (
            await session.scalars(
                select(UsageRecord)
                .where(
                    UsageRecord.project_id == uuid.UUID(project_id),
                    UsageRecord.source == UsageSource.BACKEND,
                )
                .order_by(UsageRecord.occurred_at)
            )
        ).all()
        return list(rows)

    return run_db(work)


def _last_run_row(job_id: str) -> AgentRun:
    async def work(session: AsyncSession) -> AgentRun:
        run = await session.scalar(
            select(AgentRun).where(AgentRun.job_id == uuid.UUID(job_id)).order_by(AgentRun.step_index.desc()).limit(1)
        )
        assert run is not None
        return run

    return run_db(work)


def test_producing_column_normalizes_missing_handoff_via_global_model_and_auto_advances(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, card = _setup(
        client,
        {"doing": {"handoff_produces": True, "auto_advance": True}, "review": {"handoff_consumes": True}},
        auto_advance=("doing",),
    )
    epic = make_epic(client, project["id"])
    set_card(card["id"], epic_id=uuid.UUID(epic["id"]))
    _seed_structured_model(
        identifier="gemini-2.5-flash",
        provider=ProviderKind.GEMINI,
        harness=ModelHarness.LITELLM,
        set_as_global=True,
    )

    prose_output = (
        "Implemented OAuth2 callback endpoint and PKCE state verification.\n"
        "Decision: store refresh token in an HttpOnly SameSite=Lax cookie."
    )
    seen_calls: list[dict[str, Any]] = []

    async def fake_acompletion(**kwargs: Any) -> ModelResponse:
        seen_calls.append(kwargs)
        return _instructor_union_response(
            {
                "outcome": "extracted",
                "data": {
                    "summary": "Implemented OAuth2 callback endpoint and PKCE state verification.",
                    "decisions": ["Store refresh token in an HttpOnly SameSite=Lax cookie"],
                    "pending": [],
                    "risks": [],
                },
            },
            kwargs=kwargs,
            prompt_tokens=140,
            completion_tokens=42,
        )

    monkeypatch.setattr(structured_output, "acompletion", fake_acompletion)

    with runner_online(client, project) as runner:
        doing = _move(client, runner, card, "doing")
        assert doing is not None
        sent = _finish(
            runner,
            card,
            doing,
            handoff=None,
            last_output=prose_output,
            last_warnings=[{"code": "handoff_unparsed", "detail": "missing <handoff>...</handoff> block"}],
            commit_hash="deadbeef1234",
            pr_url="https://github.com/acme/demo/pull/77",
        )

    assert len(seen_calls) == 1
    user_prompt = seen_calls[0]["messages"][-1]["content"]
    assert prose_output in user_prompt

    # Omitted lists (`pending`, `risks`) filled with `[]`, `produced_handoff` saved, prior warning preserved.
    last_run = _last_run_row(doing["job_id"])
    expected_handoff = {
        "summary": "Implemented OAuth2 callback endpoint and PKCE state verification.",
        "decisions": ["Store refresh token in an HttpOnly SameSite=Lax cookie"],
        "pending": [],
        "risks": [],
    }
    assert last_run.produced_handoff == expected_handoff
    assert [w["code"] for w in last_run.warnings] == ["handoff_unparsed", "handoff_normalized"]

    # UsageRecord(UsageSource.BACKEND) recorded with project_id + epic_id.
    backend_usages = _backend_usage_records(project["id"])
    assert len(backend_usages) == 1
    assert backend_usages[0].epic_id == uuid.UUID(epic["id"])
    assert backend_usages[0].stage_kind == "structured_fallback"
    assert backend_usages[0].agent_name == "Normalização estruturada"
    assert backend_usages[0].run_status == "success"
    assert backend_usages[0].input_tokens == 140
    assert backend_usages[0].output_tokens == 42

    # CardHandoff created, commit_hash & pr_url preserved, and card auto-advanced to `review`.
    assert _versions(card["id"]) == [("doing", 1, "agent")]
    stored = client.get(f"/api/v1/cards/{card['id']}").json()
    assert stored["column"] == "review"
    assert stored["commit_hash"] == "deadbeef1234"
    assert stored["pr_url"] == "https://github.com/acme/demo/pull/77"

    review_dispatch = next(m for m in sent if m["type"] == "JOB_DISPATCH")
    assert review_dispatch["column"] == "review"
    assert "## Handoff da coluna Doing" in _context(review_dispatch)
    assert expected_handoff["summary"] in _context(review_dispatch)


def test_producing_column_normalizes_via_agent_model_fallback_when_global_setting_unset(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True}})
    agents = client.get(f"/api/v1/projects/{project['id']}/agents").json()
    second_agent = next(a for a in agents if a["name"] == "doing-second")
    _seed_structured_model(
        identifier="claude-sonnet-4-5",
        provider=ProviderKind.ANTHROPIC,
        harness=ModelHarness.CLAUDE,
        set_as_global=False,
        assign_to_agent_id=second_agent["id"],
    )

    seen_models: list[str] = []

    async def fake_acompletion(**kwargs: Any) -> ModelResponse:
        seen_models.append(kwargs["model"])
        return _instructor_union_response(
            {
                "outcome": "extracted",
                "data": {
                    "summary": "Refactored session middleware and updated unit tests.",
                    "decisions": [],
                    "pending": [],
                    "risks": [],
                },
            },
            kwargs=kwargs,
        )

    monkeypatch.setattr(structured_output, "acompletion", fake_acompletion)

    ws_events: list[dict[str, Any]] = []
    with (
        client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser,
        runner_online(client, project) as runner,
    ):
        doing = _move(client, runner, card, "doing")
        assert doing is not None
        _finish(
            runner,
            card,
            doing,
            handoff=None,
            last_output="Refactored session middleware and updated unit tests; all green.",
            last_warnings=[{"code": "handoff_unparsed", "detail": "'risks' is required"}],
            commit_hash="cafebabe0001",
        )
        for _ in range(25):
            ev = browser.receive_json()
            ws_events.append(ev)
            if ev["type"] == "CARD_UPDATED" and ev["card"]["status"] == "ready_for_review":
                break

    assert seen_models == ["claude-sonnet-4-5"]
    assert _versions(card["id"]) == [("doing", 1, "agent")]
    assert any(
        ev["type"] == "AGENT_RUN_UPDATED"
        and ev["run"]["step_index"] == 1
        and [w["code"] for w in ev["run"]["warnings"]] == ["handoff_unparsed", "handoff_normalized"]
        for ev in ws_events
    )
    assert any(ev["type"] == "CARD_HANDOFF" and ev["version"] == 1 for ev in ws_events)
    stored = client.get(f"/api/v1/cards/{card['id']}").json()
    assert stored["status"] == "ready_for_review"
    assert stored["commit_hash"] == "cafebabe0001"
    last_run = _last_run_row(doing["job_id"])
    assert [w["code"] for w in last_run.warnings] == ["handoff_unparsed", "handoff_normalized"]
    assert len(_backend_usage_records(project["id"])) == 1


def test_unrecoverable_handoff_output_fails_run_and_card_preserving_commit_and_blocking_auto_advance(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, card = _setup(
        client,
        {"doing": {"handoff_produces": True, "auto_advance": True}, "review": {"handoff_consumes": True}},
        auto_advance=("doing",),
    )
    _seed_structured_model(
        identifier="gemini-2.5-flash",
        provider=ProviderKind.GEMINI,
        harness=ModelHarness.LITELLM,
        set_as_global=True,
    )

    async def fake_acompletion(**kwargs: Any) -> ModelResponse:
        return _instructor_union_response(
            {
                "outcome": "unrecoverable",
                "reason": "Agent returned a refusal without any summary of executed work.",
            },
            kwargs=kwargs,
            prompt_tokens=90,
            completion_tokens=18,
        )

    monkeypatch.setattr(structured_output, "acompletion", fake_acompletion)

    ws_events: list[dict[str, Any]] = []
    with (
        client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser,
        runner_online(client, project) as runner,
    ):
        doing = _move(client, runner, card, "doing")
        assert doing is not None
        sent = _finish(
            runner,
            card,
            doing,
            handoff=None,
            last_output="I cannot complete this task because the API credentials are missing.",
            last_warnings=[{"code": "handoff_unparsed", "detail": "missing <handoff>...</handoff> block"}],
            commit_hash="abcd1234ef00",
            pr_url="https://github.com/acme/demo/pull/88",
        )
        for _ in range(25):
            ev = browser.receive_json()
            ws_events.append(ev)
            if ev["type"] == "CARD_UPDATED" and ev["card"]["status"] == "failed":
                break

    # Auto-advance blocked, no CardHandoff created, the job is cancelled, so no commit or PR of it is reported (D7).
    assert [m for m in sent if m["type"] == "JOB_DISPATCH"] == []
    assert _versions(card["id"]) == []
    assert any(
        ev["type"] == "AGENT_RUN_UPDATED"
        and ev["run"]["step_index"] == 1
        and ev["run"]["status"] == "failed"
        and ev["run"]["error"] == "Invalid handoff: Agent returned a refusal without any summary of executed work."
        for ev in ws_events
    )
    # The cloud cancels the job when the producer fails, so the job's own commit and PR are never reported (D7).
    assert any(ev["type"] == "CARD_UPDATED" and ev["card"]["status"] == "failed" for ev in ws_events)

    stored = client.get(f"/api/v1/cards/{card['id']}").json()
    assert stored["column"] == "doing"
    assert stored["status"] == "failed"
    assert "Agent returned a refusal without any summary of executed work." in stored["last_error"]
    assert stored["last_error"].startswith('O agente "doing-second" não entregou um handoff válido')

    last_run = _last_run_row(doing["job_id"])
    assert last_run.status.value == "failed"
    assert last_run.error == "Invalid handoff: Agent returned a refusal without any summary of executed work."
    assert last_run.produced_handoff is None
    assert [w["code"] for w in last_run.warnings] == ["handoff_unparsed"]
    assert len(_backend_usage_records(project["id"])) == 1


def test_missing_profile_fails_run_and_card_preserving_commit(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    async def forbidden_acompletion(**_kwargs: Any) -> ModelResponse:
        nonlocal calls
        calls += 1
        raise AssertionError("LLM normalizer must not be called when no profile exists")

    monkeypatch.setattr(structured_output, "acompletion", forbidden_acompletion)

    project, card = _setup(
        client,
        {"doing": {"handoff_produces": True, "auto_advance": True}, "review": {"handoff_consumes": True}},
        auto_advance=("doing",),
    )
    with runner_online(client, project) as runner:
        doing = _move(client, runner, card, "doing")
        assert doing is not None
        sent = _finish(
            runner,
            card,
            doing,
            handoff=None,
            last_output="Implemented login flow without emitting <handoff> block.",
            commit_hash="111122223333",
            pr_url="https://github.com/acme/demo/pull/91",
        )

    assert calls == 0
    assert [m for m in sent if m["type"] == "JOB_DISPATCH"] == []
    stored = client.get(f"/api/v1/cards/{card['id']}").json()
    assert stored["column"] == "doing"
    assert stored["status"] == "failed"
    assert "não entregou um handoff válido" in stored["last_error"]
    last_run = _last_run_row(doing["job_id"])
    assert last_run.status.value == "failed"
    assert last_run.error is not None and last_run.error.startswith("Invalid handoff:")
    assert _backend_usage_records(project["id"]) == []


def test_blank_output_short_circuits_without_llm_call_and_preserves_commit(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    async def forbidden_acompletion(**_kwargs: Any) -> ModelResponse:
        nonlocal calls
        calls += 1
        raise AssertionError("LLM normalizer must not be called on blank output")

    monkeypatch.setattr(structured_output, "acompletion", forbidden_acompletion)

    project, card = _setup(
        client,
        {"doing": {"handoff_produces": True, "auto_advance": True}, "review": {"handoff_consumes": True}},
        auto_advance=("doing",),
    )
    _seed_structured_model(
        identifier="gemini-2.5-flash",
        provider=ProviderKind.GEMINI,
        harness=ModelHarness.LITELLM,
        set_as_global=True,
    )
    with runner_online(client, project) as runner:
        doing = _move(client, runner, card, "doing")
        assert doing is not None
        sent = _finish(
            runner,
            card,
            doing,
            handoff=None,
            last_output="   \n\t  ",
            commit_hash="444455556666",
            pr_url="https://github.com/acme/demo/pull/92",
        )

    assert calls == 0
    assert [m for m in sent if m["type"] == "JOB_DISPATCH"] == []
    stored = client.get(f"/api/v1/cards/{card['id']}").json()
    assert stored["column"] == "doing"
    assert stored["status"] == "failed"
    assert "não entregou um handoff válido" in stored["last_error"]
    last_run = _last_run_row(doing["job_id"])
    assert last_run.status.value == "failed"
    assert last_run.error is not None and last_run.error.startswith("Invalid handoff:")
    assert _backend_usage_records(project["id"]) == []


def test_normalize_handoff_output_records_failed_usage_on_instructor_retry_exhaustion(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = make_project(client)
    _seed_structured_model(
        identifier="gemini-2.5-flash",
        provider=ProviderKind.GEMINI,
        harness=ModelHarness.LITELLM,
        set_as_global=True,
    )

    async def broken_acompletion(**_kwargs: Any) -> ModelResponse:
        return ModelResponse(
            id="resp_bad",
            choices=[Choices(index=0, message=Message(role="assistant", content="not valid json"))],
            usage=Usage(prompt_tokens=50, completion_tokens=10, total_tokens=60),
        )

    monkeypatch.setattr(structured_output, "acompletion", broken_acompletion)

    async def invoke(session: AsyncSession) -> tuple[HandoffContent | None, str | None]:
        return await handoff_service.normalize_handoff_output(
            session,
            raw_output="Implemented login endpoint and session cookie.",
            project_id=uuid.UUID(project["id"]),
        )

    normalized, detail = run_db(invoke)
    assert normalized is None
    assert detail is not None and len(detail) > 0
    usages = _backend_usage_records(project["id"])
    assert len(usages) == 1
    assert usages[0].run_status == "failed"


# ---------- Play (isolated step) ----------


def _play(
    client: TestClient, runner: Any, card: dict[str, Any], step_index: int
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    chain = client.get(f"/api/v1/cards/{card['id']}/chain").json()
    agent_id = chain["steps"][step_index]["agent_id"]
    response = client.post(
        f"/api/v1/cards/{card['id']}/steps/{step_index}/run", json={"agent_id": agent_id}
    )
    assert response.status_code == 200, response.text
    return response.json(), [m for m in sync_runner(runner) if m["type"] == "JOB_DISPATCH"]


def test_play_step_zero_of_a_consumer_without_handoff_runs_without_one(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True}, "review": {"handoff_consumes": True}})
    set_card(card["id"], column="review", status="failed")
    with runner_online(client, project) as runner:
        played, sent = _play(client, runner, card, 0)
    assert (played["column"], played["status"]) == ("review", "running")
    assert [m["context_text"] for m in sent] == [None]


def test_play_step_zero_of_a_consumer_receives_the_handoff(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True}, "review": {"handoff_consumes": True}})
    set_card(card["id"], column="review", status="failed")
    _human_version(client, card, "doing", CONTENT)
    with runner_online(client, project) as runner:
        played, sent = _play(client, runner, card, 0)
        assert played["status"] == "running"
        [dispatch] = sent
    assert [s["step_index"] for s in dispatch["steps"]] == [0]
    assert CONTENT["summary"] in _context(dispatch)
    assert dispatch["steps"][-1]["produces"] is False
    assert _first_run(dispatch["job_id"]).consumed_handoff_id is not None


def test_play_from_a_later_step_in_a_consumer_without_handoff_runs_without_one(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True}, "review": {"handoff_consumes": True}})
    set_card(card["id"], column="review", status="failed")
    with runner_online(client, project) as runner:
        played, sent = _play(client, runner, card, 1)
    assert (played["column"], played["status"]) == ("review", "running")
    assert [m["context_text"] for m in sent] == [None]


def test_play_from_a_later_step_in_a_consumer_attaches_handoff_and_records_it(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True}, "review": {"handoff_consumes": True}})
    set_card(card["id"], column="review", status="failed")
    _human_version(client, card, "doing", CONTENT)
    with runner_online(client, project) as runner:
        played, sent = _play(client, runner, card, 1)
    assert played["status"] == "running"
    [dispatch] = sent
    assert [s["step_index"] for s in dispatch["steps"]] == [1]
    assert "## Handoff da coluna Doing" in _context(dispatch)
    assert _first_run(dispatch["job_id"]).consumed_handoff_id is not None


def test_play_of_a_middle_step_creates_no_handoff_version_and_does_not_fail(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True}}, agents=("doing",))
    set_card(card["id"], column="doing", status="failed")
    with runner_online(client, project) as runner:
        played, sent = _play(client, runner, card, 0)
        assert played["status"] == "running"
        [dispatch] = sent
        assert dispatch["steps"][-1]["produces"] is False
        sent = _finish(runner, card, dispatch, handoff=None, last_output="plain output")
    assert [m for m in sent if m["type"] == "JOB_DISPATCH"] == []
    assert _versions(card["id"]) == []
    stored = client.get(f"/api/v1/cards/{card['id']}").json()
    assert (stored["column"], stored["status"]) == ("doing", "ready_for_review")


def test_play_of_the_last_step_produces_handoff_and_stays_ready_for_review(client: TestClient) -> None:
    project, card = _setup(
        client,
        {"doing": {"handoff_produces": True}, "review": {"handoff_consumes": True}},
        auto_advance=("doing",),
    )
    set_card(card["id"], column="doing", status="failed")
    with runner_online(client, project) as runner:
        played, sent = _play(client, runner, card, 1)
        assert played["status"] == "running"
        [dispatch] = sent
        assert dispatch["steps"][-1]["produces"] is True
        sent = _finish(runner, card, dispatch, handoff=CONTENT)
    assert [m for m in sent if m["type"] == "JOB_DISPATCH"] == []
    assert _versions(card["id"]) == [("doing", 1, "agent")]
    stored = client.get(f"/api/v1/cards/{card['id']}").json()
    assert (stored["column"], stored["status"]) == ("doing", "ready_for_review")


def test_play_of_the_last_step_with_invalid_handoff_fails_the_card_and_clears_the_mark(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True}}, agents=("doing",))
    set_card(card["id"], column="doing", status="failed")
    with runner_online(client, project) as runner:
        _, sent = _play(client, runner, card, 1)
        [dispatch] = sent
        _finish(runner, card, dispatch, handoff={**CONTENT, "summary": " "})
    assert _versions(card["id"]) == []
    stored = client.get(f"/api/v1/cards/{card['id']}").json()
    assert stored["status"] == "failed" and "não entregou um handoff válido" in stored["last_error"]
    assert client.get(f"/api/v1/cards/{card['id']}/chain").json()["isolated_step_index"] is None


def test_play_last_step_keeps_handoff_when_the_chain_grows_during_the_job(client: TestClient) -> None:
    """The handoff decision is the dispatch snapshot, not the chain read at the end (R1)."""
    project, card = _setup(client, {"doing": {"handoff_produces": True}}, agents=("doing",))
    set_card(card["id"], column="doing", status="failed")
    before = client.get(f"/api/v1/cards/{card['id']}/chain").json()["steps"]
    with runner_online(client, project) as runner:
        played, sent = _play(client, runner, card, 1)
        assert played["status"] == "running"
        [dispatch] = sent
        assert dispatch["steps"][-1]["produces"] is True
        third = make_agent(client, project["id"], name="Third")
        steps = [{"agent_id": s["agent_id"]} for s in before]
        steps.append({"agent_id": third["id"]})
        set_column_pipelines(client, project["id"], {"doing": (steps, False)})
        _finish(runner, card, dispatch, handoff=CONTENT)
    assert _versions(card["id"]) == [("doing", 1, "agent")]
    stored = client.get(f"/api/v1/cards/{card['id']}").json()
    assert (stored["column"], stored["status"]) == ("doing", "ready_for_review")


def test_play_middle_step_ignores_handoff_when_the_chain_shrinks_during_the_job(client: TestClient) -> None:
    """A middle-step Play whose agent has no `produce` does not normalize plain output as handoff (R1)."""
    project, card = _setup(client, {}, agents=("doing",))
    set_card(card["id"], column="doing", status="failed")
    first_two = client.get(f"/api/v1/cards/{card['id']}/chain").json()["steps"]
    third = make_agent(
        client,
        project["id"],
        name="Third",
        context_manifest={
            "schema_version": 1,
            "read": {
                "card": True,
                "epic": True,
                "scope": False,
                "source": "all_producers",
                "default_fields": ["summary", "decisions", "pending", "risks", "refs"],
                "extras": [],
            },
            "produce": {
                "default_fields": ["summary", "decisions", "pending", "risks", "refs"],
                "extras": [],
            },
        },
    )
    steps = [{"agent_id": s["agent_id"]} for s in first_two]
    steps.append({"agent_id": third["id"]})
    set_column_pipelines(client, project["id"], {"doing": (steps, False)})
    with runner_online(client, project) as runner:
        played, sent = _play(client, runner, card, 1)
        assert played["status"] == "running"
        [dispatch] = sent
        assert dispatch["steps"][-1]["produces"] is False
        set_column_pipelines(client, project["id"], {"doing": (steps[:2], False)})
        _finish(runner, card, dispatch, handoff=None, last_output="plain output")
    assert _versions(card["id"]) == []
    stored = client.get(f"/api/v1/cards/{card['id']}").json()
    assert (stored["column"], stored["status"]) == ("doing", "ready_for_review")


def test_play_last_step_keeps_handoff_when_column_stops_producing_during_the_job(
    client: TestClient,
) -> None:
    """The Play's handoff follows the dispatch snapshot even if the agent stops producing during the job (R4)."""
    project, card = _setup(
        client,
        {"doing": {"handoff_produces": True}, "review": {"handoff_consumes": True}},
        agents=("doing",),
    )
    set_card(card["id"], column="doing", status="failed")
    chain = client.get(f"/api/v1/cards/{card['id']}/chain").json()["steps"]
    with runner_online(client, project) as runner:
        played, sent = _play(client, runner, card, 1)
        assert played["status"] == "running"
        [dispatch] = sent
        assert dispatch["steps"][-1]["produces"] is True
        off = client.patch(
            f"/api/v1/projects/{project['id']}/agents/{chain[-1]['agent_id']}",
            json={
                "context_manifest": {
                    "schema_version": 1,
                    "read": {
                        "card": True,
                        "epic": True,
                        "scope": False,
                        "source": "all_producers",
                        "default_fields": ["summary", "decisions", "pending", "risks", "refs"],
                        "extras": [],
                    },
                    "produce": None,
                }
            },
        )
        assert off.status_code == 200, off.text
        _finish(runner, card, dispatch, handoff=CONTENT)
    assert _versions(card["id"]) == [("doing", 1, "agent")]
    stored = client.get(f"/api/v1/cards/{card['id']}").json()
    assert (stored["column"], stored["status"]) == ("doing", "ready_for_review")


def test_play_last_step_produces_handoff_when_job_finished_omits_job_id(client: TestClient) -> None:
    """A JOB_FINISHED without `job_id` still finds the card's current job runs for the Play (R2)."""
    project, card = _setup(client, {"doing": {"handoff_produces": True}}, agents=("doing",))
    set_card(card["id"], column="doing", status="failed")
    with runner_online(client, project) as runner:
        played, sent = _play(client, runner, card, 1)
        assert played["status"] == "running"
        [dispatch] = sent
        runner.send_json(
            {
                "type": "AGENT_RUN_FINISHED",
                "job_id": dispatch["job_id"],
                "step_index": 1,
                "status": "success",
                "output": "ok",
                "handoff": CONTENT,
            }
        )
        runner.send_json({"type": "JOB_FINISHED", "task_id": card["id"], "status": "success"})
        sent = sync_runner(runner)
    assert [m for m in sent if m["type"] == "JOB_DISPATCH"] == []
    assert _versions(card["id"]) == [("doing", 1, "agent")]
    stored = client.get(f"/api/v1/cards/{card['id']}").json()
    assert (stored["column"], stored["status"]) == ("doing", "ready_for_review")
    assert client.get(f"/api/v1/cards/{card['id']}/chain").json()["isolated_step_index"] is None


# ---------- system references (epic 3d19367b, D2/D3) ----------

SHA_A, SHA_B = "a" * 40, "b" * 40
SYSTEM_REFS = {
    "files": [
        {"path": "src/a.py", "access": "changed", "change": "modified"},
        {"path": "src/b.py", "access": "changed", "change": "created"},
        {"path": "src/new.py", "access": "changed", "change": "renamed", "previous_path": "src/old.py"},
    ],
    "commits": [{"sha": SHA_A}, {"sha": SHA_B}],
    "pr_url": "https://github.com/acme/demo/pull/5",
}


def _saved(card_id: str) -> list[CardHandoff]:
    async def work(session: AsyncSession) -> list[CardHandoff]:
        rows = await session.scalars(
            select(CardHandoff).where(CardHandoff.card_id == uuid.UUID(card_id)).order_by(CardHandoff.created_at)
        )
        return list(rows)

    return run_db(work)


def _produce(client: TestClient, **finish: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    project, card = _setup(client, {"doing": {"handoff_produces": True}, "review": {"handoff_consumes": True}})
    with runner_online(client, project) as runner:
        doing = _move(client, runner, card, "doing")
        assert doing is not None
        _finish(runner, card, doing, **finish)
    return card, doing


def test_version_carries_the_commits_files_and_pr_the_runner_collected(client: TestClient) -> None:
    card, _ = _produce(client, handoff=CONTENT, system_refs=SYSTEM_REFS)
    [saved] = _saved(card["id"])
    assert saved.agent_refs_status == "absent"
    assert saved.refs is not None
    assert [c["sha"] for c in saved.refs["commits"]] == [SHA_A, SHA_B]
    assert [(f["path"], f["access"]) for f in saved.refs["files"]] == [
        ("src/a.py", "changed"), ("src/b.py", "changed"), ("src/new.py", "changed")
    ]
    assert saved.refs["pr_url"] == "https://github.com/acme/demo/pull/5"
    read = client.get(f"/api/v1/cards/{card['id']}/handoffs").json()["columns"][0]["latest"]
    assert len(read["refs"]["files"]) == 3


def test_column_that_changed_nothing_saves_a_valid_version_without_references(client: TestClient) -> None:
    card, _ = _produce(client, handoff=CONTENT, system_refs={})
    [saved] = _saved(card["id"])
    assert saved.refs is None and saved.content["summary"] == CONTENT["summary"]


def test_card_pr_stands_in_when_the_runner_found_none(client: TestClient) -> None:
    # The card's PR is the one an earlier job of the card already opened: the handoff is saved when the step ends.
    project, card = _setup(client, {"doing": {"handoff_produces": True}, "review": {"handoff_consumes": True}})
    set_card(card["id"], pr_url="https://github.com/acme/demo/pull/8")
    with runner_online(client, project) as runner:
        doing = _move(client, runner, card, "doing")
        assert doing is not None
        _finish(runner, card, doing, handoff=CONTENT, system_refs={})
    [saved] = _saved(card["id"])
    assert saved.refs == {"files": [], "commits": [], "pr_url": "https://github.com/acme/demo/pull/8", "checks": []}


def test_agent_references_are_merged_and_its_commits_ignored(client: TestClient) -> None:
    refs = {
        "files": [
            {"path": "src/a.py", "note": "core"},
            {"path": "src/old.py", "note": "moved"},
            {"path": "docs/x.md"},
            {"path": "docs/x.md", "note": "context"},
        ],
        "commits": [{"sha": "c" * 40}],
        "checks": [{"name": "pytest", "result": "passed"}],
    }
    card, doing = _produce(client, handoff={**CONTENT, "refs": refs}, system_refs=SYSTEM_REFS)
    [saved] = _saved(card["id"])
    assert saved.agent_refs_status == "accepted"
    assert saved.refs is not None
    assert [c["sha"] for c in saved.refs["commits"]] == [SHA_A, SHA_B]
    files = {f["path"]: f for f in saved.refs["files"]}
    assert (files["src/a.py"]["access"], files["src/a.py"]["note"]) == ("changed", "core")
    assert (files["src/new.py"]["change"], files["src/new.py"]["note"]) == ("renamed", "moved")
    assert (files["docs/x.md"]["access"], files["docs/x.md"]["note"]) == ("read", "context")
    assert len(files) == 4 and [c["name"] for c in saved.refs["checks"]] == ["pytest"]
    assert _last_run_row(doing["job_id"]).produced_handoff["refs"]["checks"][0]["name"] == "pytest"


def test_malformed_agent_references_are_discarded_but_the_handoff_is_kept(client: TestClient) -> None:
    bad = {"files": [{"path": "../../etc/passwd"}]}
    card, doing = _produce(client, handoff={**CONTENT, "refs": bad}, system_refs=SYSTEM_REFS)
    [saved] = _saved(card["id"])
    assert saved.agent_refs_status == "discarded"
    assert saved.refs is not None and len(saved.refs["files"]) == 3 and saved.refs["checks"] == []
    run = _last_run_row(doing["job_id"])
    assert run.status == "success" and "refs" not in run.produced_handoff
    assert run.warnings == [
        {
            "code": "handoff_refs_discarded",
            "detail": "Referências do agente descartadas (formato inválido; conferido na plataforma): "
            "files[0].path: caminho fora do repositório",
            "reason": "format",
        }
    ]
    assert client.get(f"/api/v1/cards/{card['id']}").json()["status"] == "ready_for_review"


def test_references_the_runner_discarded_are_saved_as_discarded_with_its_warning(client: TestClient) -> None:
    warning = {"code": "handoff_refs_discarded", "detail": "Referências do agente descartadas", "reason": "existence"}
    card, doing = _produce(client, handoff=CONTENT, system_refs=SYSTEM_REFS, last_warnings=[warning])
    [saved] = _saved(card["id"])
    assert saved.agent_refs_status == "discarded"
    assert saved.refs is not None and len(saved.refs["files"]) == 3 and saved.refs["checks"] == []
    assert _last_run_row(doing["job_id"]).warnings == [warning]  # kept as sent, not duplicated
    assert client.get(f"/api/v1/cards/{card['id']}").json()["status"] == "ready_for_review"


def test_malformed_system_references_never_fail_the_column(client: TestClient) -> None:
    card, _ = _produce(client, handoff=CONTENT, system_refs={"commits": [{"sha": "not-a-sha"}]})
    [saved] = _saved(card["id"])
    assert saved.refs is None
    assert client.get(f"/api/v1/cards/{card['id']}").json()["status"] == "ready_for_review"


@pytest.mark.parametrize("job_status", ["failed", "cancelled"])
def test_failed_or_cancelled_jobs_keep_the_version_the_step_already_saved(client: TestClient, job_status: str) -> None:
    card, _ = _produce(client, handoff=CONTENT, system_refs=SYSTEM_REFS, job_status=job_status)
    [saved] = _saved(card["id"])  # saved when the producing step ended (RF-08, D7)
    assert saved.refs is not None and len(saved.refs["commits"]) == 2


def test_play_of_the_last_step_saves_the_system_references(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True}, "review": {"handoff_consumes": True}})
    set_card(card["id"], column="doing", status="failed")
    with runner_online(client, project) as runner:
        _, [dispatch] = _play(client, runner, card, 1)
        _finish(runner, card, dispatch, handoff=CONTENT, system_refs=SYSTEM_REFS)
    [saved] = _saved(card["id"])
    assert saved.refs is not None and len(saved.refs["commits"]) == 2


def test_recovered_handoff_keeps_the_system_references_and_none_from_the_agent(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True}, "review": {"handoff_consumes": True}})
    _seed_structured_model(
        identifier="gemini-2.5-flash", provider=ProviderKind.GEMINI, harness=ModelHarness.LITELLM, set_as_global=True
    )
    seen: list[dict[str, Any]] = []

    async def fake_acompletion(**kwargs: Any) -> ModelResponse:
        seen.append(kwargs)
        return _instructor_union_response(
            {"outcome": "extracted", "data": {**CONTENT}}, kwargs=kwargs, prompt_tokens=10, completion_tokens=5
        )

    monkeypatch.setattr(structured_output, "acompletion", fake_acompletion)
    with runner_online(client, project) as runner:
        doing = _move(client, runner, card, "doing")
        assert doing is not None
        _finish(
            runner, card, doing, handoff=None, last_output="Changed src/zzz.py, see commit 1234567",
            last_warnings=[{"code": "handoff_unparsed", "detail": "missing <handoff> block"}],
            system_refs=SYSTEM_REFS,
        )
    assert "src/zzz.py" not in json.dumps(_saved(card["id"])[0].refs)
    [saved] = _saved(card["id"])
    assert saved.agent_refs_status == "recovered"
    assert saved.refs is not None
    assert [c["sha"] for c in saved.refs["commits"]] == [SHA_A, SHA_B] and len(saved.refs["files"]) == 3
    assert saved.refs["checks"] == [] and saved.refs["pr_url"] == SYSTEM_REFS["pr_url"]
    assert "Ignore any files, commits" in seen[0]["messages"][0]["content"]
