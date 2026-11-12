"""Daemon: instance lock on runner.pid, state.json and the error lines `status` shows (D7, D11)."""

import asyncio
import json
import os
import subprocess
import sys
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from websockets.asyncio.server import ServerConnection, serve

from agentic_runner import daemon
from agentic_runner.client import HEARTBEAT_STATUS
from agentic_runner.config import RunnerConfig
from agentic_runner.executor import Executor

TOKEN = "agd_pat_abc123SECRETpartThatMustNeverLeak"


def sample(tmp_path: Path, server_url: str = "ws://127.0.0.1:9") -> RunnerConfig:
    return RunnerConfig(server_url, TOKEN, tmp_path, "laptop")


class ThreadedServer:
    """A websockets server on its own thread and loop, so code under test may own the main loop."""

    def __init__(self, handler: Any) -> None:
        self.loop = asyncio.new_event_loop()
        ready = threading.Event()
        self.port = 0

        async def main() -> None:
            async with serve(handler, "127.0.0.1", 0) as server:
                self.port = server.sockets[0].getsockname()[1]
                self.stop = asyncio.Event()
                ready.set()
                await self.stop.wait()

        self.thread = threading.Thread(target=lambda: self.loop.run_until_complete(main()), daemon=True)
        self.thread.start()
        ready.wait(5)

    def close(self) -> None:
        self.loop.call_soon_threadsafe(self.stop.set)
        self.thread.join(5)


@pytest.fixture
def rejecting_server() -> Iterator[ThreadedServer]:
    async def handler(ws: ServerConnection) -> None:
        await ws.recv()
        await ws.close(code=1008, reason="Runner token revoked")

    server = ThreadedServer(handler)
    yield server
    server.close()


def test_lock_marks_the_running_instance_and_refuses_a_second_one(tmp_path: Path) -> None:
    assert daemon.running_pid(tmp_path) is None
    lock = daemon.acquire_pid_lock(tmp_path)
    assert lock is not None
    assert daemon.pid_path(tmp_path).read_text().strip() == str(os.getpid())
    assert daemon.running_pid(tmp_path) == os.getpid()
    assert daemon.acquire_pid_lock(tmp_path, retries=0) is None
    lock.release()
    assert daemon.running_pid(tmp_path) is None


def test_pid_file_without_lock_is_stopped_and_overwritten(tmp_path: Path) -> None:
    # A daemon killed with SIGKILL leaves its PID behind, but the kernel released its lock.
    daemon.pid_path(tmp_path).write_text("999999\n")
    assert daemon.running_pid(tmp_path) is None
    assert daemon.daemon_status(tmp_path) == daemon.DaemonStatus(False, None, None)
    lock = daemon.acquire_pid_lock(tmp_path)
    assert lock is not None
    assert daemon.pid_path(tmp_path).read_text() == f"{os.getpid()}\n"
    lock.release()


def test_lock_held_by_a_dead_pid_is_stopped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lock = daemon.acquire_pid_lock(tmp_path)
    assert lock is not None
    monkeypatch.setattr(daemon, "_alive", lambda pid: False)
    assert daemon.running_pid(tmp_path) is None
    lock.release()


def test_lock_of_another_process_is_seen_as_running(tmp_path: Path) -> None:
    holder = subprocess.Popen(
        [sys.executable, "-c", "import sys, time; from pathlib import Path; from agentic_runner import daemon;"
         " lock = daemon.acquire_pid_lock(Path(sys.argv[1])); print('ok', flush=True); time.sleep(30)", str(tmp_path)],
        stdout=subprocess.PIPE, text=True, cwd=Path(__file__).parent.parent,
    )
    try:
        assert holder.stdout is not None and holder.stdout.readline().strip() == "ok"
        assert daemon.running_pid(tmp_path) == holder.pid
        assert daemon.acquire_pid_lock(tmp_path, retries=0) is None
    finally:
        holder.kill()
        holder.wait()
    assert daemon.running_pid(tmp_path) is None


def test_state_writer_follows_the_client_status(tmp_path: Path) -> None:
    jobs = [(0, 1)]
    writer = daemon.StateWriter(tmp_path, sample(tmp_path), lambda: jobs[0])
    writer.write()
    state = daemon.read_state(tmp_path)
    assert state is not None
    assert (state["pid"], state["connection"], state["last_heartbeat"], state["root_dir"]) == (
        os.getpid(), "connecting", None, str(tmp_path)
    )
    assert {"started_at", "version", "active_jobs", "max_parallel"} <= state.keys()
    writer.on_status("online")
    jobs[0] = (2, 3)
    writer.on_status(HEARTBEAT_STATUS)
    state = daemon.read_state(tmp_path)
    assert state is not None
    assert (state["connection"], state["active_jobs"], state["max_parallel"]) == ("online", 2, 3)
    assert state["last_heartbeat"] is not None
    writer.on_status("reconnecting in 1.0s")
    assert (daemon.read_state(tmp_path) or {}).get("connection") == "reconnecting"
    assert TOKEN not in daemon.state_path(tmp_path).read_text()
    # Written atomically: no temporary file is left behind.
    assert sorted(p.name for p in tmp_path.iterdir()) == ["state.json"]


def test_status_ignores_a_state_of_another_pid(tmp_path: Path) -> None:
    lock = daemon.acquire_pid_lock(tmp_path)
    daemon.state_path(tmp_path).write_text(json.dumps({"pid": 1, "connection": "online"}))
    assert daemon.daemon_status(tmp_path) == daemon.DaemonStatus(True, os.getpid(), None)
    daemon.state_path(tmp_path).write_text(json.dumps({"pid": os.getpid(), "connection": "online"}))
    assert daemon.daemon_status(tmp_path).state == {"pid": os.getpid(), "connection": "online"}
    assert lock is not None
    lock.release()


def test_last_error_lines(tmp_path: Path) -> None:
    assert daemon.last_error_lines(tmp_path) == []
    daemon.log_path(tmp_path).write_text(
        "2026-01-01 10:00:00 INFO a: started\n"
        "2026-01-01 10:00:01 ERROR a: Authentication failed\n"
        "Traceback (most recent call last):\n"
        "2026-01-01 10:00:02 INFO a: stopped\n"
    )
    assert daemon.last_error_lines(tmp_path) == [
        "2026-01-01 10:00:01 ERROR a: Authentication failed",
        "Traceback (most recent call last):",
    ]


def test_serve_stops_on_a_refused_token_and_releases_the_lock(
    tmp_path: Path, rejecting_server: ThreadedServer
) -> None:
    config = sample(tmp_path, f"ws://127.0.0.1:{rejecting_server.port}")
    code = daemon.serve(tmp_path, config, lambda c: Executor(c.root_dir, c.send, data_dir=tmp_path / "data"))
    assert code == daemon.EXIT_AUTH
    assert daemon.running_pid(tmp_path) is None
    state = daemon.read_state(tmp_path)
    assert state is not None and state["connection"] == "auth_failed"


def test_serve_refuses_a_second_instance(tmp_path: Path) -> None:
    lock = daemon.acquire_pid_lock(tmp_path)
    try:
        code = daemon.serve(tmp_path, sample(tmp_path), lambda c: Executor(c.root_dir, c.send))
    finally:
        assert lock is not None
        lock.release()
    assert code == daemon.EXIT_ALREADY_RUNNING
    assert not daemon.state_path(tmp_path).exists()
