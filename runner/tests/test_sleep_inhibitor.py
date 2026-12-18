"""Sleep inhibition strategies and their best-effort failure handling (epic 32e2969e, D1–D3)."""

import asyncio
import logging
import os
import signal
import subprocess
import threading
import time
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock, call

import pytest

from agentic_runner import sleep_inhibitor
from agentic_runner.sleep_inhibitor import (
    LinuxSleepInhibitor,
    MacOSSleepInhibitor,
    NoopSleepInhibitor,
    create_sleep_inhibitor,
)

PID = 4321
AC_POWER = "Now drawing from 'AC Power'\n"
BATTERY_POWER = "Now drawing from 'Battery Power'\n"


@pytest.fixture(autouse=True)
def _pmset_on_ac_power(monkeypatch: pytest.MonkeyPatch) -> None:
    """`MacOSSleepInhibitor.acquire` asks pmset about the power source: tests never spawn the real one."""
    monkeypatch.setattr(sleep_inhibitor.subprocess, "run", Mock(return_value=SimpleNamespace(stdout=AC_POWER)))


def patch_pmset(monkeypatch: pytest.MonkeyPatch, stdout: str) -> Mock:
    run = Mock(return_value=SimpleNamespace(stdout=stdout))
    monkeypatch.setattr(sleep_inhibitor.subprocess, "run", run)
    return run


class FakeProcess:
    def __init__(self, pid: int = PID, returncode: int | None = None) -> None:
        self.pid = pid
        self.returncode = returncode
        self.poll = Mock(return_value=returncode)
        self.wait = Mock(return_value=returncode or 0)
        self.terminate = Mock()
        self.kill = Mock()


def patch_popen(monkeypatch: pytest.MonkeyPatch, process: FakeProcess) -> Mock:
    popen = Mock(return_value=process)
    monkeypatch.setattr(sleep_inhibitor.subprocess, "Popen", popen)
    return popen


def patch_killpg(monkeypatch: pytest.MonkeyPatch, *, error: Exception | None = None) -> Mock:
    killpg = Mock(side_effect=error)
    monkeypatch.setattr(sleep_inhibitor.os, "killpg", killpg)
    return killpg


def warnings(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [record for record in caplog.records if record.levelno == logging.WARNING]


def assert_detached_from_stdio(popen: Mock) -> None:
    kwargs: dict[str, Any] = popen.call_args.kwargs
    assert kwargs["shell"] is False
    assert kwargs["stdin"] is subprocess.DEVNULL
    assert kwargs["stdout"] is subprocess.DEVNULL
    assert kwargs["stderr"] is subprocess.DEVNULL
    assert kwargs["start_new_session"] is True


@pytest.mark.parametrize(
    ("platform", "expected"),
    [
        ("darwin", MacOSSleepInhibitor),
        ("linux", LinuxSleepInhibitor),
        ("win32", NoopSleepInhibitor),
        ("freebsd", NoopSleepInhibitor),
    ],
)
def test_factory_selects_the_strategy_for_the_platform(
    monkeypatch: pytest.MonkeyPatch, platform: str, expected: type[object]
) -> None:
    monkeypatch.setattr(sleep_inhibitor.sys, "platform", platform)
    assert isinstance(create_sleep_inhibitor(), expected)


def test_macos_acquire_spawns_caffeinate_bound_to_the_runner_pid(monkeypatch: pytest.MonkeyPatch) -> None:
    process = FakeProcess()
    popen = patch_popen(monkeypatch, process)

    MacOSSleepInhibitor().acquire()

    assert popen.call_args.args[0] == ["caffeinate", "-i", "-s", "-m", "-w", str(os.getpid())]
    assert_detached_from_stdio(popen)


def test_macos_warns_once_when_the_machine_is_on_battery(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    patch_popen(monkeypatch, FakeProcess())
    patch_pmset(monkeypatch, BATTERY_POWER)
    caplog.set_level(logging.WARNING)
    inhibitor = MacOSSleepInhibitor()

    inhibitor.acquire()
    inhibitor.acquire()

    battery = [record for record in warnings(caplog) if "battery" in record.getMessage()]
    assert len(battery) == 1


def test_macos_does_not_warn_on_ac_power(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    patch_popen(monkeypatch, FakeProcess())
    patch_pmset(monkeypatch, AC_POWER)
    caplog.set_level(logging.WARNING)

    MacOSSleepInhibitor().acquire()

    assert not [record for record in warnings(caplog) if "battery" in record.getMessage()]


def test_macos_acquire_does_not_block_a_running_event_loop_on_pmset(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    patch_popen(monkeypatch, FakeProcess())
    release = threading.Event()

    def slow_run(*_args: Any, **_kwargs: Any) -> SimpleNamespace:
        release.wait(timeout=1)
        return SimpleNamespace(stdout=BATTERY_POWER)

    monkeypatch.setattr(sleep_inhibitor.subprocess, "run", slow_run)
    caplog.set_level(logging.WARNING, logger=sleep_inhibitor.__name__)
    inhibitor = MacOSSleepInhibitor()

    async def work() -> None:
        started = time.monotonic()
        inhibitor.acquire()
        assert time.monotonic() - started < 0.5
        release.set()
        for _ in range(200):
            if inhibitor._battery_warned:
                break
            await asyncio.sleep(0.01)
        assert inhibitor._battery_warned

    asyncio.run(work())
    battery = [record for record in warnings(caplog) if "battery" in record.getMessage()]
    assert len(battery) == 1


def test_macos_caches_the_power_check_between_acquires(monkeypatch: pytest.MonkeyPatch) -> None:
    process = FakeProcess()
    patch_popen(monkeypatch, process)
    pmset = patch_pmset(monkeypatch, AC_POWER)
    patch_killpg(monkeypatch)
    inhibitor = MacOSSleepInhibitor()

    inhibitor.acquire()
    inhibitor.release()
    inhibitor.acquire()

    assert pmset.call_count == 1


@pytest.mark.parametrize("error", [FileNotFoundError("pmset"), subprocess.TimeoutExpired("pmset", 2.0)])
def test_macos_tolerates_pmset_failing(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    error: Exception,
) -> None:
    patch_popen(monkeypatch, FakeProcess())
    run = Mock(side_effect=error)
    monkeypatch.setattr(sleep_inhibitor.subprocess, "run", run)
    caplog.set_level(logging.WARNING)

    MacOSSleepInhibitor().acquire()

    # A missing/slow pmset only means the power source is unknown: the inhibitor still starts.
    assert not [record for record in warnings(caplog) if "battery" in record.getMessage()]


def test_linux_acquire_spawns_systemd_inhibit_following_the_runner_pid(monkeypatch: pytest.MonkeyPatch) -> None:
    process = FakeProcess()
    popen = patch_popen(monkeypatch, process)

    LinuxSleepInhibitor().acquire()

    assert popen.call_args.args[0] == [
        "systemd-inhibit",
        "--what=sleep:idle",
        "--who=agentic-runner",
        "--why=Jobs em execução",
        "tail",
        f"--pid={os.getpid()}",
        "-f",
        "/dev/null",
    ]
    assert_detached_from_stdio(popen)


def test_acquire_is_idempotent_while_the_process_lives(monkeypatch: pytest.MonkeyPatch) -> None:
    popen = patch_popen(monkeypatch, FakeProcess())
    inhibitor = MacOSSleepInhibitor()

    inhibitor.acquire()
    inhibitor.acquire()

    assert popen.call_count == 1


def test_release_without_a_process_is_a_noop(monkeypatch: pytest.MonkeyPatch) -> None:
    killpg = patch_killpg(monkeypatch)

    MacOSSleepInhibitor().release()

    killpg.assert_not_called()


def test_release_sends_sigterm_to_the_group_and_clears_the_reference(monkeypatch: pytest.MonkeyPatch) -> None:
    process = FakeProcess()
    patch_popen(monkeypatch, process)
    killpg = patch_killpg(monkeypatch)
    inhibitor = MacOSSleepInhibitor()
    inhibitor.acquire()

    inhibitor.release()

    killpg.assert_called_once_with(PID, signal.SIGTERM)
    process.wait.assert_called_once_with(timeout=sleep_inhibitor.WAIT_SECONDS)
    assert process.terminate.call_count == 0

    killpg.reset_mock()
    inhibitor.release()
    killpg.assert_not_called()


def test_release_escalates_to_sigkill_after_the_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    process = FakeProcess()
    process.wait.side_effect = [subprocess.TimeoutExpired("caffeinate", 2.0), 0]
    patch_popen(monkeypatch, process)
    killpg = patch_killpg(monkeypatch)
    inhibitor = MacOSSleepInhibitor()
    inhibitor.acquire()

    inhibitor.release()

    assert killpg.call_args_list == [call(PID, signal.SIGTERM), call(PID, signal.SIGKILL)]
    assert process.wait.call_args_list == [call(timeout=2.0), call()]
    assert process.kill.call_count == 0


def test_release_falls_back_to_the_direct_process_when_the_group_is_gone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    process = FakeProcess()
    patch_popen(monkeypatch, process)
    patch_killpg(monkeypatch, error=ProcessLookupError())
    inhibitor = MacOSSleepInhibitor()
    inhibitor.acquire()

    inhibitor.release()

    process.terminate.assert_called_once_with()
    process.wait.assert_called_once_with(timeout=sleep_inhibitor.WAIT_SECONDS)


@pytest.mark.parametrize("error", [FileNotFoundError("caffeinate"), OSError("spawn failed")])
def test_spawn_failure_warns_once_and_disables(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, error: OSError
) -> None:
    caplog.set_level(logging.WARNING, logger=sleep_inhibitor.__name__)
    popen = Mock(side_effect=error)
    monkeypatch.setattr(sleep_inhibitor.subprocess, "Popen", popen)
    inhibitor = MacOSSleepInhibitor()

    inhibitor.acquire()
    inhibitor.acquire()

    assert popen.call_count == 1
    assert len(warnings(caplog)) == 1


def test_premature_nonzero_exit_on_spawn_warns_once_and_disables(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger=sleep_inhibitor.__name__)
    popen = patch_popen(monkeypatch, FakeProcess(returncode=2))
    inhibitor = MacOSSleepInhibitor()

    inhibitor.acquire()
    inhibitor.acquire()

    assert popen.call_count == 1
    assert len(warnings(caplog)) == 1


def test_premature_nonzero_exit_between_acquires_warns_once_and_disables(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger=sleep_inhibitor.__name__)
    process = FakeProcess()
    popen = patch_popen(monkeypatch, process)
    inhibitor = MacOSSleepInhibitor()
    inhibitor.acquire()

    process.returncode = 1
    process.poll.return_value = 1
    inhibitor.acquire()
    inhibitor.acquire()

    assert popen.call_count == 1
    assert len(warnings(caplog)) == 1


def test_release_after_premature_exit_warns_once_and_disables(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger=sleep_inhibitor.__name__)
    process = FakeProcess()
    popen = patch_popen(monkeypatch, process)
    killpg = patch_killpg(monkeypatch)
    inhibitor = LinuxSleepInhibitor()
    inhibitor.acquire()

    process.returncode = 3
    process.poll.return_value = 3
    inhibitor.release()
    inhibitor.acquire()

    killpg.assert_not_called()
    assert popen.call_count == 1
    assert len(warnings(caplog)) == 1


def test_noop_warns_once_on_the_first_acquire(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger=sleep_inhibitor.__name__)
    monkeypatch.setattr(sleep_inhibitor.sys, "platform", "win32")
    inhibitor = NoopSleepInhibitor()

    inhibitor.release()
    inhibitor.acquire()
    inhibitor.acquire()

    [warning] = warnings(caplog)
    assert "win32" in warning.getMessage()
    assert "not supported" in warning.getMessage()