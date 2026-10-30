"""Outbound (reverse) WebSocket connection to the Cloud Control Plane, with automatic reconnection."""

import asyncio
import collections
import contextlib
import json
import logging
import platform
import random
from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse, urlunparse

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

from agentic_runner.executor import Executor

logger = logging.getLogger(__name__)

AUTH_FAILURE_CLOSE_CODE = 1008
# Version of the runner <-> cloud protocol this runner speaks (v2: catalog steps, AGENT_RUN_* events;
# v3: `previous_output` of restarted chains; v4: DISCOVER_DISPATCH / DISCOVER_FINISHED;
# v5: column handoff in JOB_DISPATCH / AGENT_RUN_FINISHED, feature 027).
PROTOCOL_VERSION = 5


class AuthenticationError(RuntimeError):
    pass


class RunnerOutdatedError(AuthenticationError):
    """The cloud requires a newer protocol: the runner must be upgraded, retrying will not help."""


def runner_endpoint(server_url: str) -> str:
    """Accepts http(s)/ws(s) base URLs and returns the /ws/runners endpoint."""
    parsed = urlparse(server_url)
    scheme = {"http": "ws", "https": "wss"}.get(parsed.scheme, parsed.scheme or "ws")
    path = parsed.path.rstrip("/")
    if not path.endswith("/ws/runners"):
        path += "/ws/runners"
    return urlunparse((scheme, parsed.netloc, path, "", parsed.query, ""))


async def system_info(executor: Executor) -> dict[str, Any]:
    from agentic_runner.tools import git

    return {
        "os": platform.system().lower(),
        "arch": platform.machine(),
        "python": platform.python_version(),
        "git_version": await git.version(executor.repo_path),
        "repo_path": str(executor.repo_path),
    }


class RunnerClient:
    def __init__(
        self,
        server_url: str,
        token: str,
        runner_name: str,
        executor_factory: Callable[["RunnerClient"], Executor],
        *,
        max_backoff: float = 30.0,
        buffer_size: int = 5000,
        on_status: Callable[[str], None] | None = None,
    ) -> None:
        self.url = runner_endpoint(server_url)
        self.token = token
        self.runner_name = runner_name
        self.max_backoff = max_backoff
        self.on_status = on_status or (lambda _: None)
        self.executor = executor_factory(self)
        self._ws: ClientConnection | None = None
        # Messages produced while offline (logs, results) are delivered after reconnecting.
        self._pending: collections.deque[dict[str, Any]] = collections.deque(maxlen=buffer_size)
        self._send_lock = asyncio.Lock()
        self.registered = asyncio.Event()

    async def send(self, message: dict[str, Any]) -> None:
        async with self._send_lock:
            ws = self._ws
            if ws is not None:
                try:
                    await ws.send(json.dumps(message))
                    return
                except ConnectionClosed:
                    pass
            self._pending.append(message)

    async def _flush_pending(self, ws: ClientConnection) -> None:
        async with self._send_lock:
            while self._pending:
                await ws.send(json.dumps(self._pending[0]))
                self._pending.popleft()

    async def run_forever(self, stop: asyncio.Event | None = None) -> None:
        stop = stop or asyncio.Event()
        attempt = 0
        try:
            while not stop.is_set():
                try:
                    await self._session(stop)
                    attempt = 0
                except AuthenticationError:
                    raise
                except (OSError, ConnectionClosed, TimeoutError) as exc:
                    logger.warning("Connection lost: %s", exc)
                if stop.is_set():
                    break
                attempt += 1
                delay = min(self.max_backoff, 0.5 * 2 ** min(attempt, 10)) * (0.8 + random.random() * 0.4)
                self.on_status(f"reconnecting in {delay:.1f}s")
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), delay)
        finally:
            await self.executor.shutdown()

    async def _session(self, stop: asyncio.Event) -> None:
        self.on_status(f"connecting to {self.url}")
        async with connect(self.url, open_timeout=10, ping_interval=20) as ws:
            await ws.send(
                json.dumps(
                    {
                        "type": "RUNNER_REGISTER",
                        "token": self.token,
                        "runner_name": self.runner_name,
                        "system_info": await system_info(self.executor),
                        "protocol_version": PROTOCOL_VERSION,
                    }
                )
            )
            try:
                reply = json.loads(await asyncio.wait_for(ws.recv(), 10))
            except ConnectionClosed as exc:
                if exc.rcvd is not None and exc.rcvd.code == AUTH_FAILURE_CLOSE_CODE:
                    raise AuthenticationError(exc.rcvd.reason or "Runner token rejected") from exc
                raise
            if reply.get("type") != "RUNNER_REGISTERED":
                detail = str(reply.get("detail", "Registration rejected"))
                if detail.startswith("Runner outdated"):
                    raise RunnerOutdatedError(detail)
                raise AuthenticationError(detail)

            if reply.get("project_id"):
                self.executor.project_id = str(reply["project_id"])
            self._ws = ws
            self.registered.set()
            self.on_status("online")
            await self._flush_pending(ws)
            heartbeat = asyncio.create_task(self._heartbeat(ws, float(reply.get("heartbeat_interval_seconds", 10))))
            stopper = asyncio.create_task(stop.wait())
            # Close promptly on shutdown instead of waiting for the next incoming frame.
            stopper.add_done_callback(lambda t: t.cancelled() or asyncio.ensure_future(ws.close()))
            try:
                async for raw in ws:
                    await self._handle(json.loads(raw))
            finally:
                self._ws = None
                self.registered.clear()
                heartbeat.cancel()
                stopper.cancel()

    async def _heartbeat(self, ws: ClientConnection, interval: float) -> None:
        with contextlib.suppress(ConnectionClosed):
            while True:
                await asyncio.sleep(interval)
                await ws.send(json.dumps({"type": "HEARTBEAT"}))

    async def _handle(self, message: dict[str, Any]) -> None:
        kind = message.get("type")
        if kind in ("JOB_DISPATCH", "STAGE_DISPATCH"):
            target = message.get("task_id") or f"{message.get('phase')} of delivery {message.get('delivery_id')}"
            self.on_status(f"job received: {target}")
            self.executor.submit(message)
        elif kind == "DISCOVER_DISPATCH":
            self.on_status(f"discover turn received: idea {message.get('idea_id')}")
            self.executor.submit(message)
        elif kind == "JOB_CANCEL":
            self.executor.cancel(message.get("job_id"))
            self.on_status(f"job cancelled: {message.get('task_id') or message.get('job_id')}")
        elif kind == "ERROR":
            logger.error("Server error: %s", message.get("detail"))
