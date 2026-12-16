"""Duplicate/reconnection protection for card logs (issue #203, D16).

The sequence key is `(job_id, seq)`: a chunk tagged with a job the current runner session does not have in
flight is a leftover from before a reconnection and must not be persisted or replayed into the stream.
"""

import contextlib
import uuid
from collections.abc import Iterator
from typing import Any

from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession

from tests.conftest import AGENT, make_project, put_inline_pipeline, register_runner


@contextlib.contextmanager
def running_card(client: TestClient) -> Iterator[tuple[dict[str, Any], dict[str, Any], WebSocketTestSession]]:
    """A card dispatched to a connected runner; the socket is closed on exit so the API reflects the flush."""
    project = make_project(client)
    put_inline_pipeline(client, project["id"], columns={"doing": {"agents": [AGENT]}})
    epic = client.post(f"/api/v1/projects/{project['id']}/epics", json={"title": "D"}).json()
    card = client.post(f"/api/v1/epics/{epic['id']}/cards", json={"title": "Setup auth"}).json()
    with client.websocket_connect("/ws/runners") as runner:
        register_runner(runner, project["runner_token"])
        client.post(f"/api/v1/cards/{card['id']}/move", json={"column": "doing"})
        yield project, card, runner


def test_log_of_a_job_not_active_on_the_runner_is_dropped(client: TestClient) -> None:
    """A chunk tagged with a job this connection does not run is not persisted (D16)."""
    with running_card(client) as (_, card, runner):
        job_id = runner.receive_json()["job_id"]
        runner.send_json(
            {"type": "LOG_STREAM", "task_id": card["id"], "job_id": job_id, "stream": "stdout", "chunk": "kept\n"}
        )
        runner.send_json(
            {
                "type": "LOG_STREAM",
                "task_id": card["id"],
                "job_id": str(uuid.uuid4()),
                "stream": "stdout",
                "chunk": "stale\n",
            }
        )
        runner.send_json({"type": "HEARTBEAT"})
        assert runner.receive_json() == {"type": "HEARTBEAT_ACK"}

    logs = client.get(f"/api/v1/cards/{card['id']}/logs").json()
    assert [entry["chunk"] for entry in logs] == ["kept\n"]


def test_late_logs_of_a_finished_job_are_ignored(client: TestClient) -> None:
    """After JOB_FINISHED the job leaves the active set: a replayed frame is dropped, not duplicated."""
    with running_card(client) as (_, card, runner):
        job_id = runner.receive_json()["job_id"]
        runner.send_json(
            {"type": "LOG_STREAM", "task_id": card["id"], "job_id": job_id, "stream": "stdout", "chunk": "before\n"}
        )
        runner.send_json({"type": "JOB_FINISHED", "task_id": card["id"], "job_id": job_id, "status": "success"})
        runner.send_json(
            {"type": "LOG_STREAM", "task_id": card["id"], "job_id": job_id, "stream": "stdout", "chunk": "late\n"}
        )
        runner.send_json({"type": "HEARTBEAT"})
        assert runner.receive_json() == {"type": "HEARTBEAT_ACK"}

    logs = client.get(f"/api/v1/cards/{card['id']}/logs").json()
    assert [entry["chunk"] for entry in logs] == ["before\n"]


def test_sequence_restarts_per_job(client: TestClient) -> None:
    """A retried job starts its own sequence: `(job_id, seq)` identifies the row without collision."""
    with running_card(client) as (_, card, runner):
        first_job = runner.receive_json()["job_id"]
        runner.send_json(
            {"type": "LOG_STREAM", "task_id": card["id"], "job_id": first_job, "stream": "stdout", "chunk": "first\n"}
        )
        runner.send_json(
            {"type": "JOB_FINISHED", "task_id": card["id"], "job_id": first_job, "status": "failed", "error": "exit 1"}
        )
        runner.send_json({"type": "HEARTBEAT"})
        assert runner.receive_json() == {"type": "HEARTBEAT_ACK"}
        assert client.post(f"/api/v1/cards/{card['id']}/retry").json()["status"] == "running"
        second_job = runner.receive_json()["job_id"]
        assert second_job != first_job
        runner.send_json(
            {"type": "LOG_STREAM", "task_id": card["id"], "job_id": second_job, "stream": "stdout", "chunk": "second\n"}
        )
        runner.send_json({"type": "HEARTBEAT"})
        assert runner.receive_json() == {"type": "HEARTBEAT_ACK"}

    logs = client.get(f"/api/v1/cards/{card['id']}/logs").json()
    # Each job has its own sequence starting at 1; the two rows do not collide (D16).
    assert sorted((entry["job_id"], entry["seq"], entry["chunk"]) for entry in logs) == sorted(
        [(first_job, 1, "first\n"), (second_job, 1, "second\n")]
    )
