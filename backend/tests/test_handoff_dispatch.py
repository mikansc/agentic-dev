"""Column handoff in card dispatches (feature 027: US1, US4, US5; research R4–R9)."""

import uuid
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AgentRun, CardHandoff, HandoffOrigin, TaskCard
from app.schemas.handoff import HandoffContent
from app.services import handoffs as handoff_service
from tests.conftest import (
    default_board,
    get_user,
    make_agent,
    make_project,
    run_db,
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
    first, second = make_agent(client, project["id"], name="First"), make_agent(client, project["id"], name="Second")
    steps = [{"agent_id": first["id"]}, {"agent_id": second["id"]}]
    set_column_pipelines(client, project["id"], {c: (steps, c in auto_advance) for c in agents})
    current = client.get(f"/api/v1/boards/{board['id']}/columns").json()
    columns = [
        {"key": c["key"], "name": c["name"], "auto_advance": c["auto_advance"], **flags.get(c["key"], {})}
        for c in current["columns"]
    ]
    response = client.put(
        f"/api/v1/boards/{board['id']}/columns", json={"expected_version": current["columns_version"], "columns": columns}
    )
    assert response.status_code == 200, response.text
    card = client.post(f"/api/v1/projects/{project['id']}/cards", json={"title": "Login"}).json()
    return project, card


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
) -> list[dict[str, Any]]:
    """Reports every step as successful (the last one with `handoff`) and the job; returns what the
    cloud sent meanwhile (e.g. the next column's dispatch)."""
    steps = dispatch["steps"]
    for step in steps:
        message: dict[str, Any] = {
            "type": "AGENT_RUN_FINISHED",
            "job_id": dispatch["job_id"],
            "step_index": step["step_index"],
            "status": "success",
            "output": "ok",
        }
        if handoff is not None and step is steps[-1]:
            message["handoff"] = handoff
        runner.send_json(message)
    runner.send_json({"type": "JOB_FINISHED", "task_id": card["id"], "job_id": dispatch["job_id"], "status": job_status})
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


def _first_run(job_id: str) -> AgentRun:
    async def work(session: AsyncSession) -> AgentRun:
        run = await session.scalar(
            select(AgentRun).where(AgentRun.job_id == uuid.UUID(job_id)).order_by(AgentRun.step_index).limit(1)
        )
        assert run is not None
        return run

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
        assert (doing["produce_handoff"], doing["handoff"]) == (True, None)
        _finish(runner, card, doing, handoff={**CONTENT, "extra": 1})
        assert _versions(card["id"]) == [("doing", 1, "agent")]

        review = _move(client, runner, card, "review")
    assert review is not None
    assert review["produce_handoff"] is False
    assert review["handoff"] == {"column_key": "doing", "column_name": "Doing", "version": 1, "content": CONTENT}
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
    assert consumed[0]["column_key"] == "doing" and consumed[0]["version"] == 1
    assert consumed[1] is None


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
    assert review["column"] == "review" and review["handoff"]["version"] == 1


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
        assert review is not None and review["handoff"]["column_key"] == "doing"
        _finish(runner, card, review, handoff={**CONTENT, "summary": "Reviewed"})
        staging = _move(client, runner, card, "staging")
    assert staging is not None
    assert staging["handoff"]["column_key"] == "review"
    assert staging["handoff"]["content"]["summary"] == "Reviewed"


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
    assert (back["handoff"]["column_key"], back["handoff"]["content"]["summary"]) == ("review", "Needs fixes")


def test_columns_without_flags_dispatch_as_before(client: TestClient) -> None:
    project, card = _setup(client, {})
    with runner_online(client, project) as runner:
        doing = _move(client, runner, card, "doing")
        assert doing is not None
        _finish(runner, card, doing)
    assert (doing["produce_handoff"], doing["handoff"]) == (False, None)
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
    assert stored["last_error"] == handoff_service.HANDOFF_MISSING
    assert _versions(card["id"]) == []
    last = [r for r in client.get(f"/api/v1/cards/{card['id']}/runs").json() if r["step_index"] == 1][0]
    assert last["status"] == "failed" and last["error"].startswith("Invalid handoff:")


# ---------- US4: consuming without a handoff ----------


def test_consumer_without_handoff_fails_without_dispatching(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True}, "review": {"handoff_consumes": True}})
    with runner_online(client, project) as runner:
        assert _move(client, runner, card, "review") is None
    stored = client.get(f"/api/v1/cards/{card['id']}").json()
    assert (stored["column"], stored["status"]) == ("review", "failed")
    assert stored["last_error"] == handoff_service.HANDOFF_UNAVAILABLE
    assert client.get(f"/api/v1/cards/{card['id']}/runs").json() == []


def test_own_columns_handoff_does_not_count(client: TestClient) -> None:
    project, card = _setup(client, {"review": {"handoff_produces": True, "handoff_consumes": True}})
    _human_version(client, card, "review", CONTENT)
    with runner_online(client, project) as runner:
        assert _move(client, runner, card, "review") is None
    assert client.get(f"/api/v1/cards/{card['id']}").json()["last_error"] == handoff_service.HANDOFF_UNAVAILABLE


def test_retry_after_creating_a_handoff_dispatches_it(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True}, "review": {"handoff_consumes": True}})
    with runner_online(client, project) as runner:
        assert _move(client, runner, card, "review") is None
        _human_version(client, card, "doing", CONTENT)
        assert client.post(f"/api/v1/cards/{card['id']}/retry").status_code == 200
        sent = [m for m in sync_runner(runner) if m["type"] == "JOB_DISPATCH"]
    assert sent[0]["handoff"]["version"] == 1


def test_queued_card_is_checked_when_the_runner_comes_online(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True}, "review": {"handoff_consumes": True}})
    set_card(card["id"], column="review", status="queued", requested_by_id=get_user().id)
    with runner_online(client, project) as runner:
        sent = [m for m in sync_runner(runner) if m["type"] == "JOB_DISPATCH"]
    assert sent == []
    assert client.get(f"/api/v1/cards/{card['id']}").json()["last_error"] == handoff_service.HANDOFF_UNAVAILABLE


# ---------- US5: lifecycle ----------


def test_each_successful_run_adds_a_version_and_failures_add_none(client: TestClient) -> None:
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
            # The last step's handoff was saved on the run, but only a successful job keeps it.
            _finish(runner, card, dispatch, handoff={**CONTENT, "summary": job_status}, job_status=job_status)
            if job_status != "cancelled":
                set_card(card["id"], status="failed")
        review = _move(client, runner, card, "review")
    assert _versions(card["id"]) == [("doing", 1, "agent"), ("doing", 2, "agent")]
    assert review is not None and review["handoff"]["version"] == 2
    assert review["handoff"]["content"]["summary"] == "success"


def test_restart_from_a_later_step_does_not_send_the_handoff(client: TestClient) -> None:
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
    # The handoff still travels (the runner shows it to step 0 only), but no run records consuming it.
    assert [s["step_index"] for s in restarted["steps"]] == [1]
    assert _first_run(restarted["job_id"]).consumed_handoff_id is None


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
    assert restarted["handoff"]["version"] == 2 and restarted["handoff"]["content"]["pending"] == []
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
