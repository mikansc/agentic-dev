"""Size on disk of the projects' clones, measured in the background and sent as REPO_STATS (v9, D13).

Walking a large clone takes a while, so it runs in a thread, off the message loop (RF-31). Requests for a
project measured right now are coalesced: however many arrive meanwhile, one more measurement follows
(RF-32). A failed measurement sends nothing, so the cloud keeps the last value (RF-33).
"""

import asyncio
import contextlib
import logging
import os
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

Send = Callable[[dict[str, Any]], Awaitable[None]]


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


class SizeMeter:
    def __init__(self, send: Send, measure: Callable[[Path], int] = directory_size) -> None:
        self.send = send
        self.measure = measure
        self._running: dict[str, asyncio.Task[None]] = {}
        # The next measurement of a project requested while one runs (one slot: requests coalesce).
        self._pending: dict[str, Path] = {}

    def request(self, project_id: str, path: Path) -> None:
        if project_id in self._running:
            self._pending[project_id] = path
            return
        self._running[project_id] = asyncio.create_task(self._measure(project_id, path), name=f"size-{project_id}")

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

    async def _measure(self, project_id: str, path: Path) -> None:
        try:
            current: Path | None = path
            while current is not None:
                await self._measure_once(project_id, current)
                current = self._pending.pop(project_id, None)
        finally:
            self._running.pop(project_id, None)

    async def _measure_once(self, project_id: str, path: Path) -> None:
        try:
            size = await asyncio.to_thread(self.measure, path)
        except OSError as exc:
            logger.warning("Size of %s (project %s) not measured, keeping the last one: %s", path, project_id, exc)
            return
        logger.info("Size of %s (project %s): %d bytes", path, project_id, size)
        await self.send(
            {
                "type": "REPO_STATS",
                "project_id": project_id,
                "size_bytes": size,
                "measured_at": datetime.now(UTC).isoformat(),
            }
        )
