"""Protocol v6: job worktrees and the per-project slot limit (feature 028, contracts/runner-protocol.md)."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.models.enums import JobKind
from app.schemas.slot_queue import SlotQueueItem
from app.schemas.ws_messages import (
    RUNNER_PROTOCOL_VERSION,
    JobDispatch,
    RunnerConfig,
    SlotQueueEvent,
    StageDispatch,
    WorktreeRelease,
    WorktreeSync,
)
from app.services.connection_manager import ActiveJob, ConnectionManager, RunnerConnection
from tests.conftest import (
    add_card_run,
    chain_card,
    make_chain,
    make_idea,
    make_project,
    put_inline_pipeline,
    register_runner,
    sync_runner,
)


class _NullSocket:
    async def send_json(self, data: Any) -> None:
        pass

    async def close(self, code: int = 1000, reason: str | None = None) -> None:
        pass


def _conn(project_id: uuid.UUID, name: str, *kinds: JobKind) -> RunnerConnection:
    conn = RunnerConnection(socket=_NullSocket(), runner_id=uuid.uuid4(), project_id=project_id, name=name)
    for kind in kinds:
        conn.active_jobs[uuid.uuid4()] = ActiveJob(kind, uuid.uuid4() if kind == JobKind.CARD else None)
    return conn


async def _manager(*conns: RunnerConnection) -> ConnectionManager:
    manager = ConnectionManager()
    for conn in conns:
        await manager.add_runner(conn)
    return manager


def test_protocol_is_6() -> None:
    assert RUNNER_PROTOCOL_VERSION == 6


def test_v5_runner_is_refused(client: TestClient) -> None:
    project = make_project(client)
    with client.websocket_connect("/ws/runners") as ws:
        ws.send_json(
            {"type": "RUNNER_REGISTER", "token": project["runner_token"], "runner_name": "old", "protocol_version": 5}
        )
        error = ws.receive_json()
        assert error["type"] == "ERROR" and error["detail"].startswith("Runner outdated")
        assert "protocol 6 required" in error["detail"]
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 4426
    assert client.get(f"/api/v1/projects/{project['id']}").json()["runner_online"] is False


def test_v6_runner_receives_max_parallel(client: TestClient) -> None:
    project = make_project(client)
    with client.websocket_connect("/ws/runners") as ws:
        reply = register_runner(ws, project["runner_token"])
    assert reply["project_id"] == project["id"]
    assert reply["max_parallel"] == 2


def test_stage_dispatch_carries_base_branch(client: TestClient) -> None:
    project = make_project(client, default_branch="develop")
    put_inline_pipeline(client, project["id"], phases={"discovery": [{"name": "Analyst"}]})
    delivery = client.post(f"/api/v1/projects/{project['id']}/deliveries", json={"title": "D"}).json()
    base = f"/api/v1/projects/{project['id']}/deliveries/{delivery['id']}"
    with client.websocket_connect("/ws/runners") as ws:
        register_runner(ws, project["runner_token"])
        assert client.post(f"{base}/stages/discovery/run").status_code == 202
        dispatch = ws.receive_json()
    assert dispatch["type"] == "STAGE_DISPATCH"
    assert dispatch["base_branch"] == "develop"
    assert dispatch["setup_command"] is None


def test_dispatch_messages_shape() -> None:
    job = JobDispatch(
        task_id=uuid.uuid4(),
        job_id=uuid.uuid4(),
        column="doing",
        branch_name="b",
        base_branch="main",
        title="T",
        description="",
        steps=[],
    ).model_dump(mode="json")
    assert job["setup_command"] is None
    stage = StageDispatch(
        job_id=uuid.uuid4(),
        delivery_id=uuid.uuid4(),
        phase="discovery",
        title="T",
        objective="",
        context={},
        steps=[],
        base_branch="main",
        setup_command="uv sync",
    ).model_dump(mode="json")
    assert (stage["base_branch"], stage["setup_command"]) == ("main", "uv sync")
    with pytest.raises(ValueError):
        StageDispatch(  # type: ignore[call-arg]
            job_id=uuid.uuid4(), delivery_id=uuid.uuid4(), phase="discovery", title="T", objective="", context={}, steps=[]
        )


def test_new_cloud_messages_shape() -> None:
    pid, cid, did = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    assert RunnerConfig(project_id=pid, max_parallel=3).model_dump(mode="json") == {
        "type": "RUNNER_CONFIG",
        "project_id": str(pid),
        "max_parallel": 3,
    }
    assert WorktreeSync(project_id=pid, cards=[cid], deliveries=[did]).model_dump(mode="json") == {
        "type": "WORKTREE_SYNC",
        "project_id": str(pid),
        "cards": [str(cid)],
        "deliveries": [str(did)],
    }
    assert WorktreeRelease(project_id=pid, kind="card", id=cid).model_dump(mode="json") == {
        "type": "WORKTREE_RELEASE",
        "project_id": str(pid),
        "kind": "card",
        "id": str(cid),
    }
    event = SlotQueueEvent(
        project_id=pid, items=[SlotQueueItem(kind="stage", delivery_id=did, phase="discovery", position=1)]
    ).model_dump(mode="json")
    assert event["type"] == "SLOT_QUEUE"
    assert event["items"][0]["kind"] == "stage" and event["items"][0]["position"] == 1


def test_slot_jobs_ignore_discover() -> None:
    conn = _conn(uuid.uuid4(), "a", JobKind.CARD, JobKind.STAGE, JobKind.DISCOVER, JobKind.DISCOVER)
    assert conn.slot_jobs == 2
    assert len(conn.active_jobs) == 4


async def test_has_runner() -> None:
    pid = uuid.uuid4()
    manager = await _manager(_conn(pid, "a"))
    assert manager.has_runner(pid) is True
    assert manager.has_runner(uuid.uuid4()) is False


async def test_pick_runner_without_limit_counts_every_job() -> None:
    pid = uuid.uuid4()
    busy = _conn(pid, "busy", JobKind.DISCOVER, JobKind.DISCOVER)
    idle = _conn(pid, "idle", JobKind.CARD)
    manager = await _manager(busy, idle)
    assert manager.pick_runner(pid) is idle
    assert manager.pick_runner(uuid.uuid4()) is None


async def test_pick_runner_with_limit_uses_slot_jobs() -> None:
    pid = uuid.uuid4()
    # Discover turns do not take a slot: "chatty" has 0 slot jobs despite 3 jobs in flight.
    chatty = _conn(pid, "chatty", JobKind.DISCOVER, JobKind.DISCOVER, JobKind.DISCOVER)
    working = _conn(pid, "working", JobKind.CARD)
    manager = await _manager(chatty, working)
    assert manager.pick_runner(pid, max_parallel=2) is chatty
    chatty.active_jobs[uuid.uuid4()] = ActiveJob(JobKind.STAGE)
    chatty.active_jobs[uuid.uuid4()] = ActiveJob(JobKind.CARD, uuid.uuid4())
    # chatty is full (2 slot jobs); working still has a free slot.
    assert manager.pick_runner(pid, max_parallel=2) is working
    working.active_jobs[uuid.uuid4()] = ActiveJob(JobKind.STAGE)
    assert manager.pick_runner(pid, max_parallel=2) is None
    # Without a limit (discover) a runner is always returned.
    assert manager.pick_runner(pid) is not None
    assert manager.pick_runner(uuid.uuid4(), max_parallel=2) is None


def _move_to_doing(client: TestClient, project_id: str) -> dict[str, Any]:
    card = client.post(f"/api/v1/projects/{project_id}/cards", json={"title": "Fix login"})
    assert card.status_code == 201, card.text
    moved = client.post(f"/api/v1/cards/{card.json()['id']}/move", json={"column": "doing"})
    assert moved.status_code == 200, moved.text
    result: dict[str, Any] = moved.json()
    return result


def test_card_jobs_go_to_the_least_busy_runner_up_to_the_limit(client: TestClient) -> None:
    """Two runners, max_parallel = 2: four card jobs spread over both, the fifth waits; a discover
    turn still runs with every slot busy (US2, SC-005)."""
    project = make_project(client)
    make_chain(client, project["id"], ("Dev",))
    assert client.patch(f"/api/v1/projects/{project['id']}", json={"max_parallel": 2}).status_code == 200
    with (
        client.websocket_connect("/ws/runners") as first,
        client.websocket_connect("/ws/runners") as second,
    ):
        register_runner(first, project["runner_token"], "a")
        register_runner(second, project["runner_token"], "b")
        receivers: list[str] = []
        for _ in range(4):
            card = _move_to_doing(client, project["id"])
            got = {
                name: [m for m in sync_runner(ws) if m["type"] == "JOB_DISPATCH"]
                for name, ws in (("a", first), ("b", second))
            }
            [(name, dispatches)] = [(n, d) for n, d in got.items() if d]
            assert [d["task_id"] for d in dispatches] == [card["id"]]
            receivers.append(name)
        assert receivers == ["a", "b", "a", "b"]

        fifth = _move_to_doing(client, project["id"])
        assert sync_runner(first) == [] and sync_runner(second) == []
        assert client.get(f"/api/v1/cards/{fifth['id']}").json()["status"] == "waiting_slot"

        idea = make_idea(client, project["id"])
        discover = [m for ws in (first, second) for m in sync_runner(ws) if m["type"] == "DISCOVER_DISPATCH"]
    assert [d["turn_id"] for d in discover] == [idea["active_turn"]["id"]]


# ---------- US4: setup command in every dispatch (T065) ----------

SETUP = "uv sync && npm ci"


def test_job_dispatch_carries_the_setup_command(client: TestClient) -> None:
    project = make_project(client)
    make_chain(client, project["id"], ("Dev",))
    assert client.patch(f"/api/v1/projects/{project['id']}", json={"worktree_setup_command": SETUP}).status_code == 200
    with client.websocket_connect("/ws/runners") as ws:
        register_runner(ws, project["runner_token"])
        _move_to_doing(client, project["id"])
        [dispatch] = [m for m in sync_runner(ws) if m["type"] == "JOB_DISPATCH"]
    assert dispatch["setup_command"] == SETUP


def test_resumed_restart_carries_the_setup_command(client: TestClient) -> None:
    project = make_project(client)
    agents = make_chain(client, project["id"], ("Planner", "Coder"))
    assert client.patch(f"/api/v1/projects/{project['id']}", json={"worktree_setup_command": SETUP}).status_code == 200
    card = chain_card(client, project["id"], "failed")
    job = add_card_run(card, 0, agents[0]["id"], "success", output="the plan")
    add_card_run(card, 1, agents[1]["id"], "failed", job_id=job)
    # No runner online: the restart is queued and resumes when one connects.
    restarted = client.post(f"/api/v1/cards/{card['id']}/steps/1/restart", json={"agent_id": agents[1]["id"]})
    assert restarted.status_code == 200, restarted.text
    assert restarted.json()["status"] == "queued"
    with client.websocket_connect("/ws/runners") as ws:
        register_runner(ws, project["runner_token"])
        [dispatch] = [m for m in sync_runner(ws) if m["type"] == "JOB_DISPATCH"]
    assert [s["step_index"] for s in dispatch["steps"]] == [1]
    assert dispatch["setup_command"] == SETUP


def test_stage_dispatch_carries_the_setup_command(client: TestClient) -> None:
    project = make_project(client)
    put_inline_pipeline(client, project["id"], phases={"discovery": [{"name": "Analyst"}]})
    assert client.patch(f"/api/v1/projects/{project['id']}", json={"worktree_setup_command": SETUP}).status_code == 200
    delivery = client.post(f"/api/v1/projects/{project['id']}/deliveries", json={"title": "D"}).json()
    base = f"/api/v1/projects/{project['id']}/deliveries/{delivery['id']}"
    with client.websocket_connect("/ws/runners") as ws:
        register_runner(ws, project["runner_token"])
        assert client.post(f"{base}/stages/discovery/run").status_code == 202
        [dispatch] = [m for m in sync_runner(ws) if m["type"] == "STAGE_DISPATCH"]
    assert dispatch["setup_command"] == SETUP
