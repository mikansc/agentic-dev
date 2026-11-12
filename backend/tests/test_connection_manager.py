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
