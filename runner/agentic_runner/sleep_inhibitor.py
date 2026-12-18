"""Keeps the system from sleeping while jobs run (epic 32e2969e, D1–D3).

The Executor acquires an inhibitor when the first job starts and releases it when the last one ends.
macOS uses `caffeinate -i -s -m -w <pid>` and Linux `systemd-inhibit --what=sleep:idle ... tail --pid=<pid>
-f /dev/null`, both bound to this process's PID: if the runner dies without releasing, the child exits
on its own and the kernel drops the inhibition. On macOS the inhibitor also warns when the machine is on
battery, where `-s` cannot prevent a suspension during a long job.

The mechanism is best effort: an unsupported platform, a missing command or a process that dies right
away disables inhibition for the rest of the session with a single WARNING in runner.log (D3).
"""

import asyncio
import contextlib
import logging
import os
import signal
import subprocess
import sys
import time
from typing import Protocol

logger = logging.getLogger(__name__)

# How long release() waits for SIGTERM before escalating to SIGKILL (D2).
WAIT_SECONDS = 2.0
# Minimum interval between `pmset` checks on macOS: the power source rarely changes during a burst of jobs.
BATTERY_CHECK_INTERVAL_SECONDS = 300.0


class SleepInhibitor(Protocol):
    """Prevents the system from sleeping between `acquire` and `release`."""

    def acquire(self) -> None: ...

    def release(self) -> None: ...


class _SubprocessSleepInhibitor:
    """Shared lifecycle of the process-backed strategies (D2): idempotent and never leaves the group behind."""

    label = "sleep inhibitor"

    def __init__(self) -> None:
        self._process: subprocess.Popen[bytes] | None = None
        self._disabled = False

    def _command(self) -> list[str]:
        raise NotImplementedError

    def acquire(self) -> None:
        if self._disabled:
            return
        process = self._process
        if process is not None:
            code = process.poll()
            if code is None:
                return
            self._process = None
            if code != 0:
                self._degrade(f"{self.label} exited prematurely with code {code}")
                return
        try:
            process = subprocess.Popen(
                self._command(),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                shell=False,
            )
        except OSError as exc:  # includes FileNotFoundError: the command is not installed
            self._degrade(str(exc))
            return
        self._process = process
        code = process.poll()
        if code is not None:
            self._process = None
            if code != 0:
                self._degrade(f"{self.label} exited prematurely with code {code}")

    def release(self) -> None:
        process, self._process = self._process, None
        if process is None:
            return
        code = process.poll()
        if code is not None:
            if code != 0:
                self._degrade(f"{self.label} exited prematurely with code {code}")
            return
        self._signal(process, signal.SIGTERM)
        try:
            process.wait(timeout=WAIT_SECONDS)
        except subprocess.TimeoutExpired:
            self._signal(process, signal.SIGKILL)
            process.wait()

    def _degrade(self, reason: str) -> None:
        if self._disabled:
            return
        self._disabled = True
        logger.warning("Sleep inhibition disabled for this session: %s", reason)

    @staticmethod
    def _signal(process: subprocess.Popen[bytes], sig: signal.Signals) -> None:
        """Signals the whole group; falls back to the direct process when the group is gone."""
        try:
            os.killpg(process.pid, sig)
        except OSError:
            with contextlib.suppress(OSError):
                if sig == signal.SIGTERM:
                    process.terminate()
                else:
                    process.kill()


class MacOSSleepInhibitor(_SubprocessSleepInhibitor):
    """`caffeinate -i -s -m -w <pid>`: blocks idle, system and disk sleep until this process exits."""

    label = "caffeinate"

    def __init__(self) -> None:
        super().__init__()
        self._battery_warned = False
        self._battery_checking = False
        self._battery_checked_at: float | None = None

    def _command(self) -> list[str]:
        # -i: idle sleep, -s: system sleep (AC power only), -m: disk sleep, -w: wait for the runner's PID.
        return ["caffeinate", "-i", "-s", "-m", "-w", str(os.getpid())]

    def acquire(self) -> None:
        super().acquire()
        if self._process is None or self._battery_warned or self._battery_checking:
            return
        now = time.monotonic()
        if (
            self._battery_checked_at is not None
            and now - self._battery_checked_at < BATTERY_CHECK_INTERVAL_SECONDS
        ):
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            self._check_battery()
            return
        # `pmset` can take up to 2s: run it off the event loop so heartbeats and job frames are not delayed.
        self._battery_checking = True
        loop.run_in_executor(None, self._check_battery)

    def _check_battery(self) -> None:
        try:
            if self._on_battery() and not self._battery_warned:
                self._battery_warned = True
                # `-s` only holds on AC: on battery the Mac can still suspend during a long job.
                logger.warning(
                    "MacBook is on battery: caffeinate -s cannot prevent sleep. Keep the machine plugged in "
                    "for long jobs; on battery the runner may reconnect after a suspension"
                )
        finally:
            self._battery_checked_at = time.monotonic()
            self._battery_checking = False

    @staticmethod
    def _on_battery() -> bool:
        """Whether `pmset` reports battery power; an unavailable/unknown pmset is treated as AC."""
        try:
            result = subprocess.run(
                ["pmset", "-g", "batt"],
                capture_output=True,
                text=True,
                timeout=2.0,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        return "Battery Power" in result.stdout


class LinuxSleepInhibitor(_SubprocessSleepInhibitor):
    """`systemd-inhibit` holds the sleep/idle lock while `tail --pid=<pid>` follows this process."""

    label = "systemd-inhibit"

    def _command(self) -> list[str]:
        return [
            "systemd-inhibit",
            "--what=sleep:idle",
            "--who=agentic-runner",
            "--why=Jobs em execução",
            "tail",
            f"--pid={os.getpid()}",
            "-f",
            "/dev/null",
        ]


class NoopSleepInhibitor:
    """Fallback for unsupported platforms: logs once, on the first `acquire`, and never blocks sleep."""

    def __init__(self) -> None:
        self._warned = False

    def acquire(self) -> None:
        if self._warned:
            return
        self._warned = True
        logger.warning(
            "Sleep inhibition is not supported on platform %r; the system may sleep while jobs run",
            sys.platform,
        )

    def release(self) -> None:
        pass


def create_sleep_inhibitor() -> SleepInhibitor:
    """The strategy for the current platform; unsupported ones get a warning-once no-op (D1, D3)."""
    if sys.platform == "darwin":
        return MacOSSleepInhibitor()
    if sys.platform == "linux":
        return LinuxSleepInhibitor()
    return NoopSleepInhibitor()