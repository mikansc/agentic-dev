"""The clone a dispatch asks for (epic 3a00a718, D4, D9, RF-06 to RF-09, RF-21, RNF-02): one request per project and
owner, awaiting the confirmation on the least busy machine; CLONE_REQUEST only after the confirmation."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CloneRequest, CloneStatus, Project, Runner
from app.models.enums import JobKind
from app.services import clones
from app.services.connection_manager import ActiveJob, ConnectionManager, RunnerConnection
from app.services.errors import ConflictError, NoRunnerError, PermissionDeniedError
from tests.conftest import get_user, issue, make_project, make_user, run_db


class _Socket:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, data: Any) -> None:
        self.sent.append(data)

    async def close(self, code: int = 1000, reason: str | None = None) -> None:
        pass


def _machine(
    connections: ConnectionManager, name: str, owner_id: uuid.UUID | None = None, *, busy: int = 0
) -> RunnerConnection:
    """A machine row of `owner_id` (the admin by default) online in `connections`, without the project's clone."""
    owner = owner_id or get_user().id
    token_id, _ = issue(owner, scope="runner")

    async def work(session: AsyncSession) -> Runner:
        runner = Runner(
            owner_id=owner, token_id=uuid.UUID(token_id), name=name, system_info={"root_dir": "/code"}, online=True
        )
        session.add(runner)
        await session.flush()
        return runner

    runner = run_db(work)
    conn = RunnerConnection(socket=_Socket(), runner_id=runner.id, owner_id=owner, token_id=runner.token_id, name=name)
    for _ in range(busy):
        conn.active_jobs[uuid.uuid4()] = ActiveJob(JobKind.CARD, uuid.uuid4())
    run_db(lambda _: connections.add_runner(conn))
    return conn


def _sent(conn: RunnerConnection) -> list[dict[str, Any]]:
    socket = conn.socket
    assert isinstance(socket, _Socket)
    return socket.sent


def _open(connections: ConnectionManager, project: dict[str, Any], owner_id: uuid.UUID | None = None) -> tuple[CloneRequest | None, bool]:
    owner = owner_id or get_user().id
    return run_db(lambda session: clones.open_for_dispatch(session, owner, uuid.UUID(project["id"]), connections))


def _project(project: dict[str, Any]) -> Project:
    async def work(session: AsyncSession) -> Project:
        found = await session.get(Project, uuid.UUID(project["id"]))
        assert found is not None
        return found

    return run_db(work)


def _confirm(
    connections: ConnectionManager, project: dict[str, Any], request_id: uuid.UUID, runner_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
) -> CloneRequest:
    user = user_id or get_user().id

    async def work(session: AsyncSession) -> CloneRequest:
        found = await session.get(Project, uuid.UUID(project["id"]))
        assert found is not None
        return await clones.confirm(session, user, found, request_id, runner_id, connections)

    return run_db(work)


def _refuse(project: dict[str, Any], request_id: uuid.UUID, user_id: uuid.UUID | None = None) -> CloneRequest:
    user = user_id or get_user().id

    async def work(session: AsyncSession) -> CloneRequest:
        found = await session.get(Project, uuid.UUID(project["id"]))
        assert found is not None
        return await clones.refuse(session, user, found, request_id)

    return run_db(work)


def test_no_machine_online_opens_no_request(client: TestClient) -> None:
    assert _open(ConnectionManager(), make_project(client)) == (None, False)


def test_the_request_waits_on_the_least_busy_machine_and_is_shared(client: TestClient) -> None:
    connections, project = ConnectionManager(), make_project(client)
    busy = _machine(connections, "busy", busy=1)
    idle = _machine(connections, "idle")
    request, created = _open(connections, project)
    assert created and request is not None
    assert request.status == CloneStatus.AWAITING_CONFIRMATION and request.runner_id == idle.runner_id
    # The items that follow wait on the same request (D4, RF-21).
    again, created_again = _open(connections, project)
    assert again is not None and (again.id, created_again) == (request.id, False)
    # Nothing reaches a machine before the confirmation (RF-09).
    assert _sent(busy) == _sent(idle) == []


def test_the_confirmation_lists_the_machines_with_the_least_busy_pre_selected(client: TestClient) -> None:
    connections, project = ConnectionManager(), make_project(client, repo_url="https://github.com/acme/Demo")
    busy = _machine(connections, "busy", busy=1)
    idle = _machine(connections, "idle")
    request, _ = _open(connections, project)
    assert request is not None
    found = _project(project)
    read = run_db(lambda session: clones.confirmation(session, request, found, connections))
    assert read is not None
    assert read.repo == "acme/Demo" and read.runner_id == idle.runner_id
    assert [(m.runner_name, m.path, m.slot_jobs) for m in read.machines] == [
        ("busy", "/code/Demo", 1),
        ("idle", "/code/Demo", 0),
    ]
    assert busy.runner_id in {m.runner_id for m in read.machines}


def test_confirming_clones_only_on_the_chosen_machine_once(client: TestClient) -> None:
    connections, project = ConnectionManager(), make_project(client)
    first = _machine(connections, "first")
    chosen = _machine(connections, "chosen", busy=1)
    request, _ = _open(connections, project)
    assert request is not None and request.runner_id == first.runner_id
    confirmed = _confirm(connections, project, request.id, chosen.runner_id)
    assert confirmed.status == CloneStatus.PENDING and confirmed.runner_id == chosen.runner_id
    assert [m["type"] for m in _sent(chosen)] == ["CLONE_REQUEST"] and _sent(first) == []
    assert _sent(chosen)[0]["request_id"] == str(request.id)
    # The first confirmation wins: another tab confirming again sends nothing (D9).
    assert _confirm(connections, project, request.id, first.runner_id).runner_id == chosen.runner_id
    assert len(_sent(chosen)) == 1 and _sent(first) == []
    with pytest.raises(ConflictError):
        _refuse(project, request.id)


def test_refusing_ends_the_request_and_a_new_dispatch_opens_another(client: TestClient) -> None:
    connections, project = ConnectionManager(), make_project(client)
    machine = _machine(connections, "laptop")
    request, _ = _open(connections, project)
    assert request is not None
    refused = _refuse(project, request.id)
    assert refused.status == CloneStatus.REFUSED and refused.message == clones.REFUSED_MESSAGE
    assert _refuse(project, request.id).status == CloneStatus.REFUSED
    with pytest.raises(ConflictError):
        _confirm(connections, project, request.id)
    assert _sent(machine) == []
    # A retry of the failed items opens a new request (RF-08).
    reopened, created = _open(connections, project)
    assert created and reopened is not None and reopened.id != request.id


def test_another_user_can_neither_confirm_nor_refuse(client: TestClient) -> None:
    connections, project = ConnectionManager(), make_project(client)
    machine = _machine(connections, "laptop")
    request, _ = _open(connections, project)
    assert request is not None
    other = make_user()
    with pytest.raises(PermissionDeniedError):
        _confirm(connections, project, request.id, user_id=other.id)
    with pytest.raises(PermissionDeniedError):
        _refuse(project, request.id, user_id=other.id)
    # Nor pick their own machine for it (RNF-02).
    theirs = _machine(connections, "theirs", other.id)
    with pytest.raises(PermissionDeniedError):
        _confirm(connections, project, request.id, theirs.runner_id)
    assert _sent(machine) == _sent(theirs) == []
    # Each owner has their own request: a colleague's dispatch never waits on mine.
    mine, _ = _open(connections, project)
    their_request, created = _open(connections, project, other.id)
    assert created and their_request is not None and mine is not None and their_request.id != mine.id
    assert their_request.runner_id == theirs.runner_id


def test_an_offline_machine_cannot_confirm(client: TestClient) -> None:
    connections, project = ConnectionManager(), make_project(client)
    machine = _machine(connections, "laptop")
    request, _ = _open(connections, project)
    assert request is not None
    run_db(lambda _: connections.remove_runner(machine))
    with pytest.raises(NoRunnerError):
        _confirm(connections, project, request.id)


def test_a_machine_that_got_the_clone_meanwhile_ends_the_request_without_cloning(client: TestClient) -> None:
    connections, project = ConnectionManager(), make_project(client)
    machine = _machine(connections, "laptop")
    request, _ = _open(connections, project)
    assert request is not None
    machine.repositories = frozenset({uuid.UUID(project["repositories"][0]["id"])})
    assert _confirm(connections, project, request.id).status == CloneStatus.SUCCEEDED
    assert _sent(machine) == []
