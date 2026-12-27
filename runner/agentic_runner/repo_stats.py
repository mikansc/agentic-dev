"""Size on disk of the projects' clones, measured in the background and sent as REPO_STATS (v9, D13).

Walking a large clone takes a while, so it runs in a thread, off the message loop (RF-31). Requests for a
project measured right now are coalesced: however many arrive meanwhile, one more measurement follows
(RF-32). A failed measurement sends nothing, so the cloud keeps the last value (RF-33).

The reported `size_bytes` is the total: the clone (at `<root>/<repo>`, or in the renamed folder found by
`origin`) plus the project's worktrees at
`<data_dir>/worktrees/<project_id>` (v11, epic 2866c246, D13); `worktrees_size_bytes` carries their share.
A missing worktrees folder counts as zero. The clone's real folder goes as `path`, so the cloud shows the
folder even when it was renamed outside the platform (#256).

Each measurement also reports the clone's checkout (`dirty`, `branch`; RF-29), which the project settings show as
an informative warning. When git cannot read it, the fields are left out and the size still goes.
"""

import asyncio
import contextlib
import logging
import os
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agentic_runner.ids import canonical_repository_id, repository_worktrees_root
from agentic_runner.tools import git

logger = logging.getLogger(__name__)

Send = Callable[[dict[str, Any]], Awaitable[None]]
Inspect = Callable[[Path], Awaitable[dict[str, Any]]]


def directory_size(path: Path) -> int:
    """Bytes the folder takes on disk (allocated blocks, as `du`), symlinks not followed. Files that vanish
    during the walk are skipped; a missing folder raises."""
    if not path.is_dir():
        raise FileNotFoundError(f"{path} is not a directory")
    total = 0
    for folder, _, files in os.walk(path, followlinks=False):
        for name in files:
            try:
                st = os.lstat(os.path.join(folder, name))
            except FileNotFoundError:
                continue
            blocks = getattr(st, "st_blocks", None)
            total += blocks * 512 if blocks is not None else st.st_size
    return total


async def clone_checkout(path: Path) -> dict[str, Any]:
    """`dirty` (anything in `git status --porcelain`) and `branch` (None on a detached HEAD) of the clone;
    empty when git cannot read it."""
    try:
        dirty = not await git.is_clean(path)
    except (git.GitError, OSError) as exc:
        logger.warning("Checkout of %s not read: %s", path, exc)
        return {}
    return {"dirty": dirty, "branch": await git.current_branch(path)}


class SizeMeter:
    def __init__(
        self,
        send: Send,
        measure: Callable[[Path], int] = directory_size,
        inspect: Inspect = clone_checkout,
        *,
        data_dir: Path | None = None,
    ) -> None:
        self.send = send
        self.measure = measure
        self.inspect = inspect
        # Folder holding the projects' worktrees (`<data_dir>/worktrees/<project_id>`); None measures the
        # clone alone (unit tests and callers not tied to a data folder).
        self.data_dir = data_dir
        self._running: dict[str, asyncio.Task[None]] = {}
        # The next measurement of a project requested while one runs (one slot: requests coalesce).
        self._pending: dict[str, Path] = {}

    def request(self, repository_id: str, path: Path) -> None:
        """Measures `path` for the repository; the id is canonicalized, so aliases coalesce into one measurement."""
        repository_id = canonical_repository_id(repository_id)
        if repository_id in self._running:
            self._pending[repository_id] = path
            return
        self._running[repository_id] = asyncio.create_task(
            self._measure(repository_id, path), name=f"size-{repository_id}"
        )

    def cancel(self, repository_id: str) -> None:
        """Stops the measurement of a repository whose clone is being deleted (v11/v16): nothing more is sent for it.

        The id is canonicalized first, so cancelling with an alias stops the measurement started with the
        canonical id (R3). An invalid id has no measurement to cancel and is only logged."""
        try:
            repository_id = canonical_repository_id(repository_id)
        except ValueError:
            logger.warning("Ignoring size cancellation of invalid repository_id %r", repository_id)
            return
        self._pending.pop(repository_id, None)
        task = self._running.pop(repository_id, None)
        if task is not None:
            task.cancel()

    async def wait(self) -> None:
        """Until every requested measurement ended (tests, shutdown)."""
        while self._running:
            await asyncio.gather(*self._running.values(), return_exceptions=True)

    async def shutdown(self) -> None:
        self._pending.clear()
        tasks = list(self._running.values())
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task

    async def _measure(self, repository_id: str, path: Path) -> None:
        try:
            current: Path | None = path
            while current is not None:
                await self._measure_once(repository_id, current)
                current = self._pending.pop(repository_id, None)
        finally:
            self._running.pop(repository_id, None)

    async def _measure_once(self, repository_id: str, path: Path) -> None:
        try:
            clone_size = await asyncio.to_thread(self.measure, path)
            worktrees_size = await asyncio.to_thread(self._worktrees_size, repository_id)
        except OSError as exc:
            logger.warning("Size of %s (repository %s) not measured, keeping the last one: %s", path, repository_id, exc)
            return
        measured_at = datetime.now(UTC).isoformat()
        checkout = await self.inspect(path)
        size = clone_size + (worktrees_size or 0)
        logger.info(
            "Size of %s (repository %s): %d bytes, worktrees %s %s", path, repository_id, size, worktrees_size, checkout
        )
        payload: dict[str, Any] = {
            "type": "REPO_STATS",
            "repository_id": repository_id,
            "size_bytes": size,
            "measured_at": measured_at,
            "path": str(path),
            **checkout,
        }
        if worktrees_size is not None:
            payload["worktrees_size_bytes"] = worktrees_size
        await self.send(payload)

    def _worktrees_size(self, repository_id: str) -> int | None:
        """Bytes of `<data_dir>/worktrees/<repository_id>`, zero when the folder does not exist yet; None when
        this meter does not know a data folder."""
        if self.data_dir is None:
            return None
        path = repository_worktrees_root(self.data_dir, repository_id)
        if not path.is_dir():
            return 0
        return self.measure(path)
