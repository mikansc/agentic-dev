"""Batched log persistence (issue #203): batching, ordering, backpressure and the flush barriers.

The unit tests drive `LogWriter` with an in-memory session factory; the integration tests go through
the runner WebSocket, where LOG_STREAM used to commit one row per frame and starve the receive loop.
"""

import contextlib
import uuid
from collections.abc import Iterator
from typing import Any

from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession

from app.models import AgentRunLog
from app.models.enums import LogStream
from app.services.log_writer import LogWriter, PendingLog
from tests.conftest import AGENT, make_project, put_inline_pipeline, register_runner


def pending(seq: int, chunk: str = "x") -> PendingLog:
    return PendingLog(
        card_id=uuid.uuid4(),
        job_id=uuid.uuid4(),
        board_id=uuid.uuid4(),
        column="doing",
        seq=seq,
        stream=LogStream.STDOUT,
        chunk=chunk,
    )


class _Store:
    """Stands in for `db.session`: records each committed batch."""

    def __init__(self) -> None:
        self.rows: list[AgentRunLog] = []
        self.batches: list[list[AgentRunLog]] = []
        self.fail_next = False
        self.commits = 0

    def __call__(self) -> "_Session":
        return _Session(self)


class _Session:
    def __init__(self, store: _Store) -> None:
        self._store = store
        self._rows: list[AgentRunLog] = []

    async def __aenter__(self) -> "_Session":
        return self

    async def __aexit__(self, *_: object) -> bool:
        return False

    def add_all(self, rows: list[AgentRunLog]) -> None:
        self._rows.extend(rows)

    async def commit(self) -> None:
        if self._store.fail_next:
            self._store.fail_next = False
            raise RuntimeError("database unavailable")
        self._store.commits += 1
        self._store.batches.append(list(self._rows))
        self._store.rows.extend(self._rows)


async def test_writer_commits_a_whole_batch_and_keeps_the_order() -> None:
    store = _Store()
    writer = LogWriter(session_factory=store, batch_interval=0.01)
    writer.start()
    try:
        for seq in range(1, 6):
            assert writer.enqueue(pending(seq))
        await writer.flush()
        assert [row.seq for row in store.rows] == [1, 2, 3, 4, 5]
        # The five chunks shared one INSERT/commit instead of one round trip each (D14).
        assert store.commits == 1
        assert writer.written == 5
    finally:
        await writer.stop()


async def test_batch_size_flushes_without_waiting_for_the_interval() -> None:
    store = _Store()
    writer = LogWriter(session_factory=store, batch_interval=60, batch_size=2)
    writer.start()
    try:
        for seq in range(1, 4):
            writer.enqueue(pending(seq))
        await writer.flush()
        assert [len(batch) for batch in store.batches] == [2, 1]
    finally:
        await writer.stop()


async def test_flush_waits_for_the_pending_rows() -> None:
    """Control events use `flush()` as a barrier: after it returns the rows are committed."""

    store = _Store()
    writer = LogWriter(session_factory=store, batch_interval=60)
    writer.start()
    try:
        writer.enqueue(pending(1, "before finished"))
        assert store.rows == []
        await writer.flush()
        assert [row.chunk for row in store.rows] == ["before finished"]
    finally:
        await writer.stop()


async def test_full_queue_drops_chunks_instead_of_blocking() -> None:
    """A full queue must never stall the WebSocket receiver: the chunk is dropped and counted (D14)."""
    store = _Store()
    writer = LogWriter(session_factory=store, queue_max=2)
    assert writer.enqueue(pending(1))
    assert writer.enqueue(pending(2))
    assert writer.enqueue(pending(3)) is False
    assert writer.dropped == 1
    # Without a worker the flush path drains what was accepted; the overflow chunk is gone.
    await writer.flush()
    assert [row.seq for row in store.rows] == [1, 2]


async def test_a_failed_batch_does_not_stop_the_writer() -> None:
    store = _Store()
    store.fail_next = True
    writer = LogWriter(session_factory=store, batch_interval=60)
    writer.start()
    try:
        writer.enqueue(pending(1, "lost"))
        await writer.flush()
        assert writer.failed_batches == 1 and writer.written == 0
        writer.enqueue(pending(2, "kept"))
        await writer.flush()
        assert [row.chunk for row in store.rows] == ["kept"]
        assert writer.written == 1
    finally:
        await writer.stop()


# ---------- through the runner WebSocket ----------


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


def test_burst_of_logs_is_persisted_in_order_before_job_finished(client: TestClient) -> None:
    """300 frames, then JOB_FINISHED: every chunk is committed, in order, before the finish is handled."""
    with running_card(client) as (_, card, runner):
        job_id = runner.receive_json()["job_id"]
        for index in range(300):
            runner.send_json(
                {
                    "type": "LOG_STREAM",
                    "task_id": card["id"],
                    "job_id": job_id,
                    "stream": "stdout",
                    "chunk": f"line {index}\n",
                }
            )
        runner.send_json({"type": "JOB_FINISHED", "task_id": card["id"], "job_id": job_id, "status": "success"})
        # The ACK proves the receiver got past JOB_FINISHED, whose handler waited for the log flush.
        runner.send_json({"type": "HEARTBEAT"})
        assert runner.receive_json() == {"type": "HEARTBEAT_ACK"}

    logs = client.get(f"/api/v1/cards/{card['id']}/logs").json()
    assert [entry["chunk"] for entry in logs] == [f"line {index}\n" for index in range(300)]
    # Sequence is per job and survives the batching: no gaps and no reordering (D16).
    assert [entry["seq"] for entry in logs] == list(range(1, 301))
