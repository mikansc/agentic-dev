"""ConnectionManager v8: one session per machine, indexed by runner and owner, serving many projects (D5, D17)."""

import uuid
from typing import Any

from app.models.enums import JobKind
from app.services.connection_manager import ActiveJob, ConnectionManager, RunnerConnection


class _NullSocket:
    async def send_json(self, data: Any) -> None:
        pass

    async def close(self, code: int = 1000, reason: str | None = None) -> None:
        pass


def _conn(*projects: uuid.UUID, owner: uuid.UUID | None = None, runner: uuid.UUID | None = None) -> RunnerConnection:
    return RunnerConnection(
        socket=_NullSocket(),
        runner_id=runner or uuid.uuid4(),
        owner_id=owner or uuid.uuid4(),
        token_id=uuid.uuid4(),
        name="m",
        projects=frozenset(projects),
    )


async def test_one_session_serves_many_projects() -> None:
    a, b = uuid.uuid4(), uuid.uuid4()
    manager = ConnectionManager()
    conn = _conn(a, b)
    await manager.add_runner(conn)
    assert manager.runners_for(a) == [conn] and manager.runners_for(b) == [conn]
    assert manager.has_runner(a) and not manager.has_runner(uuid.uuid4())
    assert manager.get_runner(conn.runner_id) is conn


async def test_machines_are_indexed_by_owner() -> None:
    owner = uuid.uuid4()
    manager = ConnectionManager()
    laptop, desktop, other = _conn(owner=owner), _conn(owner=owner), _conn()
    for conn in (laptop, desktop, other):
        await manager.add_runner(conn)
    assert set(map(id, manager.runners_of(owner))) == {id(laptop), id(desktop)}
    assert await manager.remove_runner(laptop) is True
    assert manager.runners_of(owner) == [desktop]
    assert await manager.remove_runner(desktop) is True
    assert manager.runners_of(owner) == []


async def test_reconnect_of_the_same_machine_replaces_the_session() -> None:
    runner_id, project = uuid.uuid4(), uuid.uuid4()
    manager = ConnectionManager()
    old = _conn(project, runner=runner_id)
    new = _conn(project, runner=runner_id, owner=old.owner_id)
    assert await manager.add_runner(old) is None
    assert await manager.add_runner(new) is old
    assert manager.runners_for(project) == [new]
    # The old socket's cleanup must not drop the new session.
    assert await manager.remove_runner(old) is False
    assert manager.runners_for(project) == [new]


async def test_find_job_ignores_the_served_projects() -> None:
    manager = ConnectionManager()
    conn = _conn()
    job = uuid.uuid4()
    conn.active_jobs[job] = ActiveJob(JobKind.CARD, uuid.uuid4())
    await manager.add_runner(conn)
    assert manager.find_job(job) is conn
    assert manager.find_job(uuid.uuid4()) is None


# ---------- dispatch among the requester's machines (AD-137, D1, D5, D17) ----------


async def test_jobs_never_go_to_a_colleagues_machine() -> None:
    project = uuid.uuid4()
    manager = ConnectionManager()
    mine, theirs = _conn(project), _conn(project)
    for conn in (mine, theirs):
        await manager.add_runner(conn)
    assert manager.pick_runner(mine.owner_id, project) is mine
    assert manager.pick_runner(theirs.owner_id, project) is theirs
    assert manager.pick_runner(uuid.uuid4(), project) is None
    assert manager.has_runner_for(mine.owner_id, project)
    assert not manager.has_runner_for(uuid.uuid4(), project)


async def test_a_machine_without_the_clone_never_takes_the_projects_jobs() -> None:
    project = uuid.uuid4()
    owner = uuid.uuid4()
    manager = ConnectionManager()
    with_clone = _conn(project, owner=owner)
    without_clone = _conn(owner=owner)
    for conn in (with_clone, without_clone):
        await manager.add_runner(conn)
    # The machine with the clone takes the project's jobs, even when it is not the least busy.
    assert manager.pick_runner(owner, project) is with_clone
    with_clone.max_parallel = 1
    with_clone.active_jobs[uuid.uuid4()] = ActiveJob(JobKind.CARD, uuid.uuid4())
    # Full: the job waits for a slot there, it never goes to the machine without the clone (epic 3a00a718, D1).
    assert manager.pick_runner(owner, project) is None
    # A project no machine clones has no candidate: the item waits for a clone (D1).
    other = uuid.uuid4()
    assert manager.candidates(owner, other) == []
    assert manager.pick_runner(owner, other) is None
    # Epic jobs and discover turns keep the former fallback until the next card of the epic.
    assert manager.pick_runner(owner, other, any_machine=True) is without_clone
    assert manager.has_runner_for(owner, other, any_machine=True)


async def test_needs_clone_tells_a_machine_without_the_clone_from_no_machine() -> None:
    project, owner = uuid.uuid4(), uuid.uuid4()
    manager = ConnectionManager()
    # No machine online: `queued`, not a clone to ask for (RF-02).
    assert not manager.needs_clone(owner, project)
    without_clone = _conn(owner=owner)
    await manager.add_runner(without_clone)
    assert manager.needs_clone(owner, project)
    # A colleague's machine never counts (RNF-02), nor a request without an owner.
    assert not manager.needs_clone(uuid.uuid4(), project)
    assert not manager.needs_clone(None, project)
    # Draining for a `stop`, the machine takes no job: back to `queued` (D9).
    without_clone.draining = True
    assert not manager.needs_clone(owner, project)
    without_clone.draining = False
    with_clone = _conn(project, owner=owner)
    await manager.add_runner(with_clone)
    assert not manager.needs_clone(owner, project)


async def test_the_least_busy_machine_with_the_clone_takes_the_job() -> None:
    project, owner = uuid.uuid4(), uuid.uuid4()
    manager = ConnectionManager()
    busy, idle = _conn(project, owner=owner), _conn(project, owner=owner)
    busy.max_parallel = idle.max_parallel = 1
    busy.active_jobs[uuid.uuid4()] = ActiveJob(JobKind.CARD, uuid.uuid4())
    for conn in (busy, idle):
        await manager.add_runner(conn)
    assert manager.pick_runner(owner, project) is idle
    idle.active_jobs[uuid.uuid4()] = ActiveJob(JobKind.CARD, uuid.uuid4())
    # Both machines are at their limit: no free slot.
    assert manager.pick_runner(owner, project) is None


async def test_a_full_machine_is_skipped_even_when_it_is_less_busy() -> None:
    project, owner = uuid.uuid4(), uuid.uuid4()
    manager = ConnectionManager()
    full, free = _conn(project, owner=owner), _conn(project, owner=owner)
    full.max_parallel = 1
    full.active_jobs[uuid.uuid4()] = ActiveJob(JobKind.EPIC)
    for conn in (full, free):
        await manager.add_runner(conn)
    assert manager.pick_runner(owner, project) is free


async def test_a_queued_card_waits_for_a_machine_with_the_clone() -> None:
    project, owner = uuid.uuid4(), uuid.uuid4()
    manager = ConnectionManager()
    without_clone = _conn(owner=owner)
    await manager.add_runner(without_clone)
    # The clone-less machine takes no job of the project and makes no `queued` card leave the queue (D1, D17).
    assert manager.pick_runner(owner, project) is None
    assert not manager.has_runner_for(owner, project)
    with_clone = _conn(project, owner=owner)
    await manager.add_runner(with_clone)
    assert manager.has_runner_for(owner, project)
    assert not manager.has_runner_for(uuid.uuid4(), project)


async def test_discover_turns_ignore_the_slot_limit() -> None:
    project, owner = uuid.uuid4(), uuid.uuid4()
    manager = ConnectionManager()
    full = _conn(project, owner=owner)
    full.max_parallel = 1
    full.active_jobs[uuid.uuid4()] = ActiveJob(JobKind.CARD, uuid.uuid4())
    await manager.add_runner(full)
    assert manager.pick_runner(owner, project) is None
    assert manager.pick_runner(owner, project, slots=False) is full


async def test_a_draining_machine_takes_no_new_job() -> None:
    project, owner = uuid.uuid4(), uuid.uuid4()
    manager = ConnectionManager()
    draining, other = _conn(project, owner=owner), _conn(project, owner=owner)
    for conn in (draining, other):
        await manager.add_runner(conn)
    draining.draining = True
    # `stop` waits for the draining machine's jobs: new ones go to the owner's other machine (D9).
    assert manager.pick_runner(owner, project) is other
    assert manager.pick_runner(owner, project, slots=False) is other
    await manager.remove_runner(other)
    # Its only machine is draining: the card stays `queued`, not `waiting_slot`, and no queue drains to it.
    assert manager.pick_runner(owner, project) is None
    assert manager.pick_runner(owner, project, slots=False) is None
    assert not manager.has_runner_for(owner, project)
    # Still online: the browsers of the project still see it while its jobs finish.
    assert manager.runners_for(project) == [draining]
