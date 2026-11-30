import asyncio
import contextlib
import os
import signal
from collections.abc import Awaitable, Callable, Collection, Mapping
from pathlib import Path

OutputCallback = Callable[[str, str], Awaitable[None]]  # (stream, chunk)

# Max length of one output line. stream-json puts a whole agent answer on a single line, which
# easily exceeds asyncio's 64 KiB default and would abort the read.
LINE_LIMIT = 16 * 1024 * 1024


async def _pump(stream: asyncio.StreamReader, name: str, on_output: OutputCallback, sink: list[str] | None) -> None:
    while True:
        line = await stream.readline()
        if not line:
            return
        text = line.decode(errors="replace")
        if sink is not None:
            sink.append(text)
        await on_output(name, text)


async def run_streaming(
    command: str,
    cwd: Path,
    on_output: OutputCallback,
    *,
    env: Mapping[str, str] | None = None,
    capture_stdout: list[str] | None = None,
    unset_env: Collection[str] = (),
) -> int:
    """Runs a shell command, streaming stdout/stderr line by line. Returns the exit code.

    The process inherits this one's environment, without `unset_env` and with `env` on top.

    On cancellation the whole process group is terminated (then killed after 5s).
    """
    process = await asyncio.create_subprocess_shell(
        command,
        cwd=cwd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        stdin=asyncio.subprocess.DEVNULL,
        env={**{k: v for k, v in os.environ.items() if k not in unset_env}, **(env or {})},
        start_new_session=True,
        limit=LINE_LIMIT,
    )
    assert process.stdout is not None and process.stderr is not None
    pumps = asyncio.gather(
        _pump(process.stdout, "stdout", on_output, capture_stdout),
        _pump(process.stderr, "stderr", on_output, None),
    )
    try:
        await pumps
        return await process.wait()
    except asyncio.CancelledError:
        await _terminate(process)
        pumps.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await pumps
        raise


async def terminate(process: asyncio.subprocess.Process) -> None:
    """Ends a process started with `start_new_session=True` and its whole group (SIGTERM, then SIGKILL after 5s)."""
    await _terminate(process)


async def _terminate(process: asyncio.subprocess.Process) -> None:
    if process.returncode is not None:
        return
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGTERM)
    try:
        await asyncio.wait_for(process.wait(), 5)
    except TimeoutError:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        await process.wait()


async def run_capture(command: list[str], cwd: Path) -> tuple[int, str]:
    """Runs a short command (no shell) and returns (exit code, combined output)."""
    process = await asyncio.create_subprocess_exec(
        *command, cwd=cwd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
    )
    out, _ = await process.communicate()
    return process.returncode or 0, out.decode(errors="replace").strip()
