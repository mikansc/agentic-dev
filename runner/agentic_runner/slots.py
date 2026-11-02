"""Resizable limit of card and stage jobs running at once on this runner (research R11).

The backend already picks a runner with a free slot; this limiter is the runner-side guard and
follows the project's `max_parallel` at run time (RUNNER_REGISTERED, RUNNER_CONFIG). It starts at 1
until the first RUNNER_REGISTERED. Lowering the limit never interrupts a job already inside: new
jobs wait until enough of them finish (FR-016). `asyncio.Semaphore` can't be resized, hence the
`asyncio.Condition`. A waiter cancelled before getting a slot takes nothing (R25).
"""

import asyncio
from types import TracebackType


class SlotLimiter:
    def __init__(self, limit: int = 1) -> None:
        if limit < 1:
            raise ValueError("limit must be at least 1")
        self._limit = limit
        self._active = 0
        self._condition = asyncio.Condition()

    @property
    def limit(self) -> int:
        return self._limit

    @property
    def active(self) -> int:
        return self._active

    async def acquire(self) -> None:
        """Waits for a free slot and takes it. Cancellation while waiting leaves the count untouched."""
        async with self._condition:
            await self._condition.wait_for(lambda: self._active < self._limit)
            self._active += 1

    async def release(self) -> None:
        # The slot is freed before any await, so a second cancellation here can't leak it.
        if self._active <= 0:
            raise RuntimeError("release() without a matching acquire()")
        self._active -= 1
        await asyncio.shield(self._wake_waiters())

    async def set_limit(self, limit: int) -> None:
        """Applies a new limit; a larger one wakes up as many waiters as it frees slots."""
        if limit < 1:
            raise ValueError("limit must be at least 1")
        self._limit = limit
        await asyncio.shield(self._wake_waiters())

    async def _wake_waiters(self) -> None:
        # notify_all, not notify: a waiter cancelled right after being woken would swallow a single notify.
        async with self._condition:
            self._condition.notify_all()

    async def __aenter__(self) -> "SlotLimiter":
        await self.acquire()
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        await self.release()
