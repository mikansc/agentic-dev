"""Per-project slot queue: `waiting_slot`, FIFO drain, auto-advance and handoff (feature 028, US3).

research R5, R10, R18, R19, R22, R23, R24; contracts/api-and-events.md.
"""

import asyncio
import uuid
from datetime import datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import DeliveryStageData, StageStatus, TaskCard
from app.schemas.ws_messages import JobFinished
from app.services import handoffs as handoff_service
from app.services.connection_manager import manager
from app.services.orchestrator import orchestrator
from tests.conftest import (
    default_board,
    make_chain,
    make_project,
    put_inline_pipeline,
    run_db,
    run_in_app,
    runner_online,
    set_card,
    set_column_pipelines,
    make_agent,
    sync_runner,
)
from tests.test_handoff_dispatch import CONTENT, _human_version, _setup

# ---------- helpers ----------


def _limit(client: TestClient, project_id: str, max_parallel: int) -> None:
    response = client.patch(f"/api/v1/projects/{project_id}", json={"max_parallel": max_parallel})
    assert response.status_code == 200, response.text


def _project(client: TestClient, max_parallel: int = 1, *, auto_advance: bool = False) -> dict[str, Any]:
    """A project whose default board runs one agent in `doing` (and in `review`, for auto-advance)."""
    project = make_project(client)
    dev = make_agent(client, project["id"], name="Dev", model=None, skills=[])
    reviewer = make_agent(client, project["id"], name="Reviewer", model=None, skills=[])
    set_column_pipelines(
        client,
        project["id"],
        {"doing": ([{"agent_id": dev["id"]}], auto_advance), "review": ([{"agent_id": reviewer["id"]}], False)},
    )
    _limit(client, project["id"], max_parallel)
    return project


def _board(client: TestClient, project_id: str) -> dict[str, Any]:
    response = client.post(f"/api/v1/projects/{project_id}/boards", json={"name": "Speckit", "prefix": "SPEC"})
    assert response.status_code == 201, response.text
    board: dict[str, Any] = response.json()
    writer = make_agent(client, project_id, name="Spec Writer", model=None, skills=[])
    set_column_pipelines(client, project_id, {"doing": ([{"agent_id": writer["id"]}], False)}, board_id=board["id"])
    return board


def _card(client: TestClient, project_id: str, title: str = "Fix login", board_id: str | None = None) -> dict[str, Any]:
    body = {"title": title, **({"board_id": board_id} if board_id else {})}
    response = client.post(f"/api/v1/projects/{project_id}/cards", json=body)
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


def _move(client: TestClient, card: dict[str, Any], column: str = "doing") -> dict[str, Any]:
    response = client.post(f"/api/v1/cards/{card['id']}/move", json={"column": column})
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


def _dispatches(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [m for m in messages if m["type"] in ("JOB_DISPATCH", "STAGE_DISPATCH")]


def _finish(runner: Any, dispatch: dict[str, Any], status: str = "success") -> list[dict[str, Any]]:
    """Reports the job of `dispatch` as finished; returns the dispatches the cloud sent meanwhile."""
    if dispatch["type"] == "STAGE_DISPATCH":
        runner.send_json(
            {
                "type": "STAGE_FINISHED",
                "job_id": dispatch["job_id"],
                "delivery_id": dispatch["delivery_id"],
                "phase": dispatch["phase"],
                "status": status,
                "output": "done",
            }
        )
    else:
        runner.send_json(
            {"type": "JOB_FINISHED", "task_id": dispatch["task_id"], "job_id": dispatch["job_id"], "status": status}
        )
    return _dispatches(sync_runner(runner))


def _status(client: TestClient, card: dict[str, Any]) -> str:
    status: str = client.get(f"/api/v1/cards/{card['id']}").json()["status"]
    return status


def _row(card: dict[str, Any]) -> TaskCard:
    async def work(session: AsyncSession) -> TaskCard:
        row = await session.get(TaskCard, uuid.UUID(card["id"]))
        assert row is not None
        return row

    return run_db(work)


def _queue(client: TestClient, project_id: str) -> list[dict[str, Any]]:
    response = client.get(f"/api/v1/projects/{project_id}/slot-queue")
    assert response.status_code == 200, response.text
    items: list[dict[str, Any]] = response.json()["items"]
    return items


def _delivery(client: TestClient, project_id: str) -> tuple[dict[str, Any], str]:
    delivery = client.post(f"/api/v1/projects/{project_id}/deliveries", json={"title": "D"}).json()
    return delivery, f"/api/v1/projects/{project_id}/deliveries/{delivery['id']}"


def _stage(delivery_id: str, phase: str = "discovery") -> DeliveryStageData:
    async def work(session: AsyncSession) -> DeliveryStageData:
        stage = await session.scalar(
            select(DeliveryStageData).where(
                DeliveryStageData.delivery_id == uuid.UUID(delivery_id), DeliveryStageData.phase == phase
            )
        )
        assert stage is not None
        return stage

    return run_db(work)


def _running(client: TestClient, runner: Any, project_id: str, title: str = "Running") -> tuple[dict[str, Any], dict[str, Any]]:
    """A card moved to `doing` and dispatched; returns it and its dispatch."""
    card = _card(client, project_id, title)
    _move(client, card)
    [dispatch] = _dispatches(sync_runner(runner))
    assert dispatch["task_id"] == card["id"]
    return card, dispatch


def _waiting(client: TestClient, runner: Any, project_id: str, title: str, board_id: str | None = None) -> dict[str, Any]:
    card = _card(client, project_id, title, board_id)
    _move(client, card)
    assert _dispatches(sync_runner(runner)) == []
    assert _status(client, card) == "waiting_slot"
    return card


# ---------- T043: card dispatch ----------


def test_card_without_a_free_slot_waits_with_queued_at(client: TestClient) -> None:
    project = _project(client, 1)
    with runner_online(client, project) as runner:
        _running(client, runner, project["id"])
        waiting = _waiting(client, runner, project["id"], "Second")
    row = _row(waiting)
    assert row.queued_at is not None and row.current_job_id is None


def test_card_without_a_runner_is_queued_with_queued_at(client: TestClient) -> None:
    project = _project(client, 1)
    card = _card(client, project["id"])
    assert _move(client, card)["status"] == "queued"
    assert _row(card).queued_at is not None
    # `queued` waits for a runner, not for a slot: it has no position.
    assert _queue(client, project["id"]) == []


def test_manual_move_joins_the_end_of_a_non_empty_queue_even_with_a_free_slot(client: TestClient) -> None:
    project = _project(client, 2)
    earlier = _card(client, project["id"], "Earlier")
    with runner_online(client, project) as runner:
        # Waiting with a slot free: a transient state a drain would fix, written straight in the database.
        set_card(earlier["id"], column="doing", status="waiting_slot", queued_at=datetime.now() - timedelta(minutes=1))
        late = _card(client, project["id"], "Late")
        _move(client, late)
        assert _dispatches(sync_runner(runner)) == []
    assert _status(client, late) == "waiting_slot"
    assert [i["card_id"] for i in _queue(client, project["id"])] == [earlier["id"], late["id"]]


def test_job_finished_dispatches_the_oldest_item_across_boards_and_phases(client: TestClient) -> None:
    project = _project(client, 1)
    put_inline_pipeline(client, project["id"], phases={"discovery": [{"name": "Analyst"}]})
    board = _board(client, project["id"])
    delivery, base = _delivery(client, project["id"])
    with runner_online(client, project) as runner:
        _, first = _running(client, runner, project["id"])
        second = _waiting(client, runner, project["id"], "Second")
        response = client.post(f"{base}/stages/discovery/run")
        assert response.status_code == 202, response.text
        assert response.json()["status"] == "waiting_slot"
        assert _dispatches(sync_runner(runner)) == []
        other = _waiting(client, runner, project["id"], "Other board", board["id"])
        queue = _queue(client, project["id"])
        assert [(i["kind"], i["position"]) for i in queue] == [("card", 1), ("stage", 2), ("card", 3)]

        [d2] = _finish(runner, first)
        assert d2["task_id"] == second["id"]
        [stage] = _finish(runner, d2)
        assert (stage["type"], stage["delivery_id"], stage["phase"]) == ("STAGE_DISPATCH", delivery["id"], "discovery")
        [d3] = _finish(runner, stage)
        assert d3["task_id"] == other["id"] and d3["board_name"] == "Speckit"
        assert _finish(runner, d3) == []
    assert _queue(client, project["id"]) == []
    assert _row(other).queued_at is None


def test_concurrent_job_finished_never_double_dispatch_nor_exceed_the_limit(client: TestClient) -> None:
    project = _project(client, 2)
    with runner_online(client, project) as runner:
        a, da = _running(client, runner, project["id"], "A")
        b, db_ = _running(client, runner, project["id"], "B")
        waiting = [_waiting(client, runner, project["id"], name) for name in ("C", "D", "E")]

        async def both() -> int:
            [conn] = manager.runners_for(uuid.UUID(project["id"]))
            await asyncio.gather(
                *(
                    orchestrator.handle_job_finished(
                        conn,
                        JobFinished(
                            type="JOB_FINISHED", task_id=uuid.UUID(c["id"]), job_id=uuid.UUID(d["job_id"]), status="success"
                        ),
                    )
                    for c, d in ((a, da), (b, db_))
                )
            )
            return conn.slot_jobs

        assert client.portal is not None
        slot_jobs = client.portal.call(both)
        sent = _dispatches(sync_runner(runner))
        statuses = [_status(client, c) for c in waiting]
    assert slot_jobs == 2
    assert sorted(d["task_id"] for d in sent) == sorted([waiting[0]["id"], waiting[1]["id"]])
    assert statuses == ["running", "running", "waiting_slot"]
    assert [(i["card_id"], i["position"]) for i in _queue(client, project["id"])] == [(waiting[2]["id"], 1)]


def test_moving_a_waiting_card_takes_it_out_of_the_queue(client: TestClient) -> None:
    project = _project(client, 1)
    with runner_online(client, project) as runner:
        _running(client, runner, project["id"])
        waiting = _waiting(client, runner, project["id"], "Second")
        moved = _move(client, waiting, "todo")
    assert moved["status"] == "idle"
    assert _row(waiting).queued_at is None
    assert _queue(client, project["id"]) == []


def test_archiving_a_waiting_card_takes_it_out_of_the_queue(client: TestClient) -> None:
    project = _project(client, 1)
    with runner_online(client, project) as runner:
        _running(client, runner, project["id"])
        waiting = _waiting(client, runner, project["id"], "Second")

        async def archive(session: AsyncSession) -> None:
            card = await session.get(TaskCard, uuid.UUID(waiting["id"]))
            assert card is not None
            await orchestrator.archive_card(session, card)

        run_in_app(client, archive)
    row = _row(waiting)
    assert row.is_archived and row.queued_at is None
    assert _queue(client, project["id"]) == []


def test_retry_refuses_a_waiting_card(client: TestClient) -> None:
    project = _project(client, 1)
    with runner_online(client, project) as runner:
        _running(client, runner, project["id"])
        waiting = _waiting(client, runner, project["id"], "Second")
        response = client.post(f"/api/v1/cards/{waiting['id']}/retry")
    assert response.status_code == 409, response.text


def test_raising_max_parallel_drains_the_queue(client: TestClient) -> None:
    project = _project(client, 1)
    with runner_online(client, project) as runner:
        _running(client, runner, project["id"])
        waiting = _waiting(client, runner, project["id"], "Second")
        _limit(client, project["id"], 2)
        messages = sync_runner(runner)
        assert _status(client, waiting) == "running"
    assert [m["type"] for m in messages if m["type"] != "JOB_DISPATCH"] == ["RUNNER_CONFIG"]
    assert [d["task_id"] for d in _dispatches(messages)] == [waiting["id"]]


def test_runner_connecting_dispatches_queued_and_waiting_in_one_pass_by_queued_at(client: TestClient) -> None:
    project = _project(client, 2)
    now = datetime.now()
    cards = [_card(client, project["id"], name) for name in ("Q-late", "W-oldest", "Q-middle")]
    set_card(cards[0]["id"], column="doing", status="queued", queued_at=now - timedelta(minutes=1))
    set_card(cards[1]["id"], column="doing", status="waiting_slot", queued_at=now - timedelta(minutes=3))
    set_card(cards[2]["id"], column="doing", status="queued", queued_at=now - timedelta(minutes=2))
    with runner_online(client, project) as runner:
        sent = _dispatches(sync_runner(runner))
    assert [d["task_id"] for d in sent] == [cards[1]["id"], cards[2]["id"]]
    # The last one keeps its place, now waiting for a slot rather than for a runner.
    assert _status(client, cards[0]) == "waiting_slot"
    assert [(i["card_id"], i["position"]) for i in _queue(client, project["id"])] == [(cards[0]["id"], 1)]


# ---------- T044: auto-advance and handoff ----------


def test_auto_advance_inherits_the_freed_slot(client: TestClient) -> None:
    project = _project(client, 1, auto_advance=True)
    with runner_online(client, project) as runner:
        card, dispatch = _running(client, runner, project["id"], "Chain")
        waiting = _waiting(client, runner, project["id"], "Waiting")
        [advanced] = _finish(runner, dispatch)
    assert (advanced["task_id"], advanced["column"]) == (card["id"], "review")
    assert _status(client, waiting) == "waiting_slot"
    assert [(i["card_id"], i["position"]) for i in _queue(client, project["id"])] == [(waiting["id"], 1)]


def test_produced_handoff_reaches_the_auto_advanced_card_with_a_full_queue(client: TestClient) -> None:
    project, card = _setup(
        client, {"doing": {"handoff_produces": True}, "review": {"handoff_consumes": True}}, auto_advance=("doing",)
    )
    _limit(client, project["id"], 1)
    with runner_online(client, project) as runner:
        _move(client, card)
        [dispatch] = _dispatches(sync_runner(runner))
        waiting = _waiting(client, runner, project["id"], "Waiting")
        for step in dispatch["steps"]:
            runner.send_json(
                {
                    "type": "AGENT_RUN_FINISHED",
                    "job_id": dispatch["job_id"],
                    "step_index": step["step_index"],
                    "status": "success",
                    "output": "ok",
                    **({"handoff": CONTENT} if step is dispatch["steps"][-1] else {}),
                }
            )
        [advanced] = _finish(runner, dispatch)
    assert advanced["column"] == "review"
    assert advanced["handoff"]["content"]["summary"] == CONTENT["summary"]
    assert _status(client, waiting) == "waiting_slot"


def test_card_waiting_in_a_consuming_column_gets_the_handoff_of_the_dispatch_moment(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True}, "review": {"handoff_consumes": True}})
    _limit(client, project["id"], 1)
    with runner_online(client, project) as runner:
        _, blocker = _running(client, runner, project["id"], "Blocker")
        _human_version(client, card, "doing", {**CONTENT, "summary": "v1"})
        _move(client, card, "review")
        assert _dispatches(sync_runner(runner)) == []
        assert _status(client, card) == "waiting_slot"
        _human_version(client, card, "doing", {**CONTENT, "summary": "v2"})
        [dispatch] = _finish(runner, blocker)
    assert dispatch["task_id"] == card["id"]
    assert dispatch["handoff"]["content"]["summary"] == "v2"


def test_consuming_column_without_handoff_fails_without_entering_the_queue(client: TestClient) -> None:
    project, card = _setup(client, {"doing": {"handoff_produces": True}, "review": {"handoff_consumes": True}})
    _limit(client, project["id"], 1)
    with runner_online(client, project) as runner:
        _running(client, runner, project["id"], "Blocker")
        moved = _move(client, card, "review")
        assert _dispatches(sync_runner(runner)) == []
    assert moved["status"] == "failed"
    assert moved["last_error"] == handoff_service.HANDOFF_UNAVAILABLE
    assert _row(card).queued_at is None
    assert _queue(client, project["id"]) == []


# ---------- T045: phases ----------


def test_run_stage_waits_for_a_slot_and_refuses_to_run_again(client: TestClient) -> None:
    project = _project(client, 1)
    put_inline_pipeline(client, project["id"], phases={"discovery": [{"name": "Analyst"}]})
    delivery, base = _delivery(client, project["id"])
    with runner_online(client, project) as runner:
        _running(client, runner, project["id"])
        assert client.post(f"{base}/stages/discovery/run").json()["status"] == "waiting_slot"
        again = client.post(f"{base}/stages/discovery/run")
    assert again.status_code == 409
    assert again.json()["detail"] == "Phase is waiting for a free slot"
    assert _stage(delivery["id"]).queued_at is not None


def test_run_stage_without_a_runner_is_refused(client: TestClient) -> None:
    project = _project(client, 1)
    put_inline_pipeline(client, project["id"], phases={"discovery": [{"name": "Analyst"}]})
    delivery, base = _delivery(client, project["id"])
    response = client.post(f"{base}/stages/discovery/run")
    assert response.status_code == 409
    assert response.json()["code"] == "runner_offline"
    assert _stage(delivery["id"]).status == StageStatus.DRAFT


def test_stage_dispatched_from_the_queue_uses_the_pipeline_and_context_of_the_moment(client: TestClient) -> None:
    project = _project(client, 1)
    put_inline_pipeline(client, project["id"], phases={"discovery": [{"name": "Analyst"}]})
    delivery, base = _delivery(client, project["id"])
    with runner_online(client, project) as runner:
        _, blocker = _running(client, runner, project["id"])
        assert client.post(f"{base}/stages/discovery/run").json()["status"] == "waiting_slot"
        # While it waits, the pipeline changes and another phase gets an approved artifact.
        put_inline_pipeline(client, project["id"], phases={"discovery": [{"name": "Analyst"}, {"name": "Critic"}]})

        async def approve(session: AsyncSession) -> None:
            session.add(
                DeliveryStageData(
                    delivery_id=uuid.UUID(delivery["id"]),
                    phase="technical_studies",
                    status=StageStatus.APPROVED,
                    content="Use Postgres",
                    artifacts={},
                )
            )

        run_db(approve)
        [dispatch] = _finish(runner, blocker)
    assert dispatch["type"] == "STAGE_DISPATCH"
    assert [s["name"] for s in dispatch["steps"]] == ["Analyst", "Critic"]
    assert dispatch["context"] == {"Estudos Técnicos": "Use Postgres"}
    stage = _stage(delivery["id"])
    assert stage.status == StageStatus.RUNNING and stage.queued_at is None


def test_waiting_stage_is_active_work(client: TestClient) -> None:
    project = _project(client, 1)
    put_inline_pipeline(client, project["id"], phases={"discovery": [{"name": "Analyst"}]})
    delivery, base = _delivery(client, project["id"])
    with runner_online(client, project) as runner:
        _running(client, runner, project["id"])
        client.post(f"{base}/stages/discovery/run")
        response = client.post(f"{base}/archive", json={"reason": "No longer needed"})
    assert response.status_code == 409
    assert response.json()["active"] == {"stages": ["discovery"], "cards": []}


# ---------- T046: endpoint and SLOT_QUEUE ----------


def test_slot_queue_endpoint_and_event(client: TestClient) -> None:
    project = _project(client, 1)
    put_inline_pipeline(client, project["id"], phases={"discovery": [{"name": "Analyst"}]})
    board = _board(client, project["id"])
    main = default_board(client, project["id"])
    delivery, base = _delivery(client, project["id"])
    queued = _card(client, project["id"], "Queued, no runner")
    _move(client, queued)  # `queued` while no runner is online
    with (
        client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser,
        runner_online(client, project) as runner,
    ):
        # The queued card took the only slot when the runner connected.
        assert [d["task_id"] for d in _dispatches(sync_runner(runner))] == [queued["id"]]
        first = _waiting(client, runner, project["id"], "First")
        client.post(f"{base}/stages/discovery/run")
        other = _waiting(client, runner, project["id"], "Other", board["id"])
        events = []
        for _ in range(50):
            msg = browser.receive_json()
            if msg["type"] == "SLOT_QUEUE":
                events.append(msg)
                if len(msg["items"]) == 3:
                    break
    expected = [
        {"kind": "card", "card_id": first["id"], "board_id": main["id"], "delivery_id": None, "phase": None, "position": 1},
        {"kind": "stage", "card_id": None, "board_id": None, "delivery_id": delivery["id"], "phase": "discovery", "position": 2},
        {"kind": "card", "card_id": other["id"], "board_id": board["id"], "delivery_id": None, "phase": None, "position": 3},
    ]
    assert _queue(client, project["id"]) == expected
    assert events[-1]["project_id"] == project["id"]
    assert events[-1]["items"] == expected
    # The first event is the drain that dispatched the queued card when the runner connected.
    assert [len(e["items"]) for e in events] == [0, 1, 2, 3]


def test_slot_queue_endpoint_of_unknown_project(client: TestClient) -> None:
    assert client.get(f"/api/v1/projects/{uuid.uuid4()}/slot-queue").status_code == 404


def test_make_chain_projects_still_dispatch_without_a_queue(client: TestClient) -> None:
    """Sanity: the default limit (2) lets two cards run side by side."""
    project = make_project(client)
    make_chain(client, project["id"], ("Dev",))
    with runner_online(client, project) as runner:
        for name in ("A", "B"):
            _running(client, runner, project["id"], name)
