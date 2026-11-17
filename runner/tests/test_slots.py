import asyncio

import pytest

from agentic_runner.slots import SlotLimiter


async def settle() -> None:
    """Lets every ready task run until it blocks again."""
    for _ in range(5):
        await asyncio.sleep(0)


class Jobs:
    """Tasks that hold a slot until their own event is set, recording how many ran at once."""

    def __init__(self, slots: SlotLimiter) -> None:
        self.slots = slots
        self.inside: set[int] = set()
        self.peak = 0
        self.done: dict[int, asyncio.Event] = {}

    def start(self, n: int) -> asyncio.Task[None]:
        self.done[n] = asyncio.Event()
        return asyncio.create_task(self._run(n))

    async def _run(self, n: int) -> None:
        async with self.slots:
            self.inside.add(n)
            self.peak = max(self.peak, len(self.inside))
            try:
                await self.done[n].wait()
            finally:
                self.inside.discard(n)


async def test_cancelled_holder_frees_its_slot_for_a_waiter() -> None:
    slots = SlotLimiter()
    jobs = Jobs(slots)
    first, second = jobs.start(0), jobs.start(1)
    await settle()
    assert jobs.inside == {0} and slots.active == 1
    first.cancel()
    await settle()
    assert first.cancelled() and jobs.inside == {1} and slots.active == 1
    jobs.done[1].set()
    await second
    assert slots.active == 0


async def test_holder_cancelled_again_while_releasing_still_frees_its_slot() -> None:
    slots = SlotLimiter()
    jobs = Jobs(slots)
    task = jobs.start(0)
    await settle()
    task.cancel()
    await asyncio.sleep(0)
    task.cancel()  # a second JOB_CANCEL (or shutdown) while the slot is being released
    await settle()
    assert task.cancelled() and slots.active == 0


async def test_starts_with_limit_one() -> None:
    slots = SlotLimiter()
    assert (slots.limit, slots.active) == (1, 0)


async def test_limit_is_respected_with_concurrent_jobs() -> None:
    slots = SlotLimiter(2)
    jobs = Jobs(slots)
    tasks = [jobs.start(n) for n in range(5)]
    await settle()
    assert len(jobs.inside) == 2 and slots.active == 2
    for n in range(5):
        jobs.done[n].set()
    await asyncio.gather(*tasks)
    assert jobs.peak == 2 and slots.active == 0


async def test_raising_the_limit_releases_waiters() -> None:
    slots = SlotLimiter()
    jobs = Jobs(slots)
    tasks = [jobs.start(n) for n in range(3)]
    await settle()
    assert jobs.inside == {0}
    await slots.set_limit(3)
    await settle()
    assert jobs.inside == {0, 1, 2}
    for event in jobs.done.values():
        event.set()
    await asyncio.gather(*tasks)


async def test_lowering_the_limit_keeps_running_jobs_and_blocks_new_ones() -> None:
    slots = SlotLimiter(3)
    jobs = Jobs(slots)
    tasks = [jobs.start(n) for n in range(3)]
    await settle()
    await slots.set_limit(1)
    tasks.append(jobs.start(3))
    await settle()
    # Nobody inside is interrupted (FR-016); the new job waits.
    assert jobs.inside == {0, 1, 2} and not tasks[0].done()
    jobs.done[0].set()
    await settle()
    assert 3 not in jobs.inside  # 2 still inside, limit is 1
    jobs.done[1].set()
    await settle()
    assert 3 not in jobs.inside
    jobs.done[2].set()
    await settle()
    assert jobs.inside == {3}
    jobs.done[3].set()
    await asyncio.gather(*tasks)
    assert jobs.peak == 3 and slots.active == 0


async def test_cancelling_a_waiter_does_not_leak_a_slot() -> None:
    slots = SlotLimiter()
    jobs = Jobs(slots)
    first = jobs.start(0)
    waiter = jobs.start(1)
    third = jobs.start(2)
    await settle()
    waiter.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiter
    assert slots.active == 1
    jobs.done[0].set()
    await settle()
    # The freed slot goes to the next waiter, not to the cancelled one.
    assert jobs.inside == {2}
    jobs.done[2].set()
    await asyncio.gather(first, third)
    assert slots.active == 0


async def test_cancelling_a_job_inside_frees_its_slot() -> None:
    slots = SlotLimiter()
    jobs = Jobs(slots)
    first = jobs.start(0)
    second = jobs.start(1)
    await settle()
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first
    await settle()
    assert jobs.inside == {1}
    jobs.done[1].set()
    await second
    assert slots.active == 0


async def test_invalid_limits_are_rejected() -> None:
    with pytest.raises(ValueError):
        SlotLimiter(0)
    with pytest.raises(ValueError):
        await SlotLimiter().set_limit(0)
