import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from websockets.asyncio.server import ServerConnection, serve

from agentic_runner.client import PROTOCOL_VERSION, AuthenticationError, RunnerClient, runner_endpoint
from agentic_runner.executor import Executor
from tests.conftest import card_job


def test_runner_endpoint_normalization() -> None:
    assert runner_endpoint("http://localhost:8000") == "ws://localhost:8000/ws/runners"
    assert runner_endpoint("https://cloud.example.com/") == "wss://cloud.example.com/ws/runners"
    assert runner_endpoint("wss://x/ws/runners") == "wss://x/ws/runners"


class FakeServer:
    """Minimal control plane: accepts one token, records messages, can dispatch and drop connections."""

    def __init__(self) -> None:
        self.received: list[dict[str, Any]] = []
        self.connections: list[ServerConnection] = []
        self.registrations = 0
        self.registers: list[dict[str, Any]] = []

    async def handler(self, ws: ServerConnection) -> None:
        register = json.loads(await ws.recv())
        self.registers.append(register)
        if register.get("token") != "good":
            await ws.send(json.dumps({"type": "ERROR", "detail": "Invalid runner token"}))
            await ws.close(code=1008, reason="Invalid runner token")
            return
        self.registrations += 1
        self.connections.append(ws)
        await ws.send(
            json.dumps({"type": "RUNNER_REGISTERED", "runner_id": "r", "project_id": "p", "heartbeat_interval_seconds": 0.1})
        )
        async for raw in ws:
            self.received.append(json.loads(raw))

    def of(self, kind: str) -> list[dict[str, Any]]:
        return [m for m in self.received if m["type"] == kind]


async def wait_until(predicate: Any, timeout: float = 10.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while not predicate():
        if asyncio.get_running_loop().time() > deadline:
            raise AssertionError("timed out")
        await asyncio.sleep(0.02)


def make_client(port: int, token: str, repo: Path) -> RunnerClient:
    return RunnerClient(
        f"ws://127.0.0.1:{port}", token, "test-runner", lambda c: Executor(repo, c.send), max_backoff=0.2
    )


async def test_register_heartbeat_dispatch_and_finish(repo: Path) -> None:
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        client = make_client(port, "good", repo)
        stop = asyncio.Event()
        task = asyncio.create_task(client.run_forever(stop))
        await asyncio.wait_for(client.registered.wait(), 5)
        # Protocol 4: discover turns (feature 019).
        assert fake.registers[0]["protocol_version"] == 4
        await wait_until(lambda: fake.of("HEARTBEAT"))

        await fake.connections[0].send(json.dumps(card_job([{"name": "A", "command": "echo hello"}])))
        await wait_until(lambda: fake.of("JOB_FINISHED"))
        assert fake.of("JOB_FINISHED")[0]["status"] == "success"
        assert any(m["chunk"] == "hello\n" for m in fake.of("LOG_STREAM"))
        stop.set()
        await fake.connections[0].close()
        await asyncio.wait_for(task, 5)


async def test_reconnects_after_connection_drop(repo: Path) -> None:
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        client = make_client(port, "good", repo)
        stop = asyncio.Event()
        task = asyncio.create_task(client.run_forever(stop))
        await wait_until(lambda: fake.registrations == 1)
        await fake.connections[0].close()
        await wait_until(lambda: fake.registrations == 2)
        stop.set()
        await fake.connections[1].close()
        await asyncio.wait_for(task, 5)


async def test_cancel_message_stops_job(repo: Path) -> None:
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        client = make_client(port, "good", repo)
        stop = asyncio.Event()
        task = asyncio.create_task(client.run_forever(stop))
        await wait_until(lambda: fake.registrations == 1)
        await fake.connections[0].send(json.dumps(card_job([{"name": "A", "command": "echo go; sleep 30"}])))
        await wait_until(lambda: any(m.get("chunk") == "go\n" for m in fake.of("LOG_STREAM")))
        await fake.connections[0].send(json.dumps({"type": "JOB_CANCEL", "task_id": "task-1", "job_id": "job-1"}))
        await wait_until(lambda: fake.of("JOB_FINISHED"))
        assert fake.of("JOB_FINISHED")[0]["status"] == "cancelled"
        stop.set()
        await fake.connections[0].close()
        await asyncio.wait_for(task, 5)


async def test_invalid_token_raises(repo: Path) -> None:
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        with pytest.raises(AuthenticationError):
            await asyncio.wait_for(make_client(port, "bad", repo).run_forever(), 5)


async def test_stop_disconnects_promptly(repo: Path) -> None:
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        client = RunnerClient(f"ws://127.0.0.1:{port}", "good", "r", lambda c: Executor(repo, c.send))
        stop = asyncio.Event()
        task = asyncio.create_task(client.run_forever(stop))
        await wait_until(lambda: fake.registrations == 1)
        stop.set()
        # The server never closes the socket here; the client must do it itself.
        await asyncio.wait_for(task, 1)


def test_protocol_version_is_4() -> None:
    assert PROTOCOL_VERSION == 4


async def test_discover_dispatch_reaches_the_executor(repo: Path, tmp_path: Path) -> None:
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        client = RunnerClient(
            f"ws://127.0.0.1:{port}",
            "good",
            "test-runner",
            lambda c: Executor(repo, c.send, data_dir=tmp_path / "data", discover_command="echo answer; : {tool_flags} {session_flags} {prompt}"),
            max_backoff=0.2,
        )
        stop = asyncio.Event()
        task = asyncio.create_task(client.run_forever(stop))
        await asyncio.wait_for(client.registered.wait(), 5)
        # The project comes from RUNNER_REGISTERED: the discover worktree is keyed by it.
        assert client.executor.project_id == "p"
        dispatch: dict[str, Any] = {
            "type": "DISCOVER_DISPATCH", "job_id": "dj-1", "idea_id": "i-1", "turn_id": "t-1", "kind": "chat",
            "project_name": "P", "base_branch": "main", "session_id": None, "message": "hi", "transcript": "",
            "step": {"name": "Discover", "prompt": "x", "skills": [], "can_write": False, "command": None,
                     "chain_previous": False, "step_index": 0},
        }
        await fake.connections[0].send(json.dumps(dispatch))
        await wait_until(lambda: fake.of("DISCOVER_FINISHED"))
        finished = fake.of("DISCOVER_FINISHED")[0]
        assert (finished["status"], finished["output"], finished["turn_id"]) == ("success", "answer", "t-1")
        assert (tmp_path / "data" / "worktrees" / "p" / "discover").is_dir()
        stop.set()
        await fake.connections[0].close()
        await asyncio.wait_for(task, 5)


async def test_discover_finished_is_queued_while_offline(repo: Path) -> None:
    client = RunnerClient("ws://127.0.0.1:1", "good", "r", lambda c: Executor(repo, c.send))
    await client.send({"type": "DISCOVER_FINISHED", "job_id": "dj-1", "status": "success"})
    assert list(client._pending) == [{"type": "DISCOVER_FINISHED", "job_id": "dj-1", "status": "success"}]
