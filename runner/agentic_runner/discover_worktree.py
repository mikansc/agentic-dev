"""Dedicated, detached git worktree where a project's discover turns read the code (research R4).

The worktree lives at `<data_dir>/worktrees/<project_id>/discover`: its path is stable because
Claude Code indexes sessions by working directory, and `--resume` must find them again. It never
has a local branch: it is created and refreshed with a detached checkout of `origin/<base>`.

Discover turns do not take the executor's `_repo_lock`, so they never wait for a card job. The
worktree is only refreshed when no other discover turn is reading it (`active == 0`); a failed
fetch (offline, ref lock held by a card job) only warns and the turn reads the local version.
"""

import asyncio
import contextlib
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path

from agentic_runner.ids import repository_worktrees_root
from agentic_runner.tools.process import run_capture

Log = Callable[[str, str], Awaitable[None]]


class DiscoverWorktreeError(RuntimeError):
    pass


class DiscoverWorktree:
    def __init__(self, data_dir: Path, origin: Path, repository_id: str) -> None:
        # The repository's clone (`<root>/<repo>` or the renamed folder found by `origin`); one per repository link.
        self.origin = origin
        # The factory canonicalizes the id: an alias in another case names this repository's worktree.
        self.path = repository_worktrees_root(data_dir, repository_id) / "discover"
        self.active = 0
        self._lock = asyncio.Lock()

    async def prepare(self, base_branch: str, log: Log) -> None:
        """Creates the worktree if missing; otherwise refreshes it unless another turn is running."""
        async with self._lock:
            if not (self.path / ".git").exists():
                await self._fetch(base_branch, log)
                await self._create(base_branch, log)
            elif self.active == 0:
                if await self._fetch(base_branch, log):
                    await self._checkout(base_branch, log)
            else:
                await log("system", "Discover worktree in use by another turn; reading the current version\n")

    @contextlib.asynccontextmanager
    async def turn(self) -> AsyncIterator[None]:
        async with self._lock:
            self.active += 1
        try:
            yield
        finally:
            async with self._lock:
                self.active -= 1

    async def _fetch(self, base_branch: str, log: Log) -> bool:
        code, out = await run_capture(["git", "fetch", "--quiet", "origin", base_branch], self.origin)
        if code != 0:
            await log("system", f"⚠ git fetch origin {base_branch} failed; using the local version: {out}\n")
        return code == 0

    async def _start_point(self, base_branch: str) -> str | None:
        for start in (f"origin/{base_branch}", base_branch):
            code, _ = await run_capture(["git", "rev-parse", "--verify", "--quiet", f"{start}^{{commit}}"], self.origin)
            if code == 0:
                return start
        return None

    async def _create(self, base_branch: str, log: Log) -> None:
        start = await self._start_point(base_branch)
        if start is None:
            raise DiscoverWorktreeError(f"Cannot create the discover worktree: branch '{base_branch}' not found")
        # A worktree directory deleted by hand leaves a stale registration that blocks `worktree add`.
        await run_capture(["git", "worktree", "prune"], self.origin)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        code, out = await run_capture(["git", "worktree", "add", "--detach", str(self.path), start], self.origin)
        if code != 0:
            raise DiscoverWorktreeError(f"Cannot create the discover worktree at {self.path}: {out}")
        await log("system", f"Discover worktree created at {self.path} ({start})\n")

    async def _checkout(self, base_branch: str, log: Log) -> None:
        start = await self._start_point(base_branch)
        if start is None:
            await log("system", f"⚠ Branch '{base_branch}' not found; using the current version\n")
            return
        code, out = await run_capture(["git", "checkout", "--quiet", "--detach", "--force", start], self.path)
        if code != 0:
            await log("system", f"⚠ Could not update the discover worktree; using the current version: {out}\n")
