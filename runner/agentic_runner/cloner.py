"""Clones a project under the root folder when the cloud asks for it (protocol v9, epic 3a00a718, D6, D7).

CLONE_REQUEST names the project and its `repo_url`, never a credential (RNF-01): `git clone` runs with the
machine's own git and gh configuration. The clone goes to `<root>/<repo>`:

1. A lock per destination folder (RF-22): a second request for the same folder waits and then finds the
   clone already there. A `request_id` already running is ignored.
2. Pre-check (RF-13, RNF-08): a clone of the same `origin` ends with success without cloning; a clone of
   another `origin`, or a folder that is not empty, fails without touching the folder.
3. `git clone --filter=blob:none --progress` into a hidden sibling folder `.agentic-clone-<repo>-<request_id>`,
   renamed to `<root>/<repo>` once complete (D7). A failure or a cancellation removes that folder.
4. CLONE_PROGRESS at most once per second (RF-14, RNF-06); `on_cloned` (RUNNER_REPOS right away, RF-15, and
   the size measurement) before CLONE_RESULT.

Clones run outside the SlotLimiter: they never take one of the machine's job slots (RNF-05).
"""

import asyncio
import collections
import contextlib
import logging
import os
import re
import shutil
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from agentic_runner.repos import is_clone, normalize_remote, repo_name
from agentic_runner.tools import git
from agentic_runner.tools.process import terminate

logger = logging.getLogger(__name__)

# Prefix of the folders of clones in progress under the root; `repos.scan` skips them (hidden).
TEMP_PREFIX = ".agentic-clone-"
PROGRESS_INTERVAL_SECONDS = 1.0
DESTINATION_CONFLICT = "destination_conflict"
CLONE_FAILED = "clone_failed"
# Lines of git's output kept for the failure message.
ERROR_TAIL_LINES = 8

# `Receiving objects:  45% (450/1000), 1.20 MiB | 2.00 MiB/s` and `remote: Counting objects: 10% (1/10)`.
_PROGRESS = re.compile(r"^(?:remote:\s*)?(?P<phase>[A-Za-z][A-Za-z ]*?):\s+(?P<percent>\d{1,3})%")
_LINE_BREAK = re.compile(r"[\r\n]")

Send = Callable[[dict[str, Any]], Awaitable[None]]
# (project_id, clone path), called once the clone is in place (or already was).
OnCloned = Callable[[str, Path], Awaitable[None]]


def parse_progress(line: str) -> tuple[str, int] | None:
    """(phase, percent) of one line of `git clone --progress`; None for any other line."""
    match = _PROGRESS.match(line.strip())
    if match is None:
        return None
    return match.group("phase").strip(), min(100, int(match.group("percent")))


class ProgressThrottle:
    """Lets one progress update through per interval (RNF-06)."""

    def __init__(self, interval: float = PROGRESS_INTERVAL_SECONDS, clock: Callable[[], float] = time.monotonic) -> None:
        self.interval = interval
        self.clock = clock
        self._last: float | None = None

    def ready(self) -> bool:
        now = self.clock()
        if self._last is not None and now - self._last < self.interval:
            return False
        self._last = now
        return True


class Cloner:
    def __init__(self, root_dir: Path, send: Send, on_cloned: OnCloned | None = None) -> None:
        self.root_dir = root_dir
        self.send = send
        self.on_cloned = on_cloned
        # One clone at a time per destination folder (RF-22).
        self._locks: dict[Path, asyncio.Lock] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}

    @property
    def active(self) -> list[str]:
        return list(self._tasks)

    def submit(self, message: dict[str, Any]) -> asyncio.Task[None] | None:
        """Starts a CLONE_REQUEST in the background; None when malformed or already running."""
        request_id, project_id = str(message.get("request_id") or ""), str(message.get("project_id") or "")
        if not request_id or not project_id:
            logger.warning("Ignoring CLONE_REQUEST without request_id or project_id")
            return None
        if request_id in self._tasks:
            logger.info("Clone %s already running: ignoring the repeated request", request_id)
            return None
        task = asyncio.create_task(self._run(request_id, project_id, str(message.get("repo_url") or "")), name=f"clone-{request_id}")
        self._tasks[request_id] = task
        task.add_done_callback(lambda _: self._tasks.pop(request_id, None))
        return task

    async def shutdown(self) -> None:
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task

    async def _run(self, request_id: str, project_id: str, repo_url: str) -> None:
        base = {"request_id": request_id, "project_id": project_id}
        expected, name = normalize_remote(repo_url), repo_name(repo_url)
        if expected is None or name is None:
            logger.warning("Clone %s of project %s: invalid repo_url %r", request_id, project_id, repo_url)
            await self.send({"type": "CLONE_RESULT", **base, "status": "failed", "category": CLONE_FAILED,
                             "message": f"URL de repositório inválida: {repo_url!r}"})
            return
        dest = self.root_dir / name
        logger.info("Clone %s of project %s requested: %s -> %s", request_id, project_id, repo_url, dest)
        async with self._locks.setdefault(dest, asyncio.Lock()):
            result = await self._clone(base, repo_url, expected, dest)
        if result["status"] == "success" and self.on_cloned is not None:
            try:
                await self.on_cloned(project_id, dest)
            except Exception:  # noqa: BLE001 - the clone is done: a failed rescan must not turn it into a failure
                logger.exception("Clone %s: reporting the new clone failed", request_id)
        logger.info(
            "Clone %s of project %s: %s%s", request_id, project_id, result["status"],
            f" ({result.get('category')}: {result.get('message')})" if result["status"] != "success" else "",
        )
        await self.send(result)

    async def _clone(self, base: dict[str, Any], repo_url: str, expected: str, dest: Path) -> dict[str, Any]:
        conflict = await self._precheck(dest, expected)
        if conflict is not None:
            return {"type": "CLONE_RESULT", **base, "status": "failed", "path": str(dest),
                    "category": DESTINATION_CONFLICT, "message": conflict}
        if is_clone(dest):
            logger.info("Clone %s: %s already is a clone of %s", base["request_id"], dest, expected)
            return {"type": "CLONE_RESULT", **base, "status": "success", "cloned": False, "path": str(dest)}

        temp = self.root_dir / f"{TEMP_PREFIX}{dest.name}-{base['request_id']}"
        try:
            self.root_dir.mkdir(parents=True, exist_ok=True)
            code, tail = await self._git_clone(base, repo_url, temp)
            if code != 0:
                output = "\n".join(tail) or "sem saída"
                return {"type": "CLONE_RESULT", **base, "status": "failed", "path": str(dest), "category": CLONE_FAILED,
                        "message": f"git clone falhou (código {code}): {output}"}
            if dest.is_dir():
                dest.rmdir()  # empty, as the pre-check found it; os.rename would refuse it on some systems
            os.rename(temp, dest)
        except OSError as exc:
            return {"type": "CLONE_RESULT", **base, "status": "failed", "path": str(dest), "category": CLONE_FAILED,
                    "message": f"Não foi possível concluir o clone em {dest}: {exc}"}
        finally:
            if temp.exists():
                await asyncio.to_thread(shutil.rmtree, temp, True)
        return {"type": "CLONE_RESULT", **base, "status": "success", "cloned": True, "path": str(dest)}

    @staticmethod
    async def _precheck(dest: Path, expected: str) -> str | None:
        """Why the destination cannot take the clone, telling the user what to do; None when it can (or
        already is the clone). The folder is never changed here (RF-13)."""
        if is_clone(dest):
            remote = await git.remote_url(dest)
            if remote is not None and normalize_remote(remote) == expected:
                return None
            return (
                f"A pasta {dest} já existe e é um clone de {remote or 'nenhum origin'}, não de {expected}. "
                "Renomeie ou mova essa pasta e clone de novo."
            )
        if dest.is_dir() and not any(dest.iterdir()):
            return None
        if dest.exists() or dest.is_symlink():
            return (
                f"A pasta {dest} já existe, não está vazia e não é um clone do git (origin: nenhum). "
                "Renomeie ou mova essa pasta e clone de novo."
            )
        return None

    async def _git_clone(self, base: dict[str, Any], repo_url: str, temp: Path) -> tuple[int, list[str]]:
        """Runs git clone into `temp`, sending its progress; returns the exit code and the last lines."""
        process = await asyncio.create_subprocess_exec(
            "git", "clone", "--filter=blob:none", "--progress", repo_url, str(temp),
            cwd=self.root_dir,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
            # Never wait for a password on a terminal nobody watches: a missing credential fails the clone.
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
            start_new_session=True,
        )
        assert process.stderr is not None
        tail: collections.deque[str] = collections.deque(maxlen=ERROR_TAIL_LINES)
        throttle = ProgressThrottle()
        pending = ""
        try:
            while chunk := await process.stderr.read(4096):
                *lines, pending = _LINE_BREAK.split(pending + chunk.decode(errors="replace"))
                for line in lines:
                    await self._line(base, line, tail, throttle)
            if pending:
                await self._line(base, pending, tail, throttle)
            return await process.wait(), list(tail)
        except asyncio.CancelledError:
            await terminate(process)
            raise

    async def _line(
        self, base: dict[str, Any], line: str, tail: collections.deque[str], throttle: ProgressThrottle
    ) -> None:
        progress = parse_progress(line)
        if progress is None:
            if line.strip():
                tail.append(line.strip())
            return
        if throttle.ready():
            phase, percent = progress
            await self.send({"type": "CLONE_PROGRESS", **base, "phase": phase, "percent": percent})
