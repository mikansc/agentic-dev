"""ConnectionManager v8: one session per machine, indexed by runner and owner, serving many projects (D5, D17)."""

import asyncio
import uuid
from typing import Any

import pytest

from app.models.enums import JobKind
from app.schemas.ws_messages import CloneDeleteResult, CloneDeleteStatus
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


def _result(request_id: uuid.UUID, project_id: uuid.UUID, status: CloneDeleteStatus = "deleted") -> CloneDeleteResult:
    return CloneDeleteResult(
        type="CLONE_DELETE_RESULT", request_id=request_id, project_id=project_id, status=status
    )


# ---------- CLONE_DELETE correlation and manual deletion mark (epic 2866c246, D1, D2) ----------


def test_clone_delete_is_supported_from_protocol_11() -> None:
    conn = _conn()
    assert conn.protocol_version == 9
    for version, supported in ((9, False), (10, False), (11, True), (12, True)):
        conn.protocol_version = version
        assert conn.supports_clone_delete is supported


def test_active_job_records_its_project() -> None:
    project = uuid.uuid4()
    job = ActiveJob(JobKind.CARD, uuid.uuid4(), project_id=project)
    assert job.project_id == project
    assert ActiveJob(JobKind.EPIC).project_id is None


async def test_clone_delete_result_resolves_the_reserved_future() -> None:
    manager = ConnectionManager()
    conn = _conn()
    await manager.add_runner(conn)
    project, request_id = uuid.uuid4(), uuid.uuid4()
    future = manager.reserve_clone_delete(conn, project, request_id)
    assert not future.done()
    # One request id, one waiter: reserving it twice is a programming error, not an overwrite.
    with pytest.raises(ValueError):
        manager.reserve_clone_delete(conn, project, request_id)
    result = _result(request_id, project)
    assert manager.resolve_clone_delete(conn, result) is True
    assert await future is result
    # A second result for the same id is orphaned, not an error.
    assert manager.resolve_clone_delete(conn, result) is False


async def test_a_result_from_another_machine_or_an_unknown_id_is_discarded() -> None:
    manager = ConnectionManager()
    conn, other = _conn(), _conn()
    for machine in (conn, other):
        await manager.add_runner(machine)
    project, request_id = uuid.uuid4(), uuid.uuid4()
    future = manager.reserve_clone_delete(conn, project, request_id)
    result = _result(request_id, project)
    # Another machine cannot resolve (or steal) the request; the id alone is not enough (ADR D2).
    assert manager.resolve_clone_delete(other, result) is False
    assert not future.done()
    assert manager.resolve_clone_delete(conn, _result(uuid.uuid4(), project)) is False
    assert not future.done()
    assert manager.resolve_clone_delete(conn, result) is True
    assert await future is result


async def test_a_result_for_another_project_is_discarded_and_keeps_the_reservation() -> None:
    manager = ConnectionManager()
    conn = _conn()
    await manager.add_runner(conn)
    project, request_id = uuid.uuid4(), uuid.uuid4()
    future = manager.reserve_clone_delete(conn, project, request_id)
    # The id and machine match, but the result names another project: it must not resolve the waiter
    # (cross-tenant state confusion), and the reservation stays for the correlated result.
    assert manager.resolve_clone_delete(conn, _result(request_id, uuid.uuid4())) is False
    assert not future.done()
    result = _result(request_id, project)
    assert manager.resolve_clone_delete(conn, result) is True
    assert await future is result


async def test_a_result_after_the_timeout_is_discarded_without_error() -> None:
    manager = ConnectionManager()
    conn = _conn()
    await manager.add_runner(conn)
    project, request_id = uuid.uuid4(), uuid.uuid4()
    future = manager.reserve_clone_delete(conn, project, request_id)
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(future, 0.01)
    # The late result is dropped: no error, no waiter to wake.
    assert manager.resolve_clone_delete(conn, _result(request_id, project)) is False


async def test_forgetting_a_request_cancels_its_future() -> None:
    manager = ConnectionManager()
    conn = _conn()
    await manager.add_runner(conn)
    project, request_id = uuid.uuid4(), uuid.uuid4()
    future = manager.reserve_clone_delete(conn, project, request_id)
    manager.forget_clone_delete(request_id)
    assert future.cancelled()
    assert manager.resolve_clone_delete(conn, _result(request_id, project)) is False


async def test_one_manual_deletion_at_a_time_per_machine_and_project() -> None:
    manager = ConnectionManager()
    runner, project, other = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    assert manager.begin_clone_deletion(runner, project) is True
    assert manager.begin_clone_deletion(runner, project) is False
    # Another project of the same machine, or another machine, does not conflict.
    assert manager.begin_clone_deletion(runner, other) is True
    assert manager.begin_clone_deletion(uuid.uuid4(), project) is True
    manager.end_clone_deletion(runner, project)
    assert not manager.clone_deletion_in_progress(runner, project)
    assert manager.begin_clone_deletion(runner, project) is True


async def test_a_disconnect_drops_pending_deletions_and_marks() -> None:
    manager = ConnectionManager()
    conn = _conn()
    await manager.add_runner(conn)
    project, request_id = uuid.uuid4(), uuid.uuid4()
    future = manager.reserve_clone_delete(conn, project, request_id)
    manager.begin_clone_deletion(conn.runner_id, project)
    assert await manager.remove_runner(conn) is True
    assert future.cancelled()
    assert not manager.clone_deletion_in_progress(conn.runner_id, project)
    assert manager.resolve_clone_delete(conn, _result(request_id, project)) is False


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


async def test_broadcast_all_projects_sends_per_project_payload_and_drops_dead_sockets() -> None:
    from app.schemas.ws_messages import AgentsChanged

    class _RecordingSocket(_NullSocket):
        def __init__(self, *, fail: bool = False) -> None:
            self.sent: list[Any] = []
            self.fail = fail

        async def send_json(self, data: Any) -> None:
            if self.fail:
                raise RuntimeError("broken pipe")
            self.sent.append(data)

    proj_a, proj_b = uuid.uuid4(), uuid.uuid4()
    sock_a, sock_b, dead_b = _RecordingSocket(), _RecordingSocket(), _RecordingSocket(fail=True)
    manager = ConnectionManager()
    await manager.add_client(uuid.uuid4(), proj_a, sock_a)
    await manager.add_client(uuid.uuid4(), proj_b, sock_b)
    await manager.add_client(uuid.uuid4(), proj_b, dead_b)

    await manager.broadcast_all_projects(lambda pid: AgentsChanged(project_id=pid))

    assert sock_a.sent == [{"type": "AGENTS_CHANGED", "project_id": str(proj_a)}]
    assert sock_b.sent == [{"type": "AGENTS_CHANGED", "project_id": str(proj_b)}]
    assert dead_b not in manager._clients.get(proj_b, set())
