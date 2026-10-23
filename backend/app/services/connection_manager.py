"""Tracks live WebSocket connections: Local Runners (/ws/runners) and browsers (/ws/clients)."""

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

from pydantic import BaseModel

logger = logging.getLogger(__name__)


class JsonSocket(Protocol):
    async def send_json(self, data: Any) -> None: ...
    async def close(self, code: int = 1000, reason: str | None = None) -> None: ...


@dataclass(eq=False)
class RunnerConnection:
    socket: JsonSocket
    runner_id: uuid.UUID
    project_id: uuid.UUID
    name: str
    last_seen: float = field(default_factory=time.monotonic)
    # Jobs dispatched to this runner and not yet finished (job_id -> task_id or None for stage jobs).
    active_jobs: dict[uuid.UUID, uuid.UUID | None] = field(default_factory=dict)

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

    def pick_runner(self, project_id: uuid.UUID) -> RunnerConnection | None:
        """Least-busy runner of the project, if any is online."""
        conns = self._runners.get(project_id)
        if not conns:
            return None
        return min(conns, key=lambda c: len(c.active_jobs))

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
