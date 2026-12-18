"""Batched log persistence (issue #203): batching, ordering, backpressure and the flush barriers.

The unit tests drive `LogWriter` with an in-memory session factory; the integration tests go through
the runner WebSocket, where LOG_STREAM used to commit one row per frame and starve the receive loop.
"""

import asyncio
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.models import AgentRunLog
from app.models.enums import LogStream
from app.services.log_writer import (
    FLUSH_TIMEOUT_SECONDS,
    FlushResult,
    LogWriter,
    PendingLog,
    flush_timeout_for,
)
from tests.conftest import running_card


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
        self.failures_left = 0
        self.blocked: asyncio.Event | None = None
        self.started: asyncio.Event | None = None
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
        if self._store.started is not None:
            self._store.started.set()
        if self._store.blocked is not None:
            await self._store.blocked.wait()
        if self._store.failures_left > 0:
            self._store.failures_left -= 1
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
        result = await writer.flush()
        assert result == FlushResult(ok=True)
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
        assert (await writer.flush()).ok
        assert [row.chunk for row in store.rows] == ["before finished"]
    finally:
        await writer.stop()


async def test_a_flush_amid_a_batch_persists_everything_in_order() -> None:
    """A barrier in the middle of a batch must not lose the rows after it (mixed-batch gap)."""

    store = _Store()
    writer = LogWriter(session_factory=store, batch_interval=60)
    writer.start()
    try:
        writer.enqueue(pending(1))
        writer.enqueue(pending(2))
        barrier = asyncio.create_task(writer.flush())
        await asyncio.sleep(0)  # the flush request enters the queue before the next row
        writer.enqueue(pending(3))
        assert (await barrier).ok
        # The barrier saw the rows enqueued before it; the later row is persisted by the next flush.
        assert [row.seq for row in store.rows][:2] == [1, 2]
        assert (await writer.flush()).ok
        assert [row.seq for row in store.rows] == [1, 2, 3]
    finally:
        await writer.stop()


async def test_flush_with_an_empty_queue_returns_without_waiting() -> None:
    """A control event with no logs pending must go on at once, not wait for the deadline (D10)."""

    store = _Store()
    writer = LogWriter(session_factory=store, batch_interval=60, flush_timeout=10)
    writer.start()
    try:
        started = asyncio.get_running_loop().time()
        result = await writer.flush()
        elapsed = asyncio.get_running_loop().time() - started
        assert result.ok
        assert elapsed < 0.5, "an empty flush must not block the receive loop"
    finally:
        await writer.stop()


async def test_flush_deadline_is_single_and_short() -> None:
    """A database that never commits must not hold the barrier past its one deadline (D10)."""

    store = _Store()
    store.blocked = asyncio.Event()  # never set: the commit hangs
    writer = LogWriter(session_factory=store, batch_interval=60, flush_timeout=0.05)
    writer.start()
    try:
        writer.enqueue(pending(1))
        started = asyncio.get_running_loop().time()
        result = await writer.flush()
        elapsed = asyncio.get_running_loop().time() - started
        assert not result.ok and result.pending == 1
        assert elapsed < 0.5, "the flush must expire at its single deadline"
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


async def test_byte_budget_drops_before_the_count_limit() -> None:
    """The queue is bounded by bytes too: one huge chunk must not blow past the memory budget (D13)."""
    store = _Store()
    writer = LogWriter(session_factory=store, queue_max_bytes=10)
    assert writer.enqueue(pending(1, "x" * 11)) is False
    assert writer.dropped == 1
    assert writer.enqueue(pending(2, "x" * 10))
    await writer.flush()
    assert [row.seq for row in store.rows] == [2]


async def test_a_transient_failure_is_retried_and_committed() -> None:
    """A failure of the batch is retried with a fresh session before the barrier reports success (D11)."""

    store = _Store()
    store.failures_left = 2
    writer = LogWriter(session_factory=store, batch_interval=60, retry_backoff=0.001)
    writer.start()
    try:
        writer.enqueue(pending(1, "retried"))
        result = await writer.flush()
        assert result.ok
        assert [row.chunk for row in store.rows] == ["retried"]
        assert writer.failed_batches == 0 and writer.dropped == 0
    finally:
        await writer.stop()


async def test_a_failed_batch_does_not_stop_the_writer_and_fails_the_barrier() -> None:
    """A batch lost after every retry is counted, and the barrier no longer claims success (D11, D12)."""

    store = _Store()
    store.failures_left = 3  # every attempt of the first batch fails
    writer = LogWriter(session_factory=store, batch_interval=60, retry_backoff=0.001)
    writer.start()
    try:
        writer.enqueue(pending(1, "lost"))
        result = await writer.flush()
        assert result == FlushResult(ok=False, pending=0)
        assert writer.failed_batches == 1 and writer.dropped == 1 and writer.written == 0
        writer.enqueue(pending(2, "kept"))
        assert (await writer.flush()).ok
        assert [row.chunk for row in store.rows] == ["kept"]
        assert writer.written == 1
    finally:
        await writer.stop()


async def test_a_crashed_worker_is_replaced() -> None:
    """The worker is supervised: a crash removes it and a replacement keeps draining the queue."""

    store = _Store()
    writer = LogWriter(session_factory=store, batch_interval=0.01)
    writer.start()
    loop = asyncio.get_running_loop()
    original = writer._workers[loop]  # the test checks the supervision itself

    async def crash(_batch: list[PendingLog]) -> bool:
        raise RuntimeError("worker crashed")

    writer._write = crash
    try:
        writer.enqueue(pending(1))
        for _ in range(100):
            replacement = writer._workers.get(loop)
            if replacement is not None and replacement.task is not original.task:
                break
            await asyncio.sleep(0.01)
        assert writer._workers[loop].task is not original.task
        # The batch that was in flight when the worker crashed is accounted, and the next barrier exposes it.
        loss = await writer.flush()
        assert loss == FlushResult(ok=False, pending=0)
        assert writer.failed_batches == 1 and writer.dropped == 1
    finally:
        del writer._write
        writer.enqueue(pending(2, "kept"))
        assert (await writer.flush()).ok
        await writer.stop()
    assert [row.chunk for row in store.rows] == ["kept"]


async def test_a_cancelled_write_is_accounted_and_the_worker_is_replaced() -> None:
    """A cancellation in flight cannot erase the batch silently: it is counted and a new worker keeps it."""
    store = _Store()
    store.started = asyncio.Event()
    store.blocked = asyncio.Event()
    writer = LogWriter(session_factory=store, batch_interval=0.01)
    writer.start()
    loop = asyncio.get_running_loop()
    original = writer._workers[loop]
    try:
        writer.enqueue(pending(1))
        await asyncio.wait_for(store.started.wait(), 1)
        original.task.cancel()
        for _ in range(100):
            replacement = writer._workers.get(loop)
            if replacement is not None and replacement.task is not original.task:
                break
            await asyncio.sleep(0.01)
        assert writer._workers[loop].task is not original.task
        loss = await writer.flush()
        assert loss == FlushResult(ok=False, pending=0)
        assert writer.failed_batches == 1 and writer.dropped == 1
    finally:
        store.blocked = None
        writer.enqueue(pending(2, "kept"))
        assert (await writer.flush()).ok
        await writer.stop()
    assert [row.chunk for row in store.rows] == ["kept"]


async def test_sync_drain_slices_by_batch_size() -> None:
    """The no-worker path also respects `batch_size` instead of sending the whole queue in one INSERT."""
    store = _Store()
    writer = LogWriter(session_factory=store, batch_size=2)
    try:
        for seq in range(1, 4):
            assert writer.enqueue(pending(seq))
        result = await writer.flush()
        assert result == FlushResult(ok=True)
        assert [len(batch) for batch in store.batches] == [2, 1]
        assert [row.seq for row in store.rows] == [1, 2, 3]
    finally:
        await writer.stop()


async def test_sync_drain_preserves_rows_when_the_deadline_expires() -> None:
    """A commit stuck on the no-worker path still expires at the deadline and keeps the rows deferred."""

    store = _Store()
    store.blocked = asyncio.Event()  # never set while the first flush runs
    writer = LogWriter(session_factory=store, flush_timeout=0.05)
    try:
        writer.enqueue(pending(1, "later"))
        started = asyncio.get_running_loop().time()
        result = await writer.flush()
        elapsed = asyncio.get_running_loop().time() - started
        assert not result.ok and result.pending == 1
        assert elapsed < 0.5, "the synchronous drain must expire at the same single deadline"
        assert store.rows == []
        store.blocked = None
        result = await writer.flush()
        assert result.ok and result.pending == 0
        assert [row.chunk for row in store.rows] == ["later"]
    finally:
        await writer.stop()


async def test_flush_timeout_follows_the_heartbeat_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    """A shorter heartbeat shrinks the flush deadline instead of keeping the fixed 2 s (R4)."""
    from app.services.connection_manager import manager
    from app.services.orchestrator import Orchestrator

    settings = get_settings()
    monkeypatch.setattr(settings, "heartbeat_timeout_seconds", 5.0)
    assert flush_timeout_for(5.0) == 5.0 / 15
    assert flush_timeout_for(30.0) == FLUSH_TIMEOUT_SECONDS
    assert flush_timeout_for(1.0) < 1.0
    orch = Orchestrator(manager)
    assert orch._log_writer._flush_timeout == 5.0 / 15
    monkeypatch.setattr(settings, "heartbeat_timeout_seconds", 3.0)
    orch.start_log_writer()
    try:
        assert orch._log_writer._flush_timeout == 3.0 / 15
    finally:
        await orch.stop_log_writer()


# ---------- through the runner WebSocket ----------


def test_cancelled_card_persists_its_final_buffered_logs(client: TestClient) -> None:
    """The runner flushes its buffer after JOB_CANCEL, before JOB_FINISHED(cancelled); the backend stores it."""
    with running_card(client) as (_, card, runner):
        job_id = runner.receive_json()["job_id"]
        runner.send_json(
            {"type": "LOG_STREAM", "task_id": card["id"], "job_id": job_id, "stream": "stdout", "chunk": "before\n"}
        )
        runner.send_json({"type": "HEARTBEAT"})
        assert runner.receive_json() == {"type": "HEARTBEAT_ACK"}

        response = client.post(f"/api/v1/cards/{card['id']}/cancel")
        assert response.status_code == 200, response.text
        assert runner.receive_json() == {"type": "JOB_CANCEL", "task_id": card["id"], "job_id": job_id}

        # A job that left active_jobs on cancel still has its final coalesced buffer accepted.
        runner.send_json(
            {
                "type": "LOG_STREAM",
                "task_id": card["id"],
                "job_id": job_id,
                "stream": "stdout",
                "chunk": "final buffer\n",
            }
        )
        runner.send_json(
            {"type": "JOB_FINISHED", "task_id": card["id"], "job_id": job_id, "status": "cancelled"}
        )
        runner.send_json({"type": "HEARTBEAT"})
        assert runner.receive_json() == {"type": "HEARTBEAT_ACK"}

    logs = client.get(f"/api/v1/cards/{card['id']}/logs").json()
    assert [entry["chunk"] for entry in logs] == ["before\n", "final buffer\n"]
    assert [entry["seq"] for entry in logs] == [1, 2]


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
