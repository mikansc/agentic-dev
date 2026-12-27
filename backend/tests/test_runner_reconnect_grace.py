"""v15 reconnect grace: a lost card job survives a short disconnect and is claimed on reconnection.

The runner process keeps the agent running when only the socket drops (deploy, sleep, Wi-Fi). The first
group drives the orchestrator directly, with fake sessions, so the grace registry is exercised without a
live WebSocket; the integration group uses real /ws/runners sessions for the claim handshake.
"""

import time
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from starlette.websockets import WebSocketDisconnect

from app.core.config import get_settings
from app.models import AgentRun, CardStatus, TaskCard
from app.models.enums import JobKind
from app.schemas.ws_messages import MIN_RUNNER_PROTOCOL_VERSION, RUNNER_PROTOCOL_VERSION
from app.services.connection_manager import ActiveJob, RunnerConnection, manager
from app.services.orchestrator import orchestrator
from tests.conftest import (
    AGENT,
    RUNNER_REPOS,
    add_card_run,
    chain_card,
    get_user,
    make_agent,
    make_project,
    put_inline_pipeline,
    run_db,
    run_in_app,
    set_card,
    set_column_pipelines,
    sync_runner,
)


class _NullSocket:
    """A session socket that only accepts sends: the orchestrator never reads from it here."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, data: Any) -> None:
        self.sent.append(data)

    async def close(self, code: int = 1000, reason: str | None = None) -> None:
        pass


def _running_card(
    client: TestClient,
    project: dict[str, Any],
    owner: uuid.UUID,
    *,
    runner_id: uuid.UUID | None = None,
    protocol_version: int | None = None,
) -> tuple[dict[str, Any], uuid.UUID]:
    """The owner's card in Doing with an in-flight job, as a dispatched card job leaves it."""
    card = chain_card(client, project["id"], status="running")
    job_id = uuid.uuid4()
    values: dict[str, Any] = {"requested_by_id": owner, "current_job_id": job_id}
    if runner_id is not None:
        values["current_runner_id"] = runner_id
    if protocol_version is not None:
        values["current_runner_protocol_version"] = protocol_version
    set_card(card["id"], **values)
    return card, job_id


def _connection(
    owner: uuid.UUID,
    project: dict[str, Any],
    *,
    runner_id: uuid.UUID | None = None,
    protocol_version: int = 15,
    claimed_jobs: list[uuid.UUID] | None = None,
    socket: _NullSocket | None = None,
) -> RunnerConnection:
    return RunnerConnection(
        socket=socket or _NullSocket(),  # type: ignore[arg-type]
        runner_id=runner_id or uuid.uuid4(),
        owner_id=owner,
        token_id=uuid.uuid4(),
        name="mika-local-macbook",
        projects=frozenset({uuid.UUID(project["id"])}),
        protocol_version=protocol_version,
        claimed_jobs=claimed_jobs or [],
    )


def _status(card: dict[str, Any]) -> CardStatus:
    async def work(session: Any) -> CardStatus:
        found = await session.get(TaskCard, uuid.UUID(card["id"]))
        assert found is not None
        return found.status

    return run_db(work)


def _lose(client: TestClient, conn: RunnerConnection, job_id: uuid.UUID, card: dict[str, Any]) -> None:
    conn.active_jobs[job_id] = ActiveJob(JobKind.CARD, uuid.UUID(card["id"]), project_id=uuid.UUID(card["project_id"]))
    run_in_app(client, lambda _session: orchestrator.on_runner_lost(conn))


def test_a_lost_card_job_stays_reserved_and_a_claiming_reconnection_adopts_it(client: TestClient) -> None:
    project = make_project(client)
    owner = get_user().id
    card, job_id = _running_card(client, project, owner)
    runner_id = uuid.uuid4()
    lost = _connection(owner, project, runner_id=runner_id)

    _lose(client, lost, job_id, card)

    # The card does not fail during the grace: the agent may still be running on the machine.
    assert _status(card) == CardStatus.RUNNING
    assert job_id in orchestrator._lost_jobs

    reconnected = _connection(owner, project, runner_id=runner_id, claimed_jobs=[job_id])
    adopted = run_in_app(client, lambda _session: orchestrator.adopt_jobs(reconnected))

    assert adopted == 1
    assert reconnected.active_jobs[job_id].kind == JobKind.CARD
    assert job_id not in orchestrator._lost_jobs
    # A reconnected machine that claimed everything has nothing left to expire.
    assert run_in_app(client, lambda _session: orchestrator.expire_lost_jobs(runner_id)) == 0
    assert _status(card) == CardStatus.RUNNING


def test_the_grace_ending_without_a_claim_fails_the_card(client: TestClient) -> None:
    project = make_project(client)
    owner = get_user().id
    card, job_id = _running_card(client, project, owner)
    get_settings().runner_reconnect_grace_seconds = 0.05
    conn = _connection(owner, project)

    _lose(client, conn, job_id, card)
    assert _status(card) == CardStatus.RUNNING
    assert job_id in orchestrator._lost_jobs
    time.sleep(0.1)

    # The heartbeat monitor may expire the record first (it ticks every 0.2 s in tests): the contract is
    # that the card ends runner_disconnected, not which caller did it.
    run_in_app(client, lambda _session: orchestrator.expire_lost_jobs())

    assert _status(card) == CardStatus.RUNNER_DISCONNECTED
    assert job_id not in orchestrator._lost_jobs


def test_a_v14_runner_still_fails_the_card_immediately(client: TestClient) -> None:
    project = make_project(client)
    owner = get_user().id
    card, job_id = _running_card(client, project, owner)
    old = _connection(owner, project, protocol_version=14)

    _lose(client, old, job_id, card)

    assert _status(card) == CardStatus.RUNNER_DISCONNECTED
    assert orchestrator._lost_jobs == {}


def test_a_reconnection_without_the_job_fails_it_right_away(client: TestClient) -> None:
    project = make_project(client)
    owner = get_user().id
    card, job_id = _running_card(client, project, owner)
    runner_id = uuid.uuid4()
    lost = _connection(owner, project, runner_id=runner_id)

    _lose(client, lost, job_id, card)
    # The same machine came back and did not list the job: nothing will finish it, so stop waiting.
    reconnected = _connection(owner, project, runner_id=runner_id)
    run_in_app(client, lambda _session: orchestrator.adopt_jobs(reconnected))

    assert run_in_app(client, lambda _session: orchestrator.expire_lost_jobs(runner_id)) == 1
    assert _status(card) == CardStatus.RUNNER_DISCONNECTED


def test_a_backend_restart_keeps_the_running_card_inside_the_grace(client: TestClient) -> None:
    project = make_project(client)
    owner = get_user().id
    runner_id = uuid.uuid4()
    card, job_id = _running_card(client, project, owner, runner_id=runner_id, protocol_version=15)

    # The new process finds the card still RUNNING and must not fail it while a runner can claim it.
    run_in_app(client, lambda _session: orchestrator.recover_after_restart())

    assert _status(card) == CardStatus.RUNNING
    record = orchestrator._lost_jobs[job_id]
    assert record.runner_id == runner_id
    reconnected = _connection(owner, project, runner_id=runner_id, claimed_jobs=[job_id])
    assert run_in_app(client, lambda _session: orchestrator.adopt_jobs(reconnected)) == 1
    assert reconnected.active_jobs[job_id].kind == JobKind.CARD


def test_a_backend_restart_keeps_only_v15_jobs_and_fails_the_v14_one(client: TestClient) -> None:
    project = make_project(client)
    owner = get_user().id
    runner_id = uuid.uuid4()
    kept, kept_job = _running_card(client, project, owner, runner_id=runner_id, protocol_version=15)
    old, old_job = _running_card(client, project, owner, runner_id=uuid.uuid4(), protocol_version=14)

    run_in_app(client, lambda _session: orchestrator.recover_after_restart())

    assert _status(kept) == CardStatus.RUNNING
    assert kept_job in orchestrator._lost_jobs
    assert _status(old) == CardStatus.RUNNER_DISCONNECTED
    assert old_job not in orchestrator._lost_jobs


def test_a_reconnection_without_the_job_after_a_restart_expires_it_right_away(client: TestClient) -> None:
    project = make_project(client)
    owner = get_user().id
    runner_id = uuid.uuid4()
    card, job_id = _running_card(client, project, owner, runner_id=runner_id, protocol_version=15)
    run_in_app(client, lambda _session: orchestrator.recover_after_restart())
    assert job_id in orchestrator._lost_jobs

    # The machine comes back inside the grace without claiming the job: it is over, no need to wait.
    reconnected = _connection(owner, project, runner_id=runner_id)
    assert run_in_app(client, lambda _session: orchestrator.adopt_jobs(reconnected)) == 0
    assert run_in_app(client, lambda _session: orchestrator.expire_lost_jobs(runner_id, owner_id=owner)) == 1
    assert _status(card) == CardStatus.RUNNER_DISCONNECTED
    assert orchestrator._lost_jobs == {}


def test_a_backend_restart_without_the_grace_fails_the_running_card(client: TestClient) -> None:
    project = make_project(client)
    owner = get_user().id
    card, _job_id = _running_card(client, project, owner, runner_id=uuid.uuid4(), protocol_version=15)
    get_settings().runner_reconnect_grace_seconds = 0

    run_in_app(client, lambda _session: orchestrator.recover_after_restart())

    assert _status(card) == CardStatus.RUNNER_DISCONNECTED
    assert orchestrator._lost_jobs == {}


def test_a_card_cancelled_during_the_grace_is_not_adopted_and_its_job_is_cancelled(client: TestClient) -> None:
    project = make_project(client)
    owner = get_user().id
    agent = make_agent(client, project["id"], name="Dev", skills=[])
    card, job_id = _running_card(client, project, owner)
    add_card_run(card, 0, agent["id"], "running", job_id=job_id)
    _lose(client, _connection(owner, project, runner_id=uuid.uuid4()), job_id, card)

    response = client.post(f"/api/v1/cards/{card['id']}/cancel")
    assert response.status_code == 200, response.text
    assert _status(card) == CardStatus.CANCELLED
    assert job_id not in orchestrator._lost_jobs

    # The machine reconnects still claiming the job of the cancelled card: it is not adopted back; the
    # cloud tells it to stop the agent instead of letting it run to the end on a cancelled card.
    socket = _NullSocket()
    reconnected = _connection(owner, project, claimed_jobs=[job_id], socket=socket)
    assert run_in_app(client, lambda _session: orchestrator.adopt_jobs(reconnected)) == 0
    assert job_id not in reconnected.active_jobs
    cancels = [msg for msg in socket.sent if msg["type"] == "JOB_CANCEL"]
    assert [(msg["task_id"], msg["job_id"]) for msg in cancels] == [(card["id"], str(job_id))]


def test_a_v14_runner_never_adopts_a_lost_job_even_if_it_lists_it(client: TestClient) -> None:
    project = make_project(client)
    owner = get_user().id
    runner_id = uuid.uuid4()
    card, job_id = _running_card(client, project, owner)
    lost = _connection(owner, project, runner_id=runner_id)
    _lose(client, lost, job_id, card)

    # A v14 session has no claim handshake: listing the job cannot bring it back to its active jobs.
    old = _connection(owner, project, runner_id=runner_id, protocol_version=14, claimed_jobs=[job_id])
    assert run_in_app(client, lambda _session: orchestrator.adopt_jobs(old)) == 0
    assert job_id not in old.active_jobs

    # Nor can a live v14 session rescue the job when the grace ends: it is failed as normal.
    assert run_in_app(client, lambda _session: orchestrator.connections.add_runner(old)) is None
    assert run_in_app(client, lambda _session: orchestrator.expire_lost_jobs(runner_id)) == 1
    assert _status(card) == CardStatus.RUNNER_DISCONNECTED


def test_a_late_runner_lost_does_not_fail_a_job_adopted_by_the_live_reconnect(client: TestClient) -> None:
    project = make_project(client)
    owner = get_user().id
    runner_id = uuid.uuid4()
    card, job_id = _running_card(client, project, owner, runner_id=runner_id, protocol_version=15)
    agent = make_agent(client, project["id"], name="Dev", skills=[])
    add_card_run(card, 0, agent["id"], "running", job_id=job_id)
    # The old session lost the connection; its handler is still pending when the machine registers again.
    old = _connection(owner, project, runner_id=runner_id)
    old.active_jobs[job_id] = ActiveJob(
        JobKind.CARD, uuid.UUID(card["id"]), project_id=uuid.UUID(card["project_id"])
    )
    new = _connection(owner, project, runner_id=runner_id, claimed_jobs=[job_id])
    assert run_in_app(client, lambda _session: orchestrator.connections.add_runner(new)) is None
    assert run_in_app(client, lambda _session: orchestrator.adopt_jobs(new)) == 1

    run_in_app(client, lambda _session: orchestrator.on_runner_lost(old))

    assert job_id in new.active_jobs
    assert job_id not in orchestrator._lost_jobs
    assert _status(card) == CardStatus.RUNNING
    assert run_in_app(client, lambda _session: orchestrator.expire_lost_jobs(runner_id)) == 0
    assert _status(card) == CardStatus.RUNNING


def test_expiring_a_lost_job_already_adopted_by_the_live_session_keeps_the_card(client: TestClient) -> None:
    project = make_project(client)
    owner = get_user().id
    runner_id = uuid.uuid4()
    card, job_id = _running_card(client, project, owner, runner_id=runner_id, protocol_version=15)
    get_settings().runner_reconnect_grace_seconds = 0.05
    old = _connection(owner, project, runner_id=runner_id)
    _lose(client, old, job_id, card)
    # The live session already owns the job (a reconnect racing the expiry), even if not yet active.
    new = _connection(owner, project, runner_id=runner_id, claimed_jobs=[job_id])
    new.active_jobs[job_id] = ActiveJob(
        JobKind.CARD, uuid.UUID(card["id"]), project_id=uuid.UUID(card["project_id"])
    )
    # Register the live session while the grace is still open so a heartbeat tick expiring the record
    # after the deadline also finds the live claimer; the manual expiry below covers whichever caller
    # (the monitor or this test) reaches the record first (R15).
    assert run_in_app(client, lambda _session: orchestrator.connections.add_runner(new)) is None
    time.sleep(0.1)

    run_in_app(client, lambda _session: orchestrator.expire_lost_jobs(runner_id))

    assert job_id in new.active_jobs
    assert _status(card) == CardStatus.RUNNING


def test_fallback_adoption_rejects_a_job_of_another_runner_owner_or_unserved_project(client: TestClient) -> None:
    project = make_project(client)
    owner = get_user().id
    runner_id = uuid.uuid4()
    card, job_id = _running_card(client, project, owner, runner_id=runner_id, protocol_version=15)
    agent = make_agent(client, project["id"], name="Dev", skills=[])
    add_card_run(card, 0, agent["id"], "running", job_id=job_id)
    other_project = make_project(client, name="Other", repo_url="https://github.com/acme/other")

    cases = [
        _connection(owner, project, runner_id=uuid.uuid4(), claimed_jobs=[job_id]),
        _connection(uuid.uuid4(), project, runner_id=runner_id, claimed_jobs=[job_id]),
        _connection(owner, project, runner_id=runner_id, claimed_jobs=[job_id]),
    ]
    cases[2].projects = frozenset({uuid.UUID(other_project["id"])})
    for conn in cases:
        socket = _NullSocket()
        conn.socket = socket  # type: ignore[assignment]
        assert run_in_app(client, lambda _session: orchestrator.adopt_jobs(conn)) == 0
        assert job_id not in conn.active_jobs
        cancels = [msg for msg in socket.sent if msg["type"] == "JOB_CANCEL"]
        assert [(msg["task_id"], msg["job_id"]) for msg in cancels] == [(card["id"], str(job_id))]
    assert _status(card) == CardStatus.RUNNING


# ---------- real /ws/runners integration ----------


def _wait_for(check: Callable[[], bool], timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(0.05)
    raise AssertionError("condition not met in time")


def _setup_board(client: TestClient) -> tuple[dict[str, Any], dict[str, Any]]:
    project = make_project(client)
    put_inline_pipeline(client, project["id"], columns={"doing": {"agents": [AGENT]}})
    epic = client.post(f"/api/v1/projects/{project['id']}/epics", json={"title": "D"}).json()
    card = client.post(f"/api/v1/epics/{epic['id']}/cards", json={"title": "Setup auth"}).json()
    return project, card


def _register_ws(
    ws: Any,
    token: str,
    *,
    name: str = "dev-laptop",
    protocol_version: int = RUNNER_PROTOCOL_VERSION,
    session_id: str | None = None,
    active_jobs: list[uuid.UUID] | None = None,
) -> dict[str, Any]:
    ws.send_json(
        {
            "type": "RUNNER_REGISTER",
            "token": token,
            "runner_name": name,
            "system_info": {"os": "darwin", "root_dir": "/home/dev/code"},
            "repos": RUNNER_REPOS.get(token, []),
            "protocol_version": protocol_version,
            "session_id": session_id,
            "active_jobs": [str(job_id) for job_id in active_jobs or []],
        }
    )
    reply = ws.receive_json()
    assert reply["type"] == "RUNNER_REGISTERED", reply
    assert ws.receive_json()["type"] == "WORKTREE_SYNC"
    return reply


def _connect_and_dispatch(client: TestClient, project: dict[str, Any], card: dict[str, Any]) -> uuid.UUID:
    token = project["runner_token"]
    with client.websocket_connect("/ws/runners") as runner:
        _register_ws(runner, token, session_id="session-1")
        assert client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"}).status_code == 200
        dispatch = runner.receive_json()
        assert dispatch["type"] == "JOB_DISPATCH"
        job_id = uuid.UUID(dispatch["job_id"])
    _wait_for(lambda: job_id in orchestrator._lost_jobs)
    return job_id


def test_a_v15_reconnection_over_the_websocket_reclaims_the_job(client: TestClient) -> None:
    project, card = _setup_board(client)
    token = project["runner_token"]
    job_id = _connect_and_dispatch(client, project, card)
    assert _status(card) == CardStatus.RUNNING

    with client.websocket_connect("/ws/runners") as runner:
        reply = _register_ws(runner, token, session_id="session-2", active_jobs=[job_id])
        conn = manager.get_runner(uuid.UUID(reply["runner_id"]))
        assert conn is not None
        assert conn.active_jobs[job_id].task_id == uuid.UUID(card["id"])
        assert job_id not in orchestrator._lost_jobs
        assert _status(card) == CardStatus.RUNNING


def test_a_v15_reconnection_without_the_job_over_the_websocket_fails_the_card(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "runner_auto_resume_max_attempts", 0)
    project, card = _setup_board(client)
    token = project["runner_token"]
    job_id = _connect_and_dispatch(client, project, card)

    with client.websocket_connect("/ws/runners") as runner:
        reply = _register_ws(runner, token, session_id="session-2")
        conn = manager.get_runner(uuid.UUID(reply["runner_id"]))
        assert conn is not None and conn.active_jobs == {}
        # The machine came back and did not claim the job: expire_lost_jobs runs before on_runner_online.
        assert _status(card) == CardStatus.RUNNER_DISCONNECTED
        assert job_id not in orchestrator._lost_jobs


def test_expire_runs_before_auto_resume_on_a_v15_reconnection_over_the_websocket(client: TestClient) -> None:
    project, card = _setup_board(client)
    token = project["runner_token"]
    old_job = _connect_and_dispatch(client, project, card)

    with client.websocket_connect("/ws/runners") as runner:
        _register_ws(runner, token, session_id="session-2")
        # Expire marks the card runner_disconnected first; on_runner_online then requeues and dispatches it.
        dispatch = runner.receive_json()
        assert dispatch["type"] == "JOB_DISPATCH"
        assert dispatch["task_id"] == card["id"]
        assert uuid.UUID(dispatch["job_id"]) != old_job
        assert _status(card) == CardStatus.RUNNING


def test_a_new_v15_session_replaces_the_live_one_and_keeps_the_job(client: TestClient) -> None:
    project, card = _setup_board(client)
    token = project["runner_token"]
    with client.websocket_connect("/ws/runners") as old:
        old_reply = _register_ws(old, token, session_id="old")
        old_conn = manager.get_runner(uuid.UUID(old_reply["runner_id"]))
        assert old_conn is not None
        assert client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"}).status_code == 200
        job_id = uuid.UUID(old.receive_json()["job_id"])
        assert job_id in old_conn.active_jobs

        with client.websocket_connect("/ws/runners") as new:
            new_reply = _register_ws(new, token, session_id="new", active_jobs=[job_id])
            with pytest.raises(WebSocketDisconnect) as closed:
                old.receive_json()
            assert closed.value.code == 1001
            conn = manager.get_runner(uuid.UUID(new_reply["runner_id"]))
            assert conn is not None
            assert conn.session_id == "new"
            assert job_id in conn.active_jobs
            assert job_id not in old_conn.active_jobs
            assert _status(card) == CardStatus.RUNNING
            assert orchestrator._lost_jobs == {}


def test_a_runner_below_the_minimum_cannot_claim_jobs_over_the_websocket(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "runner_auto_resume_max_attempts", 0)
    project, card = _setup_board(client)
    token = project["runner_token"]
    job_id = _connect_and_dispatch(client, project, card)

    with client.websocket_connect("/ws/runners") as old:
        old.send_json(
            {
                "type": "RUNNER_REGISTER",
                "token": token,
                "runner_name": "dev-laptop",
                "protocol_version": MIN_RUNNER_PROTOCOL_VERSION - 1,
                "session_id": "old",
                "active_jobs": [str(job_id)],
            }
        )
        assert old.receive_json()["type"] == "ERROR"
        with pytest.raises(WebSocketDisconnect) as closed:
            old.receive_json()
        assert closed.value.code == 4426
    # The refused registration claimed nothing: the job stays in the grace window, neither resumed nor failed.
    assert _status(card) == CardStatus.RUNNING


def test_a_job_cancelled_during_the_grace_is_cancelled_after_registration(client: TestClient) -> None:
    project, card = _setup_board(client)
    token = project["runner_token"]
    job_id = _connect_and_dispatch(client, project, card)
    response = client.post(f"/api/v1/cards/{card['id']}/cancel")
    assert response.status_code == 200, response.text
    assert _status(card) == CardStatus.CANCELLED

    with client.websocket_connect("/ws/runners") as runner:
        # The runner still lists the cancelled job as active when it reconnects inside/after the grace.
        runner.send_json(
            {
                "type": "RUNNER_REGISTER",
                "token": token,
                "runner_name": "dev-laptop",
                "system_info": {"os": "darwin", "root_dir": "/home/dev/code"},
                "repos": RUNNER_REPOS.get(token, []),
                "protocol_version": RUNNER_PROTOCOL_VERSION,
                "session_id": "session-2",
                "active_jobs": [str(job_id)],
            }
        )
        reply = runner.receive_json()
        assert reply["type"] == "RUNNER_REGISTERED", reply
        received: list[dict[str, Any]] = []
        for _ in range(3):
            message = runner.receive_json()
            received.append(message)
            if message["type"] == "WORKTREE_SYNC":
                break
        cancels = [message for message in received if message["type"] == "JOB_CANCEL"]
        assert [(message["task_id"], message["job_id"]) for message in cancels] == [
            (card["id"], str(job_id))
        ]


def test_a_fallback_running_through_a_short_disconnect_finishes_in_the_same_job(client: TestClient) -> None:
    """Epic f80aaa16, D4: the runner keeps running the fallback while the socket is down; the reclaimed job
    reports it and the card goes on as after any successful step."""
    project = make_project(client)
    model = client.post(
        "/api/v1/models", json={"title": "Gemini 4 Neon", "identifier": "gemini-4-neon", "harness": "agy"}
    ).json()
    dev = make_agent(client, project["id"], name="Dev", fallback_model_id=model["id"])
    set_column_pipelines(client, project["id"], {"doing": ([{"agent_id": dev["id"]}], False)})
    epic = client.post(f"/api/v1/projects/{project['id']}/epics", json={"title": "D"}).json()
    card = client.post(f"/api/v1/epics/{epic['id']}/cards", json={"title": "Setup auth"}).json()
    token = project["runner_token"]
    job_id = _connect_and_dispatch(client, project, card)

    with client.websocket_connect("/ws/runners") as runner:
        _register_ws(runner, token, session_id="session-2", active_jobs=[job_id])
        runner.send_json(
            {
                "type": "AGENT_RUN_FINISHED",
                "job_id": str(job_id),
                "step_index": 0,
                "status": "success",
                "output": "done by the fallback",
                "fallback": {"status": "success", "model": "gemini-4-neon", "title": "Gemini 4 Neon", "harness": "agy"},
                "primary_attempt": {
                    "model": None,
                    "harness": "claude",
                    "error": "Agent 'Dev' exited with code 1",
                    "reason_code": "quota_or_rate_limit",
                },
            }
        )
        runner.send_json({"type": "JOB_FINISHED", "task_id": card["id"], "job_id": str(job_id), "status": "success"})
        sync_runner(runner)

    [run] = client.get(f"/api/v1/cards/{card['id']}/runs").json()
    assert (run["status"], run["output"], run["error"]) == ("success", "done by the fallback", None)

    async def info(session: Any) -> Any:
        found = await session.scalars(select(AgentRun).where(AgentRun.job_id == job_id))
        return [(r.fallback_info or {}).get("status") for r in found]

    assert run_db(info) == ["success"]
    assert _status(card) == CardStatus.READY_FOR_REVIEW
