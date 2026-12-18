"""Daemon: instance lock on runner.pid, state.json and the error lines `status` shows (D7, D11)."""

import asyncio
import contextlib
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner
from websockets.asyncio.server import ServerConnection, serve

from agentic_runner import cli, daemon
from agentic_runner.cli import app
from agentic_runner.client import HEARTBEAT_STATUS
from agentic_runner.config import RunnerConfig, save_config
from agentic_runner.executor import Executor
from tests.conftest import card_job
from tests.test_client import FakeServer, make_client, wait_until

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


# ---------- start / status with a real daemon (CA-02, CA-03, CA-04, CA-14) ----------


@pytest.fixture
def accepting_server() -> Iterator[ThreadedServer]:
    async def handler(ws: ServerConnection) -> None:
        register = json.loads(await ws.recv())
        if register.get("token") != TOKEN:
            await ws.close(code=1008, reason="Invalid runner token")
            return
        await ws.send(json.dumps({"type": "RUNNER_REGISTERED", "runner_id": "r", "heartbeat_interval_seconds": 0.1}))
        async for _ in ws:
            pass

    server = ThreadedServer(handler)
    yield server
    server.close()


def wait_for(predicate: Any, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError("timed out")
        time.sleep(0.05)


def test_start_runs_a_detached_daemon_that_status_reports_until_it_dies(
    tmp_path: Path, accepting_server: ThreadedServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    home, root = tmp_path / "home", tmp_path / "root"
    root.mkdir()
    save_config(home, RunnerConfig(f"ws://127.0.0.1:{accepting_server.port}", TOKEN, root, "laptop"))
    # A token left in the environment by the old flow must not reach the daemon either.
    monkeypatch.setenv("AGENTIC_RUNNER_TOKEN", TOKEN)
    cli = CliRunner()

    result = cli.invoke(app, ["start", "--home", str(home)])
    assert result.exit_code == 0, result.output
    match = re.search(r"Runner iniciado \(PID (\d+)\)\. Logs em (\S+)", result.output)
    assert match is not None, result.output
    pid = int(match.group(1))
    assert Path(match.group(2)) == home.resolve() / "runner.log"
    try:
        # Its own session: closing the terminal (SIGHUP to the terminal's session) does not reach it.
        assert os.getsid(pid) == pid
        listing = subprocess.run(["ps", "eww", "-o", "command=", "-p", str(pid)], capture_output=True, text=True).stdout
        assert "agentic_runner run" in listing and TOKEN not in listing

        wait_for(lambda: "Conexão: online" in cli.invoke(app, ["status", "--home", str(home)]).output)
        wait_for(lambda: (daemon.read_state(home.resolve()) or {}).get("last_heartbeat") is not None)
        status = cli.invoke(app, ["status", "--home", str(home)])
        assert status.exit_code == 0, status.output
        for expected in (f"rodando (PID {pid})", f"Pasta raiz: {root}", "Jobs ativos: 0 de 1", "runner.log", "agd_pat_abc123…"):
            assert expected in status.output
        assert TOKEN not in status.output

        again = cli.invoke(app, ["start", "--home", str(home)])
        assert again.exit_code == 0 and f"já está rodando (PID {pid})" in again.output
    finally:
        os.kill(pid, signal.SIGKILL)
    wait_for(lambda: daemon.running_pid(home.resolve()) is None)

    stopped = cli.invoke(app, ["status", "--home", str(home)])
    assert stopped.exit_code == 3
    assert "parado" in stopped.output and "runner.log" in stopped.output
    assert TOKEN not in (home / "runner.log").read_text()


def test_start_reports_a_daemon_that_exits_right_away(tmp_path: Path) -> None:
    home = tmp_path / "home"
    save_config(home, RunnerConfig("ws://127.0.0.1:9", TOKEN, tmp_path, "laptop"))
    (home / "permissions.toml").write_text("not toml")
    result = CliRunner().invoke(app, ["start", "--home", str(home)])
    assert result.exit_code == 1
    assert "Não foi possível iniciar o runner" in result.output
    assert "Invalid permissions file" in result.output


# ---------- stop: drain or cancel (D9) ----------


async def test_finish_jobs_cancels_and_reports_before_closing(tmp_path: Path, repo: Path) -> None:
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        client = make_client(server.sockets[0].getsockname()[1], "good", repo)
        writer = daemon.StateWriter(tmp_path, sample(tmp_path), lambda: (0, 1), lambda: client.executor.described_jobs)
        client.executor.on_jobs_change = writer.write
        stop = asyncio.Event()
        task = asyncio.create_task(client.run_forever(stop))
        await asyncio.wait_for(client.registered.wait(), 5)
        await fake.connections[0].send(json.dumps(card_job([{"name": "A", "command": "echo go; sleep 30"}])))
        await wait_until(lambda: any(m.get("chunk") == "go\n" for m in fake.of("LOG_STREAM")))
        assert [job["job_id"] for job in (daemon.read_state(tmp_path) or {})["jobs"]] == ["job-1"]

        await asyncio.wait_for(daemon.finish_jobs(client, writer, stop, cancel=True), 15)
        await asyncio.wait_for(task, 5)
    assert [m["status"] for m in fake.of("JOB_FINISHED")] == ["cancelled"]
    assert fake.of("RUNNER_DRAINING") == []
    state = daemon.read_state(tmp_path) or {}
    assert (state["stopping"], state["jobs"]) == ("cancelling", [])


async def test_finish_jobs_drains_and_waits_for_the_running_job(tmp_path: Path, repo: Path) -> None:
    fake = FakeServer()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        client = make_client(server.sockets[0].getsockname()[1], "good", repo)
        writer = daemon.StateWriter(tmp_path, sample(tmp_path), lambda: (0, 1))
        stop = asyncio.Event()
        task = asyncio.create_task(client.run_forever(stop))
        await asyncio.wait_for(client.registered.wait(), 5)
        await fake.connections[0].send(json.dumps(card_job([{"name": "A", "command": "echo go; sleep 1; echo done"}])))
        await wait_until(lambda: any(m.get("chunk") == "go\n" for m in fake.of("LOG_STREAM")))

        await asyncio.wait_for(daemon.finish_jobs(client, writer, stop, cancel=False), 15)
        await asyncio.wait_for(task, 5)
    kinds = [m["type"] for m in fake.received if m["type"] in ("RUNNER_DRAINING", "JOB_FINISHED")]
    assert kinds == ["RUNNER_DRAINING", "JOB_FINISHED"]
    assert fake.of("JOB_FINISHED")[0]["status"] == "success"
    assert (daemon.read_state(tmp_path) or {})["stopping"] == "draining"


def test_serve_drains_on_sigusr1_and_exits(tmp_path: Path, accepting_server: ThreadedServer) -> None:
    config = sample(tmp_path, f"ws://127.0.0.1:{accepting_server.port}")

    def drain_once_online() -> None:
        wait_for(lambda: (daemon.read_state(tmp_path) or {}).get("connection") == "online")
        os.kill(os.getpid(), daemon.DRAIN_SIGNAL)

    signaller = threading.Thread(target=drain_once_online, daemon=True)
    signaller.start()
    code = daemon.serve(tmp_path, config, lambda c: Executor(c.root_dir, c.send, data_dir=tmp_path / "data"))
    signaller.join(5)
    assert code == 0
    state = daemon.read_state(tmp_path) or {}
    assert (state["connection"], state["stopping"], state["jobs"]) == ("stopped", "draining", [])
    assert daemon.running_pid(tmp_path) is None


# ---------- `agentic-runner stop` (D9, CA-04) ----------


class DispatchingServer(ThreadedServer):
    """Accepts the runner, sends it `jobs` once registered and records what it sends back."""

    def __init__(self, jobs: list[dict[str, Any]]) -> None:
        self.received: list[dict[str, Any]] = []

        async def handler(ws: ServerConnection) -> None:
            await ws.recv()
            await ws.send(json.dumps({"type": "RUNNER_REGISTERED", "runner_id": "r", "heartbeat_interval_seconds": 0.2}))
            for job in jobs:
                await ws.send(json.dumps(job))
            async for raw in ws:
                self.received.append(json.loads(raw))

        super().__init__(handler)

    def of(self, kind: str) -> list[dict[str, Any]]:
        return [m for m in list(self.received) if m["type"] == kind]


def start_daemon(home: Path, root: Path, server: ThreadedServer) -> int:
    save_config(home, RunnerConfig(f"ws://127.0.0.1:{server.port}", TOKEN, root, "laptop"))
    result = CliRunner().invoke(app, ["start", "--home", str(home)])
    assert result.exit_code == 0, result.output
    pid = daemon.running_pid(home.resolve())
    assert pid is not None
    return pid


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_stop_without_jobs_stops_the_daemon_and_removes_the_pid_file(
    tmp_path: Path, accepting_server: ThreadedServer
) -> None:
    home = tmp_path / "home"
    pid = start_daemon(home, tmp_path, accepting_server)
    try:
        wait_for(lambda: (daemon.read_state(home.resolve()) or {}).get("connection") == "online")
        result = CliRunner().invoke(app, ["stop", "--home", str(home)])
        assert result.exit_code == 0, result.output
        assert "Runner parado." in result.output
        assert not alive(pid) or daemon.running_pid(home.resolve()) is None
        assert not (home / "runner.pid").exists()
        assert (daemon.read_state(home.resolve()) or {})["connection"] == "stopped"
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGKILL)

    again = CliRunner().invoke(app, ["stop", "--home", str(home)])
    assert again.exit_code == 0 and "não está rodando" in again.output


def test_stop_without_a_terminal_cancels_the_jobs_and_kills_the_agents(tmp_path: Path, repo: Path) -> None:
    home, child_file = tmp_path / "home", tmp_path / "agent-child.pid"
    command = f"sleep 120 & echo $! > {child_file}; echo go; wait"
    server = DispatchingServer([card_job([{"name": "Slow", "command": command}])])
    pid = start_daemon(home, repo.parent, server)
    try:
        wait_for(lambda: (daemon.read_state(home.resolve()) or {}).get("jobs") and child_file.exists())
        child = int(child_file.read_text())
        result = CliRunner().invoke(app, ["stop", "--home", str(home)])
        assert result.exit_code == 0, result.output
        for expected in ("1 job(s) em andamento", "card Setup (coluna doing)", "Sem terminal interativo", "jobs cancelados"):
            assert expected in result.output
        assert [m["status"] for m in server.of("JOB_FINISHED")] == ["cancelled"]
        assert server.of("RUNNER_DRAINING") == []
        assert not (home / "runner.pid").exists()
        # No agent process is left behind (CA-04).
        wait_for(lambda: not alive(child), timeout=5)
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGKILL)
        server.close()


def test_stop_wait_drains_and_lets_the_job_finish(tmp_path: Path, repo: Path) -> None:
    home = tmp_path / "home"
    server = DispatchingServer([card_job([{"name": "Short", "command": "echo go; sleep 2; echo done"}])])
    pid = start_daemon(home, repo.parent, server)
    try:
        wait_for(lambda: (daemon.read_state(home.resolve()) or {}).get("jobs"))
        result = CliRunner().invoke(app, ["stop", "--wait", "--home", str(home)])
        assert result.exit_code == 0, result.output
        assert "Aguardando os jobs em andamento terminarem" in result.output and "Runner parado." in result.output
        kinds = [m["type"] for m in server.received if m["type"] in ("RUNNER_DRAINING", "JOB_FINISHED")]
        assert kinds == ["RUNNER_DRAINING", "JOB_FINISHED"]
        assert server.of("JOB_FINISHED")[0]["status"] == "success"
        assert not (home / "runner.pid").exists()
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGKILL)
        server.close()


# The CLI logic alone, against a stand-in daemon.


class FakeDaemon:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, jobs: list[dict[str, Any]], *, stops: bool = True) -> None:
        self.signals: list[bool] = []
        self.removed = 0
        self.killed: list[int] = []
        self.state: dict[str, Any] = {"pid": 4242, "jobs": jobs}
        monkeypatch.setattr(daemon, "daemon_status", lambda home: daemon.DaemonStatus(True, 4242, self.state))
        monkeypatch.setattr(daemon, "signal_stop", lambda pid, cancel: self.signals.append(cancel) or True)
        monkeypatch.setattr(daemon, "wait_stopped", lambda home, timeout=None: stops)
        monkeypatch.setattr(daemon, "running_pid", lambda home: None)
        monkeypatch.setattr(daemon, "remove_pid_file", lambda home: self._remove())
        monkeypatch.setattr(daemon, "force_kill", self.killed.append)

    def _remove(self) -> bool:
        self.removed += 1
        return True


JOB = {"job_id": "job-1", "kind": "card", "label": "card Login (coluna Doing)", "started_at": "2026-11-12T10:00:00+00:00"}


def test_status_shows_the_disconnects_and_the_last_one(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeDaemon(monkeypatch, [])
    fake.state.update(
        {
            "connection": "reconnecting",
            "disconnects": 2,
            "last_disconnect": {
                "at": "2026-12-18T10:00:00+00:00",
                "reason": "ConnectionClosedError",
                "close_code": 1006,
                "close_reason": "Server restarting",
                "active_jobs": ["job-1"],
            },
        }
    )
    result = CliRunner().invoke(app, ["status", "--home", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert "Desconexões: 2" in result.output
    assert "2026-12-18T10:00:00+00:00" in result.output
    assert "código 1006" in result.output and "Server restarting" in result.output
    assert "motivo ConnectionClosedError" in result.output
    assert "job-1" in result.output


def test_status_shows_zero_disconnects_before_any_loss(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    FakeDaemon(monkeypatch, [])
    result = CliRunner().invoke(app, ["status", "--home", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert "Desconexões: 0" in result.output


@pytest.mark.parametrize(("answers", "cancel"), [("e\n", False), ("x\nc\n", True)])
def test_stop_asks_whether_to_wait_or_cancel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, answers: str, cancel: bool
) -> None:
    fake = FakeDaemon(monkeypatch, [JOB])
    monkeypatch.setattr(cli, "_interactive", lambda: True)
    result = CliRunner().invoke(app, ["stop", "--home", str(tmp_path)], input=answers)
    assert result.exit_code == 0, result.output
    assert "card Login (coluna Doing) · desde 2026-11-12T10:00:00+00:00" in result.output
    assert "Esperar os jobs terminarem (e) ou cancelar agora (c)?" in result.output
    assert fake.signals == [cancel] and fake.removed == 1


@pytest.mark.parametrize(("flag", "cancel"), [("--wait", False), ("--cancel", True)])
def test_stop_flags_skip_the_question(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, flag: str, cancel: bool
) -> None:
    fake = FakeDaemon(monkeypatch, [JOB])
    monkeypatch.setattr(cli, "_interactive", lambda: True)
    result = CliRunner().invoke(app, ["stop", flag, "--home", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert "(e) ou cancelar" not in result.output
    assert fake.signals == [cancel]


def test_stop_refuses_wait_and_cancel_together(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeDaemon(monkeypatch, [JOB])
    result = CliRunner().invoke(app, ["stop", "--wait", "--cancel", "--home", str(tmp_path)])
    assert result.exit_code == 2 and fake.signals == []


def test_stop_that_times_out_reports_it_and_sends_no_sigkill(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeDaemon(monkeypatch, [JOB], stops=False)
    result = CliRunner().invoke(app, ["stop", "--cancel", "--home", str(tmp_path)])
    assert result.exit_code == 1
    assert "não parou em 30 s" in result.output and "agentic-runner stop --force" in result.output
    # The PID file stays: the process may still be alive (CA-04).
    assert fake.killed == [] and fake.removed == 0


def test_stop_force_kills_the_daemon_and_its_agents(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeDaemon(monkeypatch, [JOB])
    result = CliRunner().invoke(app, ["stop", "--force", "--home", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert fake.killed == [4242] and fake.signals == [] and fake.removed == 1


def test_force_kill_kills_the_agents_process_groups(tmp_path: Path) -> None:
    # A stand-in daemon whose child runs in its own session, like an agent (tools/process.py).
    script = (
        "import subprocess, sys, time\n"
        "child = subprocess.Popen(['sleep', '120'], start_new_session=True)\n"
        "print(child.pid, flush=True)\n"
        "time.sleep(120)\n"
    )
    parent = subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.PIPE, text=True)
    assert parent.stdout is not None
    child = int(parent.stdout.readline())
    daemon.force_kill(parent.pid)
    assert parent.wait(5) == -signal.SIGKILL
    wait_for(lambda: not alive(child), timeout=5)


def test_remove_pid_file_keeps_the_file_of_a_running_daemon(tmp_path: Path) -> None:
    lock = daemon.acquire_pid_lock(tmp_path)
    assert lock is not None
    assert daemon.remove_pid_file(tmp_path) is False and daemon.pid_path(tmp_path).exists()
    lock.release()
    assert daemon.remove_pid_file(tmp_path) is True and not daemon.pid_path(tmp_path).exists()
