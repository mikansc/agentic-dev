"""Batched persistence of card runner logs (issue #203).

The WebSocket receive loop must never wait for the database: a job under `agy` produces hundreds of
LOG_STREAM frames per second, and one round trip per frame blocked HEARTBEAT and the job's final events.
`Orchestrator.handle_log` only resolves the card's metadata (cached per job), broadcasts the live event and
enqueues the row here; a single worker drains the queue in batches.

The queue is bounded by count and by bytes. When it overflows, log chunks are dropped and counted: keeping
the receiver free is what protects HEARTBEAT / JOB_FINISHED, which is the whole point of this path (D14).

A `flush()` is a barrier used by the control events that must see the logs stored. It has a single, short
deadline (a fraction of the heartbeat timeout) and returns a `FlushResult`: before it, a batch that could not
be committed after a few retries is dropped. The control event logs the failure and goes on; blocking the
receive loop forever for one batch would lose HEARTBEAT/JOB_FINISHED instead (D10-D12).
"""

import asyncio
import contextlib
import logging
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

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
# The same limit in bytes: 50k large chunks would go far past the memory a single runner may use (D13).
QUEUE_MAX_BYTES = 32 * 1024 * 1024
# Longest a control event waits for the queue to drain before going on: one short deadline, derived from
# `heartbeat_timeout_seconds` by `flush_timeout_for` and capped here so even the default 30 s heartbeat
# gets at most 2 s including the batch retries (D10).
FLUSH_TIMEOUT_HEARTBEAT_FRACTION = 15
FLUSH_TIMEOUT_SECONDS = 2.0
# Attempts to persist a batch before dropping it; a new session is used for each attempt (D11).
FLUSH_ATTEMPTS = 3
RETRY_BACKOFF_SECONDS = 0.05

SessionFactory = Callable[[], AsyncSession]


def flush_timeout_for(heartbeat_timeout_seconds: float) -> float:
    """Deadline of a flush barrier: 1/15 of the heartbeat timeout, capped at `FLUSH_TIMEOUT_SECONDS` (D10)."""
    if heartbeat_timeout_seconds <= 0:
        return FLUSH_TIMEOUT_SECONDS
    return min(FLUSH_TIMEOUT_SECONDS, heartbeat_timeout_seconds / FLUSH_TIMEOUT_HEARTBEAT_FRACTION)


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

    @property
    def byte_size(self) -> int:
        """Size of the chunk as stored, for the byte budget of the queue."""
        return len(self.chunk.encode("utf-8"))


@dataclass(frozen=True, slots=True)
class FlushResult:
    """Outcome of a flush barrier.

    `ok` is False when the deadline expired or when a batch was dropped after the retries: the caller must
    log it and carry on, never abort the control event. `pending` is how many accepted chunks were still not
    committed when the call returned.
    """

    ok: bool
    pending: int = 0


@dataclass(slots=True)
class _FlushRequest:
    future: asyncio.Future[FlushResult]


@dataclass(slots=True)
class _Channel:
    """The queue of one worker plus the accounting the worker needs.

    `unwritten` counts accepted chunks not yet committed or dropped: with it a barrier knows, without
    enqueueing anything, that there is nothing to wait for. `failed_since_flush` remembers a permanently
    dropped batch so the next barrier reports the loss instead of a false success (D12).
    """

    queue: asyncio.Queue[PendingLog | _FlushRequest]
    queued_bytes: int = 0
    unwritten: int = 0
    failed_since_flush: bool = False
    # Batches a synchronous drain could not persist before its deadline: still counted in `unwritten`.
    deferred: deque[PendingLog] = field(default_factory=deque)
    # Serializes writes when the synchronous drain of a dead worker and a respawned worker overlap.
    write_lock: asyncio.Lock = field(default_factory=asyncio.Lock)


@dataclass(slots=True)
class _Worker:
    channel: _Channel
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
        queue_max_bytes: int = QUEUE_MAX_BYTES,
        flush_timeout: float = FLUSH_TIMEOUT_SECONDS,
        flush_attempts: int = FLUSH_ATTEMPTS,
        retry_backoff: float = RETRY_BACKOFF_SECONDS,
    ) -> None:
        self._session_factory: SessionFactory = session_factory or db.session
        self._batch_interval = batch_interval
        self._batch_size = batch_size
        self._queue_max = queue_max
        self._queue_max_bytes = queue_max_bytes
        self._flush_timeout = flush_timeout
        self._flush_attempts = flush_attempts
        self._retry_backoff = retry_backoff
        # One worker per event loop: the app has one, but tests open a second app (a restarted server)
        # while the first is still alive, and an asyncio queue belongs to the loop that first blocks on it.
        self._workers: dict[asyncio.AbstractEventLoop, _Worker] = {}
        # Used only while the loop has no worker (the orchestrator used outside the app lifespan).
        self._spare = self._new_channel()
        self._closing: set[asyncio.AbstractEventLoop] = set()
        # Rows lost: overflow of the queue or a batch the retries could not persist (exposed for operations).
        self.dropped = 0
        self.written = 0
        self.failed_batches = 0

    def _new_channel(self) -> _Channel:
        return _Channel(queue=asyncio.Queue(maxsize=self._queue_max))

    def set_flush_timeout(self, timeout: float) -> None:
        """Updates the barrier deadline (the orchestrator derives it from the heartbeat configuration)."""
        self._flush_timeout = timeout

    def start(self) -> None:
        """Starts the worker of the running loop; a second app on another loop gets its own."""
        loop = asyncio.get_running_loop()
        worker = self._workers.get(loop)
        if worker is not None and not worker.task.done():
            return
        # A worker that died keeps the queue with the rows it had accepted: its replacement drains them.
        channel = worker.channel if worker is not None else self._new_channel()
        self._workers[loop] = self._spawn(loop, channel)

    def _spawn(self, loop: asyncio.AbstractEventLoop, channel: _Channel) -> _Worker:
        task = loop.create_task(self._run(channel), name="agent-log-writer")
        worker = _Worker(channel=channel, task=task)
        task.add_done_callback(lambda done: self._worker_done(loop, worker, done))
        return worker

    def _worker_done(
        self, loop: asyncio.AbstractEventLoop, worker: _Worker, task: asyncio.Future[None]
    ) -> None:
        """Supervises the worker: removes it, and replaces it when it crashed (never on stop)."""
        if self._workers.get(loop) is worker:
            self._workers.pop(loop, None)
        else:
            # A newer worker already replaced this one; nothing to supervise.
            return
        if task.cancelled() or loop in self._closing or loop.is_closed():
            # `stop()` removes the worker before cancelling it; a cancellation outside `stop()` is a crash too:
            # the queued rows and the loss accounting belong to the same channel, so a replacement keeps them.
            if task.cancelled() and loop not in self._closing and not loop.is_closed():
                logger.warning("Log writer worker cancelled unexpectedly; restarting it with the same queue")
                self._workers[loop] = self._spawn(loop, worker.channel)
            return
        if (exc := task.exception()) is not None:
            logger.error(
                "Log writer worker crashed; restarting it with the same queue",
                exc_info=(type(exc), exc, exc.__traceback__),
            )
        self._workers[loop] = self._spawn(loop, worker.channel)

    async def stop(self) -> None:
        """Persists what is still queued, then stops this loop's worker."""
        loop = asyncio.get_running_loop()
        worker = self._workers.pop(loop, None)
        self._closing.add(loop)
        try:
            if worker is None:
                result = await self._drain_now(self._spare)
            elif worker.task.done():
                result = await self._drain_now(worker.channel)
            else:
                result = await self._flush_worker(worker)
                worker.task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await worker.task
            if not result.ok:
                logger.error(
                    "Log writer stopped with %d chunk(s) unpersisted (failed_batches=%d, dropped=%d)",
                    result.pending,
                    self.failed_batches,
                    self.dropped,
                )
        finally:
            self._closing.discard(loop)

    def _channel(self) -> _Channel:
        """The queue of the running loop's worker, or the spare one when there is no worker."""
        worker = self._workers.get(asyncio.get_running_loop())
        return worker.channel if worker is not None else self._spare

    def enqueue(self, entry: PendingLog) -> bool:
        """Never blocks: a full queue (count or bytes) drops the chunk, counted in `dropped` (D14)."""
        channel = self._channel()
        size = entry.byte_size
        if channel.queued_bytes + size > self._queue_max_bytes:
            return self._drop("byte budget")
        try:
            channel.queue.put_nowait(entry)
        except asyncio.QueueFull:
            return self._drop("queue full")
        channel.queued_bytes += size
        channel.unwritten += 1
        return True

    def _drop(self, reason: str) -> bool:
        self.dropped += 1
        if self.dropped == 1 or self.dropped % 1000 == 0:
            logger.error(
                "Log writer dropped %d chunk(s) so far (%s); heartbeats and job events keep flowing",
                self.dropped,
                reason,
            )
        return False

    async def flush(self) -> FlushResult:
        """Waits until everything enqueued before this call is committed, within a single deadline."""
        loop = asyncio.get_running_loop()
        worker = self._workers.get(loop)
        if worker is None:
            # No worker on this loop (e.g. the orchestrator used outside the app lifespan).
            return await self._drain_now(self._spare)
        if worker.task.done():
            # The supervisor has not replaced the worker yet: persist what it accepted synchronously.
            return await self._drain_now(worker.channel)
        channel = worker.channel
        if channel.unwritten == 0 and channel.queue.empty():
            # The fast path matters: a control event with nothing to persist must not wait at all (D10).
            ok = not channel.failed_since_flush
            channel.failed_since_flush = False
            return FlushResult(ok=ok)
        return await self._flush_worker(worker)

    async def _flush_worker(self, worker: _Worker) -> FlushResult:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self._flush_timeout
        future: asyncio.Future[FlushResult] = loop.create_future()
        request = _FlushRequest(future)
        try:
            await asyncio.wait_for(
                worker.channel.queue.put(request), timeout=max(0.0, deadline - loop.time())
            )
        except TimeoutError:
            logger.error(
                "Log writer queue did not accept a flush within %.1f s; %d chunk(s) may be lost",
                self._flush_timeout,
                worker.channel.unwritten,
            )
            return FlushResult(ok=False, pending=worker.channel.unwritten)
        try:
            return await asyncio.wait_for(future, timeout=max(0.0, deadline - loop.time()))
        except TimeoutError:
            logger.error(
                "Log writer did not confirm its flush within %.1f s; %d chunk(s) still pending",
                self._flush_timeout,
                worker.channel.unwritten,
            )
            return FlushResult(ok=False, pending=worker.channel.unwritten)

    async def _drain_now(self, channel: _Channel) -> FlushResult:
        """Writes the queued rows synchronously, for the no-worker (or dead-worker) path.

        Uses the same single deadline as the worker barrier and slices by `batch_size`; rows not persisted
        before the deadline stay deferred (not lost) for the next flush or respawned worker (D10).
        """
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self._flush_timeout
        ok = not channel.failed_since_flush
        timed_out = False
        waiting: list[_FlushRequest] = []
        while True:
            batch: list[PendingLog] = []
            while channel.deferred and len(batch) < self._batch_size:
                entry = channel.deferred.popleft()
                channel.queued_bytes -= entry.byte_size
                batch.append(entry)
            while len(batch) < self._batch_size:
                try:
                    item = channel.queue.get_nowait()
                except asyncio.QueueEmpty:
                    break
                if isinstance(item, PendingLog):
                    channel.queued_bytes -= item.byte_size
                    batch.append(item)
                else:
                    waiting.append(item)
            if not batch:
                break
            remaining = deadline - loop.time()
            if remaining <= 0:
                self._defer(channel, batch)
                timed_out = True
                break
            try:
                wrote = await asyncio.wait_for(
                    self._write_channel(channel, batch, requeue_on_abort=True),
                    timeout=remaining,
                )
            except TimeoutError:
                timed_out = True
                break
            ok = wrote and ok
        channel.failed_since_flush = False
        result = FlushResult(ok=ok and not timed_out, pending=channel.unwritten)
        for request in waiting:
            if not request.future.done():
                request.future.set_result(result)
        return result

    async def _run(self, channel: _Channel) -> None:
        batch: list[PendingLog] = []
        while True:
            if not batch and channel.deferred:
                # Rows a synchronous drain deferred after its deadline go before anything new in the queue.
                while channel.deferred and len(batch) < self._batch_size:
                    entry = channel.deferred.popleft()
                    channel.queued_bytes -= entry.byte_size
                    batch.append(entry)
                if len(batch) >= self._batch_size:
                    await self._write_channel(channel, batch)
                    batch.clear()
                continue
            if batch:
                try:
                    item: PendingLog | _FlushRequest = await asyncio.wait_for(
                        channel.queue.get(), self._batch_interval
                    )
                except TimeoutError:
                    await self._write_channel(channel, batch)
                    batch.clear()
                    continue
            else:
                item = await channel.queue.get()
            if isinstance(item, PendingLog):
                channel.queued_bytes -= item.byte_size
                batch.append(item)
                if len(batch) >= self._batch_size:
                    await self._write_channel(channel, batch)
                    batch.clear()
                continue
            # A barrier: every row enqueued before the request is on disk (or dropped and reported) when
            # its future resolves. Rows enqueued after it may still be in the queue (D10).
            if batch:
                await self._write_channel(channel, batch)
                batch.clear()
            ok = not channel.failed_since_flush
            channel.failed_since_flush = False
            if not item.future.done():
                item.future.set_result(FlushResult(ok=ok, pending=channel.unwritten))

    def _defer(self, channel: _Channel, batch: list[PendingLog]) -> None:
        """Puts a batch back at the front of the deferred queue, preserving its order (D10)."""
        for entry in reversed(batch):
            channel.deferred.appendleft(entry)
            channel.queued_bytes += entry.byte_size

    async def _write_channel(
        self, channel: _Channel, batch: list[PendingLog], *, requeue_on_abort: bool = False
    ) -> bool:
        """Writes a batch, accounting the accepted rows and remembering a permanent failure.

        `requeue_on_abort` is used by the synchronous drain: a deadline/cancellation in flight puts the
        batch back as deferred instead of losing it; the worker path counts it as dropped since it has no
        safe way to return rows to its local batch.
        """
        requeued = False
        try:
            async with channel.write_lock:
                ok = await self._write(batch)
        except BaseException:
            channel.failed_since_flush = True
            if requeue_on_abort:
                self._defer(channel, batch)
                requeued = True
                logger.warning(
                    "Log writer paused while persisting %d log chunk(s); keeping them for the next flush",
                    len(batch),
                )
            else:
                # The rows already left the queue: a crash or cancellation in flight must not make them vanish
                # silently. Count them as a failed batch so the next barrier exposes the loss instead of success.
                self.failed_batches += 1
                self.dropped += len(batch)
                logger.exception(
                    "Log writer aborted while persisting %d log chunk(s); counting them as dropped",
                    len(batch),
                )
            raise
        finally:
            if not requeued:
                channel.unwritten -= len(batch)
        if not ok:
            channel.failed_since_flush = True
        return ok

    async def _write(self, batch: list[PendingLog]) -> bool:
        """Persists a batch, retrying a transient failure with a short backoff and a fresh session (D11)."""
        for attempt in range(1, self._flush_attempts + 1):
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
                if attempt < self._flush_attempts:
                    logger.warning(
                        "Failed to persist %d log chunk(s) (attempt %d/%d); retrying",
                        len(batch),
                        attempt,
                        self._flush_attempts,
                    )
                    await asyncio.sleep(self._retry_backoff * attempt)
                    continue
                self.failed_batches += 1
                self.dropped += len(batch)
                logger.exception(
                    "Failed to persist %d log chunk(s) after %d attempts; dropping the batch",
                    len(batch),
                    self._flush_attempts,
                )
                return False
            self.written += len(batch)
            return True
        return False
