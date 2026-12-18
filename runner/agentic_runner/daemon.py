"""The runner as a background process on macOS and Linux (D7, D11).

`start` launches `python -m agentic_runner run --home <home>` in a new session, with stdin on /dev/null
and stdout/stderr appended to `runner.log`; nothing secret goes on its command line or in its
environment. The child reads the token from `config.toml`, and takes an exclusive `flock` on
`runner.pid` for its whole life: a held lock means running, a free one means stopped, whatever PID the
file still holds (it is then overwritten). While it runs, the child keeps `state.json` up to date from
the client's `on_status` callbacks; `status` reads both files.

`stop` (D9) signals the daemon: SIGUSR1 drains (RUNNER_DRAINING, waits for the running jobs, exits) and
SIGTERM cancels (the jobs end as `cancelled` and their agents' process groups are killed). Either way the
jobs' results reach the cloud before the connection closes.
"""

import asyncio
import contextlib
import json
import logging
import os
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agentic_runner import __version__
from agentic_runner.client import HEARTBEAT_STATUS, AuthenticationError, RunnerClient, RunnerOutdatedError
from agentic_runner.config import RunnerConfig, clones_dir, ensure_home
from agentic_runner.executor import RUNNER_CONFIG_ENV, Executor
from agentic_runner.logging_setup import LOG_FILE

if sys.platform != "win32":
    import fcntl

logger = logging.getLogger(__name__)

PID_FILE = "runner.pid"
STATE_FILE = "state.json"
START_TIMEOUT_SECONDS = 5.0
# The daemon cancels running jobs on SIGTERM; their agents get 5 s to exit before SIGKILL (tools/process.py).
STOP_TIMEOUT_SECONDS = 30.0
POLL_SECONDS = 0.1
# `status` probes the lock with a shared flock for an instant; a child starting right then retries.
LOCK_RETRIES = 10
SUPPORTED = sys.platform != "win32"
# `stop --wait` drains (SIGUSR1) and `stop --cancel` cancels (SIGTERM), D9. Windows has no SIGUSR1 nor daemon.
DRAIN_SIGNAL = signal.SIGTERM if sys.platform == "win32" else signal.SIGUSR1
CANCEL_SIGNAL = signal.SIGTERM
EXIT_ALREADY_RUNNING = 1
EXIT_AUTH = 2


class DaemonError(Exception):
    """The daemon did not start; the message (in Portuguese) says why."""


@dataclass(frozen=True)
class DaemonStatus:
    running: bool
    pid: int | None
    state: dict[str, Any] | None


def pid_path(home: Path) -> Path:
    return home / PID_FILE


def state_path(home: Path) -> Path:
    return home / STATE_FILE


def log_path(home: Path) -> Path:
    return home / LOG_FILE


class PidLock:
    """The exclusive lock of the running daemon on `runner.pid`; held until `release` or the process ends."""

    def __init__(self, fd: int) -> None:
        self.fd = fd

    def release(self) -> None:
        with contextlib.suppress(OSError):
            fcntl.flock(self.fd, fcntl.LOCK_UN)
            os.close(self.fd)


def acquire_pid_lock(home: Path, retries: int = LOCK_RETRIES) -> PidLock | None:
    """Takes the instance lock and writes this PID, or None when another live process holds it."""
    fd = os.open(pid_path(home), os.O_RDWR | os.O_CREAT, 0o600)
    for attempt in range(retries + 1):
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            if attempt == retries:
                os.close(fd)
                return None
            time.sleep(POLL_SECONDS)
    os.ftruncate(fd, 0)
    os.write(fd, f"{os.getpid()}\n".encode())
    os.fsync(fd)
    return PidLock(fd)


def _read_pid(path: Path) -> int | None:
    try:
        return int(path.read_text().strip())
    except (OSError, ValueError):
        return None


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def running_pid(home: Path) -> int | None:
    """PID of the live daemon of `home`, or None: a free lock or a dead PID means stopped."""
    path = pid_path(home)
    try:
        fd = os.open(path, os.O_RDONLY)
    except FileNotFoundError:
        return None
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            pid = _read_pid(path)
            return pid if pid is not None and _alive(pid) else None
        fcntl.flock(fd, fcntl.LOCK_UN)
        return None
    finally:
        os.close(fd)


def read_state(home: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(state_path(home).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def daemon_status(home: Path) -> DaemonStatus:
    pid = running_pid(home)
    if pid is None:
        return DaemonStatus(False, None, None)
    state = read_state(home)
    # A state.json of an older run (killed before rewriting it) is not this process's.
    return DaemonStatus(True, pid, state if state and state.get("pid") == pid else None)


def last_error_lines(home: Path, limit: int = 10) -> list[str]:
    """The last error lines of `runner.log` (ERROR, CRITICAL and tracebacks), oldest first."""
    try:
        with log_path(home).open(encoding="utf-8", errors="replace") as file:
            lines = file.read().splitlines()[-500:]
    except OSError:
        return []
    markers = (" ERROR ", " CRITICAL ", "Traceback", "Error:")
    return [line for line in lines if any(marker in line for marker in markers)][-limit:]


def _write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class StateWriter:
    """Keeps `state.json` in step with the client's status texts (D11)."""

    def __init__(
        self,
        home: Path,
        config: RunnerConfig,
        jobs: Callable[[], tuple[int, int]],
        running: Callable[[], list[dict[str, str]]] = list,
    ) -> None:
        self.path = state_path(home)
        # (active, limit) of the job slots, read on every update.
        self.jobs = jobs
        # The running jobs `stop` lists (Executor.described_jobs, D9).
        self.running = running
        self.state: dict[str, Any] = {
            "pid": os.getpid(),
            "started_at": _now(),
            "version": __version__,
            "connection": "connecting",
            "last_heartbeat": None,
            "root_dir": str(config.root_dir),
            "name": config.name,
            "server_url": config.server_url,
            "active_jobs": 0,
            "max_parallel": 1,
            "jobs": [],
            # Last unexpected loss of the connection and how many happened since the start: the close code
            # tells a backend restart from a sleeping machine or a network blip (`status` shows it).
            "last_disconnect": None,
            "disconnects": 0,
            # None while serving; "draining" or "cancelling" once `stop` signalled the daemon (D9).
            "stopping": None,
        }

    def on_status(self, text: str) -> None:
        if text == HEARTBEAT_STATUS:
            self.state["last_heartbeat"] = _now()
        elif text == "online":
            self.state["connection"] = "online"
        elif text.startswith("connecting"):
            self.state["connection"] = "connecting"
        elif text.startswith("reconnecting"):
            self.state["connection"] = "reconnecting"
        else:
            logger.info("%s", text)
        self.write()

    def on_disconnect(self, info: dict[str, Any]) -> None:
        """Persists the client's report of an unexpected close, so `status` shows the cause after the fact."""
        self.state["last_disconnect"] = info
        self.state["disconnects"] = int(self.state.get("disconnects", 0)) + 1
        self.write()

    def set_connection(self, connection: str) -> None:
        self.state["connection"] = connection
        self.write()

    def set_stopping(self, mode: str) -> None:
        self.state["stopping"] = mode
        self.write()

    def write(self) -> None:
        with contextlib.suppress(RuntimeError):  # no event loop yet: the slots are still the defaults
            self.state["active_jobs"], self.state["max_parallel"] = self.jobs()
        self.state["jobs"] = self.running()
        try:
            _write_json_atomic(self.path, self.state)
        except OSError as exc:
            logger.warning("Could not write %s: %s", self.path, exc)


async def finish_jobs(client: RunnerClient, writer: StateWriter, stop: asyncio.Event, *, cancel: bool) -> None:
    """What `stop` asked for (D9), then the daemon exits: cancel the running jobs, or drain and wait for them.

    `stop` is set only after the jobs ended, so their JOB_FINISHED goes out before the connection closes."""
    count = len(client.executor.active_jobs)
    try:
        if cancel:
            logger.info("Stopping: cancelling %d running job(s)", count)
            writer.set_stopping("cancelling")
        else:
            logger.info("Stopping: waiting for %d running job(s)", count)
            writer.set_stopping("draining")
            await client.drain()
        await client.executor.shutdown(cancel=cancel)
    finally:
        stop.set()


def serve(
    home: Path,
    config: RunnerConfig,
    make_executor: Callable[[RunnerClient], Executor],
) -> int:
    """Body of the internal `run` command, inside the detached child; returns its exit code.

    Logging is already configured (logging_setup) by the caller."""
    lock = acquire_pid_lock(home)
    if lock is None:
        logger.error("Another runner is already running with this home (%s)", home)
        return EXIT_ALREADY_RUNNING
    holder: list[RunnerClient] = []

    def jobs() -> tuple[int, int]:
        slots = holder[0].executor.slots if holder else None
        return (slots.active, slots.limit) if slots else (0, 1)

    def running() -> list[dict[str, str]]:
        return holder[0].executor.described_jobs if holder else []

    writer = StateWriter(home, config, jobs, running)
    writer.write()
    logger.info(
        "agentic-runner %s started (PID %d) · root %s · name %s", __version__, os.getpid(), config.root_dir, config.name
    )

    async def main() -> None:
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        client = RunnerClient(
            config.server_url, config.token, config.name, make_executor, root_dir=config.root_dir,
            markers_dir=clones_dir(home), on_status=writer.on_status, on_disconnect=writer.on_disconnect,
        )
        holder.append(client)
        client.executor.on_jobs_change = writer.write
        endings: set[asyncio.Task[None]] = set()

        def on_signal(cancel: bool) -> None:
            # A SIGTERM during a drain still cancels: both endings run, the jobs end and `stop` is set.
            ending = asyncio.create_task(finish_jobs(client, writer, stop, cancel=cancel))
            endings.add(ending)
            ending.add_done_callback(endings.discard)

        for sig in (signal.SIGINT, CANCEL_SIGNAL):
            loop.add_signal_handler(sig, on_signal, True)
        loop.add_signal_handler(DRAIN_SIGNAL, on_signal, False)
        await client.run_forever(stop)

    try:
        asyncio.run(main())
    except RunnerOutdatedError as exc:
        logger.error("%s: update the runner (e.g. `uv sync` in the runner directory) and start it again", exc)
        writer.set_connection("outdated")
        return EXIT_AUTH
    except AuthenticationError as exc:
        logger.error("Authentication failed: %s. Run `agentic-runner setup` with a valid runner token", exc)
        writer.set_connection("auth_failed")
        return EXIT_AUTH
    finally:
        lock.release()
    writer.set_connection("stopped")
    logger.info("Runner stopped")
    return 0


def terminate(home: Path, pid: int, timeout: float | None = None) -> bool:
    """Asks the daemon to stop, cancelling its jobs (SIGTERM), and waits for its lock; True once it is free.

    Used by `setup` to restart with a new configuration."""
    signal_stop(pid, cancel=True)
    return wait_stopped(home, timeout)


def signal_stop(pid: int, *, cancel: bool) -> bool:
    """Sends `stop`'s signal (D9): cancel (SIGTERM) or drain (SIGUSR1). False when the process is gone."""
    try:
        os.kill(pid, CANCEL_SIGNAL if cancel else DRAIN_SIGNAL)
    except ProcessLookupError:
        return False
    return True


def wait_stopped(home: Path, timeout: float | None = None) -> bool:
    """Waits up to `timeout` seconds (STOP_TIMEOUT_SECONDS) for the daemon's lock to be free."""
    deadline = time.monotonic() + (STOP_TIMEOUT_SECONDS if timeout is None else timeout)
    while time.monotonic() < deadline:
        if running_pid(home) is None:
            return True
        time.sleep(POLL_SECONDS)
    return running_pid(home) is None


def remove_pid_file(home: Path) -> bool:
    """Removes `runner.pid` of a stopped daemon; False (and nothing removed) while a daemon holds its lock.

    The lock is taken first, so a daemon starting right now is never left without its file."""
    try:
        fd = os.open(pid_path(home), os.O_RDONLY)
    except FileNotFoundError:
        return True
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        pid_path(home).unlink(missing_ok=True)
        return True
    finally:
        os.close(fd)


def _children(pid: int) -> list[int]:
    try:
        listing = subprocess.run(["pgrep", "-P", str(pid)], capture_output=True, text=True, timeout=5, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [int(line) for line in listing.split() if line.isdigit()]


def force_kill(pid: int) -> None:
    """`stop --force`: SIGKILL to the daemon and to its children's process groups, the agents included.

    Each agent runs in a session of its own (tools/process.py), so killing only the daemon would orphan it.
    Its running jobs end on the cloud as "runner disconnected"."""
    for child in _children(pid):
        try:
            os.killpg(child, signal.SIGKILL)
        except ProcessLookupError:  # not a group leader (e.g. a git command): only the process
            with contextlib.suppress(ProcessLookupError):
                os.kill(child, signal.SIGKILL)
        except PermissionError:
            logger.warning("Could not kill process group %d", child)
    with contextlib.suppress(ProcessLookupError):
        os.kill(pid, signal.SIGKILL)


def spawn(home: Path, *, verbose: bool = False, timeout: float = START_TIMEOUT_SECONDS) -> int:
    """Launches the detached daemon and waits until it holds the lock; returns its PID.

    Raises DaemonError when the child exits or does not confirm within `timeout` seconds."""
    ensure_home(home)
    command = [sys.executable, "-m", "agentic_runner", "run", "--home", str(home)]
    if verbose:
        command.append("--verbose")
    env = {key: value for key, value in os.environ.items() if key not in RUNNER_CONFIG_ENV}
    with log_path(home).open("ab") as log:
        process = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            close_fds=True,
            env=env,
            cwd=home,
        )
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        code = process.poll()
        if code is not None:
            raise DaemonError(f"o runner terminou logo ao iniciar (código {code}).")
        if running_pid(home) == process.pid:
            return process.pid
        time.sleep(POLL_SECONDS)
    raise DaemonError(f"o runner (PID {process.pid}) não confirmou o início em {timeout:.0f} s.")

