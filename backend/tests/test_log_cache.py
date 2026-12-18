"""Live-only logs of epic and discover jobs (issue #203, review of PR #359).

The epic and discover branches must drop frames of jobs the runner session no longer has in flight, and
must not open a database session per frame: the project of an epic and the (project, turn) of a discover
job are cached until the job finishes, is cancelled or the runner is lost.
"""

import time
import traceback
import uuid
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db
from app.models import Epic
from app.services.orchestrator import orchestrator
from tests.conftest import (
    get_user,
    make_idea,
    make_project,
    run_in_app,
    runner_online,
    running_card,
    sync_runner,
)
from tests.test_websocket_protocol import receive_until


def queue_epic_job(client: TestClient, epic: dict[str, Any], action: str = "update_adrs") -> None:
    """Records the epic's pending job and dispatches it, as the approval route would."""
    requester = get_user().id

    async def work(session: AsyncSession) -> None:
        row = await session.get(Epic, uuid.UUID(epic["id"]))
        assert row is not None
        row.job_action = action
        row.requested_by_id = requester
        await session.commit()
        await orchestrator.dispatch_epic_job(session, row)

    run_in_app(client, work)


def count_sessions(monkeypatch: Any, function: str) -> dict[str, int]:
    """Counts `db.session()` calls made by `function` (background tasks also open sessions)."""
    calls = {"count": 0}
    real = db.session

    def counting() -> Any:
        if any(frame.name == function for frame in traceback.extract_stack()):
            calls["count"] += 1
        return real()

    monkeypatch.setattr(db, "session", counting)
    return calls


def wait_until(predicate: Any, timeout: float = 3.0) -> bool:
    """Waits for the app loop (another thread) to apply the disconnect."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def epic_log(epic_id: str, job_id: str, chunk: str) -> dict[str, Any]:
    return {"type": "LOG_STREAM", "epic_id": epic_id, "job_id": job_id, "stream": "stdout", "chunk": chunk}


def test_epic_logs_are_cached_and_inactive_jobs_are_dropped(
    client: TestClient, monkeypatch: Any
) -> None:
    project = make_project(client)
    epic = client.post(f"/api/v1/projects/{project['id']}/epics", json={"title": "Delivery"}).json()
    epic_id = uuid.UUID(epic["id"])
    with (
        client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser,
        runner_online(client, project) as runner,
    ):
        queue_epic_job(client, epic)
        dispatch = runner.receive_json()
        assert dispatch["type"] == "EPIC_DISPATCH"
        job_id = dispatch["job_id"]

        calls = count_sessions(monkeypatch, "handle_log")
        runner.send_json(epic_log(epic["id"], job_id, "first\n"))
        assert receive_until(browser, lambda m: m["type"] == "EPIC_LOG")["chunk"] == "first\n"
        assert calls["count"] == 1, "the first frame resolves the epic's project once"
        assert orchestrator._epic_projects[epic_id] == uuid.UUID(project["id"])

        calls["count"] = 0
        runner.send_json(epic_log(epic["id"], job_id, "second\n"))
        assert receive_until(browser, lambda m: m["type"] == "EPIC_LOG")["chunk"] == "second\n"
        assert calls["count"] == 0, "a cached epic log must not touch the database"

        # A frame of a job this session does not run is dropped before any lookup; the next valid frame
        # still reaches the browser, so the stale one cannot have been broadcast.
        calls["count"] = 0
        runner.send_json(epic_log(epic["id"], str(uuid.uuid4()), "stale\n"))
        runner.send_json(epic_log(epic["id"], job_id, "third\n"))
        assert receive_until(browser, lambda m: m["type"] == "EPIC_LOG")["chunk"] == "third\n"
        assert calls["count"] == 0
    # The lost runner invalidates what its job had cached.
    assert wait_until(lambda: epic_id not in orchestrator._epic_projects)
    assert wait_until(lambda: uuid.UUID(job_id) not in orchestrator._epic_jobs)


def test_epic_finish_clears_the_log_cache(client: TestClient, monkeypatch: Any) -> None:
    project = make_project(client)
    epic = client.post(f"/api/v1/projects/{project['id']}/epics", json={"title": "Delivery"}).json()
    epic_id = uuid.UUID(epic["id"])
    with (
        client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser,
        runner_online(client, project) as runner,
    ):
        queue_epic_job(client, epic)
        dispatch = runner.receive_json()
        job_id = dispatch["job_id"]
        calls = count_sessions(monkeypatch, "handle_log")
        runner.send_json(epic_log(epic["id"], job_id, "line\n"))
        receive_until(browser, lambda m: m["type"] == "EPIC_LOG")
        assert calls["count"] == 1

        runner.send_json(
            {
                "type": "EPIC_FINISHED",
                "epic_id": epic["id"],
                "job_id": job_id,
                "action": "update_adrs",
                "status": "failed",
                "error": "boom",
            }
        )
        runner.send_json({"type": "HEARTBEAT"})
        assert runner.receive_json() == {"type": "HEARTBEAT_ACK"}

    assert epic_id not in orchestrator._epic_projects
    assert uuid.UUID(job_id) not in orchestrator._epic_jobs


def test_discover_logs_are_cached_and_inactive_jobs_are_dropped(
    client: TestClient, monkeypatch: Any
) -> None:
    project = make_project(client)
    with (
        client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser,
        runner_online(client, project) as runner,
    ):
        idea = make_idea(client, project["id"])
        dispatch = runner.receive_json()
        assert dispatch["type"] == "DISCOVER_DISPATCH"
        job_id = dispatch["job_id"]

        def discover_log(chunk: str, job: str = job_id) -> dict[str, Any]:
            return {"type": "LOG_STREAM", "idea_id": idea["id"], "job_id": job, "stream": "stdout", "chunk": chunk}

        calls = count_sessions(monkeypatch, "_relay_discover_log")
        runner.send_json(discover_log("first\n"))
        assert receive_until(browser, lambda m: m["type"] == "DISCOVER_LOG")["chunk"] == "first\n"
        assert calls["count"] == 1, "the first frame resolves the idea and the turn once"
        assert orchestrator._discover_logs[uuid.UUID(job_id)].turn_id == uuid.UUID(dispatch["turn_id"])

        calls["count"] = 0
        runner.send_json(discover_log("second\n"))
        assert receive_until(browser, lambda m: m["type"] == "DISCOVER_LOG")["chunk"] == "second\n"
        assert calls["count"] == 0, "a cached discover log must not touch the database"

        calls["count"] = 0
        runner.send_json(discover_log("stale\n", job=str(uuid.uuid4())))
        runner.send_json(discover_log("third\n"))
        assert receive_until(browser, lambda m: m["type"] == "DISCOVER_LOG")["chunk"] == "third\n"
        assert calls["count"] == 0
    # The lost runner invalidates the discover cache of its turn.
    assert wait_until(lambda: uuid.UUID(job_id) not in orchestrator._discover_logs)


def test_cancel_discover_job_clears_the_log_cache(client: TestClient, monkeypatch: Any) -> None:
    project = make_project(client)
    with (
        client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser,
        runner_online(client, project) as runner,
    ):
        idea = make_idea(client, project["id"])
        dispatch = runner.receive_json()
        job_id = uuid.UUID(dispatch["job_id"])
        calls = count_sessions(monkeypatch, "_relay_discover_log")
        runner.send_json(
            {"type": "LOG_STREAM", "idea_id": idea["id"], "job_id": dispatch["job_id"], "chunk": "line\n"}
        )
        receive_until(browser, lambda m: m["type"] == "DISCOVER_LOG")
        assert job_id in orchestrator._discover_logs
        assert calls["count"] == 1

        response = client.post(f"/api/v1/ideas/{idea['id']}/turns/{dispatch['turn_id']}/cancel")
        assert response.status_code == 200, response.text

    assert job_id not in orchestrator._discover_logs


def test_cancelled_discover_still_relays_its_final_buffered_logs(client: TestClient) -> None:
    """The runner flushes its buffer after JOB_CANCEL: those frames must still reach the browser (R2)."""
    project = make_project(client)
    with (
        client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser,
        runner_online(client, project) as runner,
    ):
        idea = make_idea(client, project["id"])
        dispatch = runner.receive_json()
        assert dispatch["type"] == "DISCOVER_DISPATCH"
        response = client.post(f"/api/v1/ideas/{idea['id']}/turns/{dispatch['turn_id']}/cancel")
        assert response.status_code == 200, response.text
        received = sync_runner(runner)
        assert any(m["type"] == "JOB_CANCEL" and m["job_id"] == dispatch["job_id"] for m in received)

        runner.send_json(
            {
                "type": "LOG_STREAM",
                "idea_id": idea["id"],
                "job_id": dispatch["job_id"],
                "stream": "stdout",
                "chunk": "final buffer\n",
            }
        )
        log = receive_until(browser, lambda m: m["type"] == "DISCOVER_LOG")
        assert log["chunk"] == "final buffer\n"
    assert wait_until(lambda: uuid.UUID(dispatch["job_id"]) not in orchestrator._cancelled_log_jobs)


def test_epic_cache_re_registers_the_job_when_the_project_is_already_cached(client: TestClient) -> None:
    """A frame that hits the epic project cache still registers its job for finish/loss invalidation (R6)."""
    project = make_project(client)
    epic = client.post(f"/api/v1/projects/{project['id']}/epics", json={"title": "Delivery"}).json()
    epic_id = uuid.UUID(epic["id"])
    with (
        client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser,
        runner_online(client, project) as runner,
    ):
        queue_epic_job(client, epic)
        dispatch = runner.receive_json()
        job_id = uuid.UUID(dispatch["job_id"])
        runner.send_json(epic_log(epic["id"], dispatch["job_id"], "first\n"))
        receive_until(browser, lambda m: m["type"] == "EPIC_LOG")
        assert orchestrator._epic_jobs[job_id] == epic_id

        # Simulate a lost reverse entry while the project cache stays: the next cached frame must restore it.
        orchestrator._epic_jobs.pop(job_id, None)
        runner.send_json(epic_log(epic["id"], dispatch["job_id"], "second\n"))
        receive_until(browser, lambda m: m["type"] == "EPIC_LOG")
        assert orchestrator._epic_projects[epic_id] == uuid.UUID(project["id"])
        assert orchestrator._epic_jobs[job_id] == epic_id

        runner.send_json(
            {
                "type": "EPIC_FINISHED",
                "epic_id": epic["id"],
                "job_id": dispatch["job_id"],
                "action": "update_adrs",
                "status": "failed",
                "error": "boom",
            }
        )
        runner.send_json({"type": "HEARTBEAT"})
        assert runner.receive_json() == {"type": "HEARTBEAT_ACK"}
    assert epic_id not in orchestrator._epic_projects
    assert job_id not in orchestrator._epic_jobs


def test_legacy_epic_log_without_job_id_is_cached_and_cleared_on_runner_loss(
    client: TestClient, monkeypatch: Any
) -> None:
    """A legacy epic frame has no job_id to reverse-lookup; runner loss still clears its cached project (R6)."""
    project = make_project(client)
    epic = client.post(f"/api/v1/projects/{project['id']}/epics", json={"title": "Delivery"}).json()
    epic_id = uuid.UUID(epic["id"])
    with (
        client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser,
        runner_online(client, project) as runner,
    ):
        calls = count_sessions(monkeypatch, "handle_log")
        runner.send_json({"type": "LOG_STREAM", "epic_id": epic["id"], "stream": "stdout", "chunk": "legacy\n"})
        assert receive_until(browser, lambda m: m["type"] == "EPIC_LOG")["chunk"] == "legacy\n"
        assert calls["count"] == 1
        assert orchestrator._epic_projects[epic_id] == uuid.UUID(project["id"])

        calls["count"] = 0
        runner.send_json({"type": "LOG_STREAM", "epic_id": epic["id"], "stream": "stdout", "chunk": "again\n"})
        assert receive_until(browser, lambda m: m["type"] == "EPIC_LOG")["chunk"] == "again\n"
        assert calls["count"] == 0, "the legacy frame's epic project is cached after the first chunk"
    assert wait_until(lambda: epic_id not in orchestrator._epic_projects)


def test_legacy_card_log_without_job_id_hits_cache_and_is_cleared_on_finish(
    client: TestClient, monkeypatch: Any
) -> None:
    """Legacy frames without job_id reuse the resolved id per card and clean seq/meta on JOB_FINISHED (R8)."""
    with running_card(client) as (_, card, runner):
        card_id = uuid.UUID(card["id"])
        job_id = uuid.UUID(runner.receive_json()["job_id"])
        calls = count_sessions(monkeypatch, "handle_log")
        runner.send_json({"type": "LOG_STREAM", "task_id": card["id"], "stream": "stdout", "chunk": "legacy one\n"})
        runner.send_json({"type": "HEARTBEAT"})
        assert runner.receive_json() == {"type": "HEARTBEAT_ACK"}
        assert calls["count"] == 1
        assert orchestrator._legacy_card_jobs[card_id] == job_id
        assert job_id in orchestrator._log_meta and orchestrator._log_seq[job_id] == 1

        calls["count"] = 0
        runner.send_json({"type": "LOG_STREAM", "task_id": card["id"], "stream": "stdout", "chunk": "legacy two\n"})
        runner.send_json({"type": "HEARTBEAT"})
        assert runner.receive_json() == {"type": "HEARTBEAT_ACK"}
        assert calls["count"] == 0, "a legacy frame must reuse the cached metadata and resolved job id"
        assert orchestrator._log_seq[job_id] == 2

        runner.send_json({"type": "JOB_FINISHED", "task_id": card["id"], "status": "success"})
        runner.send_json({"type": "HEARTBEAT"})
        assert runner.receive_json() == {"type": "HEARTBEAT_ACK"}
        assert card_id not in orchestrator._legacy_card_jobs
        assert job_id not in orchestrator._log_meta and job_id not in orchestrator._log_seq

    logs = client.get(f"/api/v1/cards/{card['id']}/logs").json()
    assert [entry["chunk"] for entry in logs] == ["legacy one\n", "legacy two\n"]
    assert {entry["job_id"] for entry in logs} == {str(job_id)}


def test_stale_job_finished_keeps_the_active_jobs_log_cache(client: TestClient) -> None:
    """Cleaning the cache of a stale job must not reset the sequence of the active job of the same card."""
    with running_card(client) as (_, card, runner):
        job_id = uuid.UUID(runner.receive_json()["job_id"])
        runner.send_json(
            {"type": "LOG_STREAM", "task_id": card["id"], "job_id": str(job_id), "stream": "stdout", "chunk": "before\n"}
        )
        runner.send_json({"type": "HEARTBEAT"})
        assert runner.receive_json() == {"type": "HEARTBEAT_ACK"}
        assert orchestrator._log_seq[job_id] == 1

        runner.send_json(
            {
                "type": "JOB_FINISHED",
                "task_id": card["id"],
                "job_id": str(uuid.uuid4()),
                "status": "failed",
                "error": "stale",
            }
        )
        runner.send_json({"type": "HEARTBEAT"})
        assert runner.receive_json() == {"type": "HEARTBEAT_ACK"}
        assert job_id in orchestrator._log_meta and orchestrator._log_seq[job_id] == 1

        runner.send_json(
            {"type": "LOG_STREAM", "task_id": card["id"], "job_id": str(job_id), "stream": "stdout", "chunk": "after\n"}
        )
        runner.send_json({"type": "JOB_FINISHED", "task_id": card["id"], "job_id": str(job_id), "status": "success"})
        runner.send_json({"type": "HEARTBEAT"})
        assert runner.receive_json() == {"type": "HEARTBEAT_ACK"}
        assert job_id not in orchestrator._log_meta and job_id not in orchestrator._log_seq

    logs = client.get(f"/api/v1/cards/{card['id']}/logs").json()
    assert [entry["chunk"] for entry in logs] == ["before\n", "after\n"]
    assert [entry["seq"] for entry in logs] == [1, 2]
