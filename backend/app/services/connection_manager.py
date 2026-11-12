"""Tracks live WebSocket connections: Local Runners (/ws/runners) and browsers (/ws/clients)."""

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

from pydantic import BaseModel

from app.models.enums import JobKind

logger = logging.getLogger(__name__)


class JsonSocket(Protocol):
    async def send_json(self, data: Any) -> None: ...
    async def close(self, code: int = 1000, reason: str | None = None) -> None: ...


@dataclass(frozen=True)
class ActiveJob:
    """A job dispatched to a runner and not yet finished (feature 028, research R9)."""

    kind: JobKind
    task_id: uuid.UUID | None = None  # only for kind == card
    # Epic jobs that only talk to GitHub (finalize_pr, check_pr) run outside the limit (R7).
    takes_slot: bool = True


# Kinds that take one of the runner's slots; discover turns run outside the limit (FR-011).
SLOT_KINDS = frozenset({JobKind.CARD, JobKind.EPIC})


@dataclass(eq=False)
class RunnerConnection:
    socket: JsonSocket
    runner_id: uuid.UUID
    project_id: uuid.UUID
    name: str
    last_seen: float = field(default_factory=time.monotonic)
    # Jobs dispatched to this runner and not yet finished.
    active_jobs: dict[uuid.UUID, ActiveJob] = field(default_factory=dict)

    @property
    def slot_jobs(self) -> int:
        """Card and epic jobs in flight: what the runner's `max_parallel` limits."""
        return sum(1 for job in self.active_jobs.values() if job.kind in SLOT_KINDS and job.takes_slot)

    def touch(self) -> None:
        self.last_seen = time.monotonic()


def _payload(message: BaseModel | dict[str, Any]) -> dict[str, Any]:
    return message.model_dump(mode="json") if isinstance(message, BaseModel) else message


class ConnectionManager:
    def __init__(self) -> None:
        self._runners: dict[uuid.UUID, list[RunnerConnection]] = {}
        self._clients: dict[uuid.UUID, set[JsonSocket]] = {}
        self._lock = asyncio.Lock()

    # ---------- runners ----------

    async def add_runner(self, conn: RunnerConnection) -> None:
        async with self._lock:
            self._runners.setdefault(conn.project_id, []).append(conn)

    async def remove_runner(self, conn: RunnerConnection) -> bool:
        """Returns False when the connection was already removed (e.g. by the heartbeat monitor)."""
        async with self._lock:
            conns = self._runners.get(conn.project_id, [])
            if conn not in conns:
                return False
            conns.remove(conn)
            if not conns:
                self._runners.pop(conn.project_id, None)
            return True

    def runners_for(self, project_id: uuid.UUID) -> list[RunnerConnection]:
        return list(self._runners.get(project_id, []))

    def has_runner(self, project_id: uuid.UUID) -> bool:
        """Whether any runner of the project is online (tells "no runner" from "no free slot")."""
        return bool(self._runners.get(project_id))

    def pick_runner(self, project_id: uuid.UUID, max_parallel: int | None = None) -> RunnerConnection | None:
        """Runner of the project to dispatch to.

        Without a limit (discover turns): the least-busy runner online, counting every job.
        With `max_parallel`: among the runners with `slot_jobs < max_parallel`, the one with the fewest
        slot jobs; None when every runner is full (or none is online). Until AD-137 the orchestrator
        passes the global `DEFAULT_MAX_PARALLEL` instead of each machine's limit."""
        conns = self._runners.get(project_id)
        if not conns:
            return None
        if max_parallel is None:
            return min(conns, key=lambda c: len(c.active_jobs))
        free = [c for c in conns if c.slot_jobs < max_parallel]
        if not free:
            return None
        return min(free, key=lambda c: c.slot_jobs)

    def find_job(self, project_id: uuid.UUID, job_id: uuid.UUID) -> RunnerConnection | None:
        for conn in self._runners.get(project_id, []):
            if job_id in conn.active_jobs:
                return conn
        return None

    def stale_runners(self, timeout_seconds: float) -> list[RunnerConnection]:
        deadline = time.monotonic() - timeout_seconds
        return [c for conns in self._runners.values() for c in conns if c.last_seen < deadline]

    async def send_to_runner(self, conn: RunnerConnection, message: BaseModel | dict[str, Any]) -> bool:
        try:
            await conn.socket.send_json(_payload(message))
            return True
        except Exception:  # noqa: BLE001 - a dead socket is handled by the disconnect path
            logger.warning("Failed to send to runner %s", conn.name, exc_info=True)
            return False

    # ---------- browser clients ----------

    async def add_client(self, project_id: uuid.UUID, socket: JsonSocket) -> None:
        async with self._lock:
            self._clients.setdefault(project_id, set()).add(socket)

    async def remove_client(self, project_id: uuid.UUID, socket: JsonSocket) -> None:
        async with self._lock:
            sockets = self._clients.get(project_id)
            if sockets is not None:
                sockets.discard(socket)
                if not sockets:
                    self._clients.pop(project_id, None)

    async def broadcast(self, project_id: uuid.UUID, message: BaseModel | dict[str, Any]) -> None:
        payload = _payload(message)
        dead: list[JsonSocket] = []
        for socket in list(self._clients.get(project_id, ())):
            try:
                await socket.send_json(payload)
            except Exception:  # noqa: BLE001
                dead.append(socket)
        for socket in dead:
            await self.remove_client(project_id, socket)


manager = ConnectionManager()
