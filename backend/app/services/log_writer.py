"""Batched persistence of card runner logs (issue #203).

The WebSocket receive loop must never wait for the database: a job under `agy` produces hundreds of
LOG_STREAM frames per second, and one round trip per frame blocked HEARTBEAT and the job's final events.
`Orchestrator.handle_log` only resolves the card's metadata (cached per job), broadcasts the live event and
enqueues the row here; a single worker drains the queue in batches.

The queue is bounded. When it overflows, log chunks are dropped and counted: keeping the receiver free is
what protects HEARTBEAT / JOB_FINISHED, which is the whole point of this path (D14).
"""

import asyncio
import contextlib
import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db
from app.models import AgentRunLog
from app.models.enums import LogStream

logger = logging.getLogger(__name__)

# Flush at most this often, and at most this many rows per INSERT/commit.
BATCH_INTERVAL_SECONDS = 0.15
BATCH_SIZE = 200
# A full queue means the database is slower than the runner: drop logs instead of blocking the receiver.
QUEUE_MAX = 50_000
# Longest a control event waits for the queue to drain before going on.
FLUSH_TIMEOUT_SECONDS = 10.0

SessionFactory = Callable[[], AsyncSession]


@dataclass(frozen=True, slots=True)
class PendingLog:
    """One `agent_run_logs` row waiting for the batch writer."""

    card_id: uuid.UUID
    job_id: uuid.UUID
    board_id: uuid.UUID
    column: str
    seq: int
    stream: LogStream
    chunk: str


@dataclass(slots=True)
class _FlushRequest:
    future: asyncio.Future[None]


@dataclass(slots=True)
class _Worker:
    queue: asyncio.Queue[PendingLog | _FlushRequest]
    task: asyncio.Task[None]


class LogWriter:
    """Drains `PendingLog` entries in batches, on its own task."""

    def __init__(
        self,
        *,
        session_factory: SessionFactory | None = None,
        batch_interval: float = BATCH_INTERVAL_SECONDS,
        batch_size: int = BATCH_SIZE,
        queue_max: int = QUEUE_MAX,
        flush_timeout: float = FLUSH_TIMEOUT_SECONDS,
    ) -> None:
        self._session_factory: SessionFactory = session_factory or db.session
        self._batch_interval = batch_interval
        self._batch_size = batch_size
        self._queue_max = queue_max
        self._flush_timeout = flush_timeout
        # One worker per event loop: the app has one, but tests open a second app (a restarted server)
        # while the first is still alive, and an asyncio queue belongs to the loop that first blocks on it.
        self._workers: dict[asyncio.AbstractEventLoop, _Worker] = {}
        self._spare: asyncio.Queue[PendingLog | _FlushRequest] = asyncio.Queue(maxsize=queue_max)
        self.dropped = 0
        self.written = 0
        self.failed_batches = 0

    def start(self) -> None:
        """Starts the worker of the running loop; a second app on another loop gets its own."""
        loop = asyncio.get_running_loop()
        worker = self._workers.get(loop)
        if worker is None or worker.task.done():
            self._workers[loop] = _Worker(
                queue=asyncio.Queue(maxsize=self._queue_max),
                task=asyncio.create_task(self._run(), name="agent-log-writer"),
            )

    async def stop(self) -> None:
        """Persists what is still queued, then stops this loop's worker."""
        loop = asyncio.get_running_loop()
        worker = self._workers.pop(loop, None)
        if worker is None:
            return
        with contextlib.suppress(Exception):
            await self._flush_worker(worker)
        worker.task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await worker.task

    def _queue(self) -> asyncio.Queue[PendingLog | _FlushRequest]:
        worker = self._workers.get(asyncio.get_running_loop())
        return worker.queue if worker is not None and not worker.task.done() else self._spare

    def enqueue(self, entry: PendingLog) -> bool:
        """Never blocks: a full queue drops the chunk, counted in `dropped` (D14)."""
        try:
            self._queue().put_nowait(entry)
        except asyncio.QueueFull:
            self.dropped += 1
            if self.dropped == 1 or self.dropped % 1000 == 0:
                logger.error(
                    "Log queue full: %d chunk(s) dropped so far; heartbeats and job events keep flowing",
                    self.dropped,
                )
            return False
        return True

    async def flush(self) -> None:
        """Waits until everything enqueued before this call is committed (or the timeout expires)."""
        loop = asyncio.get_running_loop()
        worker = self._workers.get(loop)
        if worker is None or worker.task.done():
            # No worker on this loop (e.g. the orchestrator used outside the app lifespan).
            await self._drain_now(self._spare)
            return
        await self._flush_worker(worker)

    async def _flush_worker(self, worker: _Worker) -> None:
        future: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        try:
            await asyncio.wait_for(worker.queue.put(_FlushRequest(future)), timeout=self._flush_timeout)
        except TimeoutError:
            logger.warning("Log writer queue did not accept a flush request within %.0f s", self._flush_timeout)
            return
        try:
            await asyncio.wait_for(future, timeout=self._flush_timeout)
        except TimeoutError:
            logger.warning("Log writer did not confirm its flush within %.0f s", self._flush_timeout)

    async def _drain_now(self, queue: asyncio.Queue[PendingLog | _FlushRequest]) -> None:
        """Writes the queued rows synchronously, for the no-worker path."""
        batch: list[PendingLog] = []
        while True:
            try:
                item = queue.get_nowait()
            except asyncio.QueueEmpty:
                break
            if isinstance(item, PendingLog):
                batch.append(item)
        if batch:
            await self._write(batch)

    async def _run(self) -> None:
        queue = next(worker.queue for worker in self._workers.values() if worker.task is asyncio.current_task())
        batch: list[PendingLog] = []
        while True:
            if batch:
                try:
                    item: PendingLog | _FlushRequest = await asyncio.wait_for(queue.get(), self._batch_interval)
                except TimeoutError:
                    await self._write(batch)
                    batch.clear()
                    continue
            else:
                item = await queue.get()
            if isinstance(item, _FlushRequest):
                if batch:
                    await self._write(batch)
                    batch.clear()
                if not item.future.done():
                    item.future.set_result(None)
                continue
            batch.append(item)
            if len(batch) >= self._batch_size:
                await self._write(batch)
                batch.clear()

    async def _write(self, batch: list[PendingLog]) -> None:
        try:
            async with self._session_factory() as session:
                session.add_all(
                    [
                        AgentRunLog(
                            card_id=entry.card_id,
                            job_id=entry.job_id,
                            board_id=entry.board_id,
                            column=entry.column,
                            seq=entry.seq,
                            stream=entry.stream,
                            chunk=entry.chunk,
                        )
                        for entry in batch
                    ]
                )
                await session.commit()
        except Exception:  # noqa: BLE001 - one failed batch must not stop the receiver or the writer
            self.failed_batches += 1
            logger.exception("Failed to persist %d log chunk(s); dropping the batch", len(batch))
            return
        self.written += len(batch)
