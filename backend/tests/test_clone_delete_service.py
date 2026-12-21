"""Manual deletion of a clone, at the service layer (epic 2866c246, D2, D3, D4).

The service validates ownership and the machine's state, sends CLONE_DELETE and waits for the correlated
result, maps every block to a structured DomainError and cleans the stored state on `deleted`/`not_found`.
"""

import asyncio
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CloneRequest, CloneStatus, Project, Runner, RunnerRepoStat
from app.models.enums import JobKind
from app.schemas.ws_messages import CloneDeleteResult
from app.services import clones
from app.services.connection_manager import ActiveJob, ConnectionManager, RunnerConnection
from app.services.errors import (
    CloneActiveJobsError,
    CloneConfirmNameMismatchError,
    CloneDeleteFailedError,
    CloneDeleteInProgressError,
    CloneDeleteTimeoutError,
    CloneGitPendingError,
    CloneInProgressError,
    CloneNotFoundError,
    NoRunnerError,
    NotFoundError,
    PermissionDeniedError,
    RunnerOutdatedError,
)
from tests.conftest import get_user, issue, make_project, make_user, repo_slug, run_db


class _DeleteSocket:
    """A machine socket that answers CLONE_DELETE synchronously (or schedules a disconnect), so the service's
    wait resolves on the same event loop without a real WebSocket."""

    def __init__(
        self,
        connections: ConnectionManager,
        responder: Callable[[dict[str, Any]], CloneDeleteResult | None] | None,
    ) -> None:
        self.connections = connections
        self.responder = responder
        self.sent: list[dict[str, Any]] = []
        self.conn: RunnerConnection | None = None

    async def send_json(self, data: Any) -> None:
        self.sent.append(data)
        if data.get("type") == "CLONE_DELETE" and self.responder is not None and self.conn is not None:
            result = self.responder(data)
            if result is not None:
                self.connections.resolve_clone_delete(self.conn, result)

    async def close(self, code: int = 1000, reason: str | None = None) -> None:
        pass


def _result(
    message: dict[str, Any],
    status: str,
    *,
    active_jobs: list[dict[str, Any]] | None = None,
    git_issues: list[dict[str, Any]] | None = None,
    detail: str | None = None,
) -> CloneDeleteResult:
    return CloneDeleteResult(
        type="CLONE_DELETE_RESULT",
        request_id=uuid.UUID(message["request_id"]),
        project_id=uuid.UUID(message["project_id"]),
        status=status,  # type: ignore[arg-type]
        active_jobs=active_jobs or [],
        git_issues=git_issues or [],
        message=detail,
    )


def _machine(
    connections: ConnectionManager,
    project: dict[str, Any],
    *,
    name: str = "laptop",
    protocol_version: int = 11,
    serves: bool = True,
    owner_id: uuid.UUID | None = None,
    responder: Callable[[dict[str, Any]], CloneDeleteResult | None] | None = None,
) -> tuple[Runner, RunnerConnection, _DeleteSocket]:
    """A machine row owned by the admin (or `owner_id`), online in `connections`, with the project's clone
    in its served set unless `serves=False`. The socket answers CLONE_DELETE through `responder`."""
    owner = owner_id or get_user().id
    token_id, _ = issue(owner, scope="runner")
    project_id = uuid.UUID(project["id"])
    repo_id = uuid.UUID(project["repositories"][0]["id"])

    async def create(session: AsyncSession) -> Runner:
        runner = Runner(
            owner_id=owner,
            token_id=uuid.UUID(token_id),
            name=name,
            system_info={
                "root_dir": "/home/dev/code",
                "repos": [repo_slug(project["repo_url"])],
                "projects": [str(project_id)] if serves else [],
                "repositories": [str(repo_id)] if serves else [],
            },
            online=True,
        )
        session.add(runner)
        await session.flush()
        return runner

    runner = run_db(create)
    socket = _DeleteSocket(connections, responder)
    conn = RunnerConnection(
        socket=socket,
        runner_id=runner.id,
        owner_id=owner,
        token_id=runner.token_id,
        name=name,
        projects=frozenset({project_id}) if serves else frozenset(),
        repositories=frozenset({repo_id}) if serves else frozenset(),
        protocol_version=protocol_version,
    )
    socket.conn = conn
    run_db(lambda _: connections.add_runner(conn))
    return runner, conn, socket


def _seed_stat(runner_id: uuid.UUID, project_or_repo_id: uuid.UUID) -> None:
    async def work(session: AsyncSession) -> None:
        from sqlalchemy import select

        from app.models import ProjectRepository

        repo_id = await session.scalar(
            select(ProjectRepository.id).where(ProjectRepository.project_id == project_or_repo_id).limit(1)
        )
        session.add(RunnerRepoStat(runner_id=runner_id, repository_id=repo_id or project_or_repo_id, size_bytes=5000))

    run_db(work)


def _delete(
    connections: ConnectionManager,
    project: dict[str, Any],
    runner_id: uuid.UUID,
    *,
    user_id: uuid.UUID | None = None,
    force: bool = False,
    confirm_name: str | None = None,
) -> Any:
    user = user_id or get_user().id

    async def work(session: AsyncSession) -> Any:
        found = await session.get(Project, uuid.UUID(project["id"]))
        assert found is not None
        return await clones.delete_clone(
            session,
            user,
            found,
            runner_id,
            force=force,
            confirm_name=confirm_name,
            connections=connections,
        )

    return run_db(work)


def _stored(runner_id: uuid.UUID, project_or_repo_id: uuid.UUID) -> tuple[Runner | None, RunnerRepoStat | None]:
    async def work(session: AsyncSession) -> tuple[Runner | None, RunnerRepoStat | None]:
        from sqlalchemy import select

        from app.models import ProjectRepository

        repo_id = await session.scalar(
            select(ProjectRepository.id).where(ProjectRepository.project_id == project_or_repo_id).limit(1)
        )
        return (
            await session.get(Runner, runner_id),
            await session.get(RunnerRepoStat, (runner_id, repo_id or project_or_repo_id)),
        )

    return run_db(work)


def test_deleted_cleans_the_state_and_returns_the_not_cloned_row(client: TestClient) -> None:
    project = make_project(client)
    connections = ConnectionManager()
    runner, conn, socket = _machine(
        connections, project, responder=lambda msg: _result(msg, "deleted")
    )
    project_id = uuid.UUID(project["id"])
    _seed_stat(runner.id, project_id)

    row = _delete(connections, project, runner.id)

    assert (row.cloned, row.can_clone, row.can_delete) == (False, True, False)
    assert row.repo_name == "demo" and row.path == "/home/dev/code/demo"
    assert socket.sent == [
        {
            "type": "CLONE_DELETE",
            "request_id": socket.sent[0]["request_id"],
            "project_id": project["repositories"][0]["id"],
            "repo_url": "https://github.com/acme/demo",
            "force": False,
        }
    ]
    stored_runner, stat = _stored(runner.id, project_id)
    assert stat is None
    assert stored_runner is not None
    assert stored_runner.system_info["projects"] == []
    assert stored_runner.system_info["repos"] == []
    assert conn.projects == frozenset()
    assert not connections.clone_deletion_in_progress(runner.id, project_id)
    assert connections.get_runner(runner.id) is conn


def test_not_found_also_cleans_the_stale_state(client: TestClient) -> None:
    project = make_project(client)
    connections = ConnectionManager()
    runner, conn, _ = _machine(connections, project, responder=lambda msg: _result(msg, "not_found"))
    project_id = uuid.UUID(project["id"])
    _seed_stat(runner.id, project_id)

    row = _delete(connections, project, runner.id)

    assert (row.cloned, row.can_clone) == (False, True)
    assert _stored(runner.id, project_id)[1] is None
    assert conn.projects == frozenset()


def test_blocked_git_pending_keeps_the_clone_and_carries_the_issues(client: TestClient) -> None:
    project = make_project(client)
    connections = ConnectionManager()
    issues = [
        {
            "path": "/home/dev/code/laptop",
            "scope": "clone",
            "dirty": True,
            "unpushed_branches": ["feature/x"],
            "stash_count": 2,
        }
    ]
    runner, conn, socket = _machine(
        connections,
        project,
        responder=lambda msg: _result(msg, "blocked_git_pending", git_issues=issues),
    )
    project_id = uuid.UUID(project["id"])
    _seed_stat(runner.id, project_id)

    with pytest.raises(CloneGitPendingError) as raised:
        _delete(connections, project, runner.id, force=True, confirm_name="demo")

    assert raised.value.status_code == 409 and raised.value.code == "clone_git_pending"
    assert raised.value.extra["git_issues"] == issues
    assert socket.sent[0]["force"] is True
    assert conn.projects == frozenset({project_id})
    assert _stored(runner.id, project_id)[1] is not None
    assert not connections.clone_deletion_in_progress(runner.id, project_id)


def test_blocked_active_jobs_from_the_runner_blocks_even_force(client: TestClient) -> None:
    project = make_project(client)
    connections = ConnectionManager()
    jobs = [{"job_id": str(uuid.uuid4()), "kind": "card", "label": "Card em execução"}]
    runner, _, socket = _machine(
        connections,
        project,
        responder=lambda msg: _result(msg, "blocked_active_jobs", active_jobs=jobs),
    )

    with pytest.raises(CloneActiveJobsError) as raised:
        _delete(connections, project, runner.id, force=True, confirm_name="demo")

    assert raised.value.code == "clone_active_jobs"
    assert raised.value.extra["active_jobs"] == jobs
    assert socket.sent[0]["force"] is True


def test_runner_error_is_a_502_with_its_message(client: TestClient) -> None:
    project = make_project(client)
    connections = ConnectionManager()
    runner, _, _ = _machine(
        connections, project, responder=lambda msg: _result(msg, "error", detail="permission denied")
    )

    with pytest.raises(CloneDeleteFailedError) as raised:
        _delete(connections, project, runner.id)

    assert raised.value.status_code == 502 and raised.value.code == "clone_delete_failed"
    assert raised.value.detail == "permission denied"


def test_timeout_is_a_504_and_a_late_result_is_orphaned(client: TestClient, monkeypatch: Any) -> None:
    project = make_project(client)
    monkeypatch.setattr(clones, "CLONE_DELETE_TIMEOUT_SECONDS", 0.01)
    connections = ConnectionManager()
    runner, conn, socket = _machine(connections, project, responder=None)

    with pytest.raises(CloneDeleteTimeoutError) as raised:
        _delete(connections, project, runner.id)

    assert raised.value.status_code == 504 and raised.value.code == "clone_delete_timeout"
    late = CloneDeleteResult(
        type="CLONE_DELETE_RESULT",
        request_id=uuid.UUID(socket.sent[0]["request_id"]),
        project_id=uuid.UUID(project["id"]),
        status="deleted",
    )
    assert connections.resolve_clone_delete(conn, late) is False
    assert not connections.clone_deletion_in_progress(runner.id, uuid.UUID(project["id"]))


def test_a_result_for_another_project_times_out_and_preserves_the_state(
    client: TestClient, monkeypatch: Any
) -> None:
    project = make_project(client)
    monkeypatch.setattr(clones, "CLONE_DELETE_TIMEOUT_SECONDS", 0.01)
    connections = ConnectionManager()

    def divergent(message: dict[str, Any]) -> CloneDeleteResult:
        return _result(message, "deleted").model_copy(update={"project_id": uuid.uuid4()})

    runner, conn, _ = _machine(connections, project, responder=divergent)
    project_id = uuid.UUID(project["id"])
    _seed_stat(runner.id, project_id)

    # The result carries the right request id from the right machine but another project: it does not
    # resolve the waiter, so the caller waits until the timeout and the clone state is left untouched.
    with pytest.raises(CloneDeleteTimeoutError) as raised:
        _delete(connections, project, runner.id)

    assert raised.value.status_code == 504 and raised.value.code == "clone_delete_timeout"
    assert conn.projects == frozenset({project_id})
    assert _stored(runner.id, project_id)[1] is not None
    assert not connections.clone_deletion_in_progress(runner.id, project_id)


def test_a_disconnect_during_the_wait_is_runner_offline(client: TestClient) -> None:
    project = make_project(client)
    connections = ConnectionManager()

    def disconnect(_: dict[str, Any]) -> None:
        asyncio.get_running_loop().create_task(connections.remove_runner(conn))
        return None

    runner, conn, _ = _machine(connections, project, responder=disconnect)

    with pytest.raises(NoRunnerError) as raised:
        _delete(connections, project, runner.id)

    assert raised.value.code == "runner_offline"
    assert connections.get_runner(runner.id) is None


def test_an_offline_machine_is_refused(client: TestClient) -> None:
    project = make_project(client)
    connections = ConnectionManager()
    token_id, _ = issue(scope="runner")
    owner_id = get_user().id

    async def work(session: AsyncSession) -> Runner:
        runner = Runner(owner_id=owner_id, token_id=uuid.UUID(token_id), name="gone", system_info={})
        session.add(runner)
        await session.flush()
        return runner

    runner = run_db(work)

    with pytest.raises(NoRunnerError) as raised:
        _delete(connections, project, runner.id)

    assert raised.value.code == "runner_offline"


def test_a_v10_machine_is_runner_outdated(client: TestClient) -> None:
    project = make_project(client)
    connections = ConnectionManager()
    runner, _, socket = _machine(connections, project, protocol_version=10)

    with pytest.raises(RunnerOutdatedError) as raised:
        _delete(connections, project, runner.id)

    assert raised.value.status_code == 409 and raised.value.code == "runner_outdated"
    assert socket.sent == []


def test_a_machine_without_the_clone_is_refused(client: TestClient) -> None:
    project = make_project(client)
    connections = ConnectionManager()
    runner, _, _ = _machine(connections, project, serves=False)

    with pytest.raises(CloneNotFoundError) as raised:
        _delete(connections, project, runner.id)

    assert raised.value.code == "clone_not_found"


def test_a_clone_in_flight_blocks_the_deletion(client: TestClient) -> None:
    project = make_project(client)
    connections = ConnectionManager()
    runner, _, socket = _machine(connections, project, responder=lambda msg: _result(msg, "deleted"))

    async def work(session: AsyncSession) -> None:
        session.add(
            CloneRequest(
                project_id=uuid.UUID(project["id"]),
                repository_id=uuid.UUID(project["repositories"][0]["id"]),
                runner_id=runner.id,
                status=CloneStatus.CLONING,
            )
        )

    run_db(work)

    with pytest.raises(CloneInProgressError) as raised:
        _delete(connections, project, runner.id)

    assert raised.value.code == "clone_in_progress"
    assert socket.sent == []


def test_active_jobs_known_by_the_backend_block_before_any_message(client: TestClient) -> None:
    project = make_project(client)
    connections = ConnectionManager()
    runner, conn, socket = _machine(connections, project, responder=lambda msg: _result(msg, "deleted"))
    job_id = uuid.uuid4()
    conn.active_jobs[job_id] = ActiveJob(JobKind.CARD, uuid.uuid4(), project_id=uuid.UUID(project["id"]))

    with pytest.raises(CloneActiveJobsError) as raised:
        _delete(connections, project, runner.id)

    assert raised.value.code == "clone_active_jobs"
    assert raised.value.extra["active_jobs"] == [
        {"job_id": str(job_id), "kind": "card", "label": "Card em execução"}
    ]
    assert socket.sent == []


def test_a_job_of_another_project_does_not_block(client: TestClient) -> None:
    project = make_project(client)
    connections = ConnectionManager()
    runner, conn, _ = _machine(connections, project, responder=lambda msg: _result(msg, "deleted"))
    conn.active_jobs[uuid.uuid4()] = ActiveJob(JobKind.CARD, uuid.uuid4(), project_id=uuid.uuid4())

    row = _delete(connections, project, runner.id)

    assert row.cloned is False


def test_one_deletion_at_a_time_per_machine_and_project(client: TestClient) -> None:
    project = make_project(client)
    connections = ConnectionManager()
    runner, _, socket = _machine(connections, project, responder=lambda msg: _result(msg, "deleted"))
    repo_id = uuid.UUID(project["repositories"][0]["id"])
    assert connections.begin_clone_deletion(runner.id, repo_id) is True
    try:
        with pytest.raises(CloneDeleteInProgressError) as raised:
            _delete(connections, project, runner.id)
    finally:
        connections.end_clone_deletion(runner.id, repo_id)

    assert raised.value.code == "clone_delete_in_progress"
    assert socket.sent == []


@pytest.mark.parametrize("confirm_name", [None, "wrong"])
def test_force_requires_the_repository_name(client: TestClient, confirm_name: str | None) -> None:
    project = make_project(client)
    connections = ConnectionManager()
    runner, _, socket = _machine(connections, project, responder=lambda msg: _result(msg, "deleted"))

    with pytest.raises(CloneConfirmNameMismatchError) as raised:
        _delete(connections, project, runner.id, force=True, confirm_name=confirm_name)

    assert raised.value.status_code == 422 and raised.value.code == "confirm_name_mismatch"
    assert socket.sent == []


def test_force_with_the_repository_name_proceeds(client: TestClient) -> None:
    project = make_project(client)
    connections = ConnectionManager()
    runner, _, socket = _machine(connections, project, responder=lambda msg: _result(msg, "deleted"))

    row = _delete(connections, project, runner.id, force=True, confirm_name="demo")

    assert row.cloned is False
    assert socket.sent[0]["force"] is True


def test_another_users_machine_is_forbidden(client: TestClient) -> None:
    project = make_project(client)
    connections = ConnectionManager()
    other = make_user()
    runner, _, socket = _machine(connections, project, owner_id=other.id, responder=lambda msg: _result(msg, "deleted"))

    with pytest.raises(PermissionDeniedError) as raised:
        _delete(connections, project, runner.id)

    assert raised.value.status_code == 403
    assert socket.sent == []


def test_an_unknown_machine_is_not_found(client: TestClient) -> None:
    project = make_project(client)
    connections = ConnectionManager()

    with pytest.raises(NotFoundError):
        _delete(connections, project, uuid.uuid4())


def test_active_job_in_other_project_sharing_slug_blocks_deletion(client: TestClient) -> None:
    """D5/RNF-02: an active job on another project sharing the same repo_slug blocks deletion."""
    p1 = make_project(client, name="P1", repo_url="https://github.com/acme/shared")
    p2 = make_project(client, name="P2", repo_url="https://github.com/acme/shared")
    connections = ConnectionManager()
    runner, conn, socket = _machine(connections, p1, responder=lambda msg: _result(msg, "deleted"))
    p2_repo_id = uuid.UUID(p2["repositories"][0]["id"])
    conn.repositories = conn.repositories | {p2_repo_id}
    conn.projects = conn.projects | {uuid.UUID(p2["id"])}
    conn.active_jobs[uuid.uuid4()] = ActiveJob(
        JobKind.CARD, uuid.uuid4(), project_id=uuid.UUID(p2["id"]), repository_ids=frozenset({p2_repo_id})
    )

    with pytest.raises(CloneActiveJobsError):
        _delete(connections, p1, runner.id)
    assert socket.sent == []
