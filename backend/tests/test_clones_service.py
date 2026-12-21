"""Clone requests (epic 3a00a718, D3, D4): one active request per (project, machine), rate-limited progress."""

import asyncio
import uuid
from typing import Any
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CloneRequest, CloneStatus, Runner
from app.services import clones
from tests.conftest import get_user, issue, make_project, run_db


def make_runner(owner_id: uuid.UUID | None = None, name: str = "laptop") -> Runner:
    """A machine row of `owner_id` (the fixture's admin by default), as its first registration leaves it."""
    owner = owner_id or get_user().id
    token_id, _ = issue(owner, scope="runner")

    async def work(session: AsyncSession) -> Runner:
        runner = Runner(owner_id=owner, token_id=uuid.UUID(token_id), name=name, system_info={}, online=True)
        session.add(runner)
        await session.flush()
        return runner

    return run_db(work)


def _create(project: dict[str, Any], runner: Runner) -> tuple[CloneRequest, bool]:
    async def work(session: AsyncSession) -> tuple[CloneRequest, bool]:
        return await clones.create_request(
            session,
            owner_id=runner.owner_id,
            project_id=uuid.UUID(project["id"]),
            runner_id=runner.id,
            requested_by_id=runner.owner_id,
        )

    return run_db(work)


def _requests() -> list[CloneRequest]:
    async def work(session: AsyncSession) -> list[CloneRequest]:
        return list(await session.scalars(select(CloneRequest)))

    return run_db(work)


def _set_status(request_id: uuid.UUID, status: CloneStatus) -> None:
    async def work(session: AsyncSession) -> None:
        request = await session.get(CloneRequest, request_id)
        assert request is not None
        request.status = status

    run_db(work)


def test_second_request_returns_the_active_one(client: TestClient) -> None:
    project, runner = make_project(client), make_runner()
    first, created = _create(project, runner)
    assert created and first.status == CloneStatus.PENDING and first.attempt == 1
    again, created_again = _create(project, runner)
    assert (again.id, created_again) == (first.id, False)
    assert len(_requests()) == 1


def test_concurrent_requests_create_one(client: TestClient) -> None:
    project, runner = make_project(client), make_runner()

    async def work(session: AsyncSession) -> list[bool]:
        from app.core.database import db

        async def one() -> bool:
            async with db.session() as own:
                _, created = await clones.create_request(
                    own,
                    owner_id=runner.owner_id,
                    project_id=uuid.UUID(project["id"]),
                    runner_id=runner.id,
                    requested_by_id=None,
                )
                return created

        return list(await asyncio.gather(one(), one()))

    assert sorted(run_db(work)) == [False, True]
    assert len(_requests()) == 1


def test_a_finished_request_allows_a_new_one(client: TestClient) -> None:
    project, runner = make_project(client), make_runner()
    first, _ = _create(project, runner)
    _set_status(first.id, CloneStatus.FAILED)
    second, created = _create(project, runner)
    assert created and second.id != first.id


def test_index_refuses_two_active_requests(client: TestClient) -> None:
    project, runner = make_project(client), make_runner()
    _create(project, runner)

    async def work(session: AsyncSession) -> None:
        session.add(CloneRequest(project_id=uuid.UUID(project["id"]), runner_id=runner.id, status=CloneStatus.CLONING))
        await session.flush()

    with pytest.raises(IntegrityError):
        run_db(work)


def test_other_machine_gets_its_own_request(client: TestClient) -> None:
    project = make_project(client)
    first, _ = _create(project, make_runner(name="laptop"))
    second, created = _create(project, make_runner(name="desktop"))
    assert created and second.id != first.id


def _progress(request_id: uuid.UUID, runner_id: uuid.UUID, phase: str | None, percent: int | None) -> CloneRequest | None:
    async def work(session: AsyncSession) -> CloneRequest | None:
        return await clones.record_progress(session, request_id, runner_id, phase, percent)

    return run_db(work)


def test_progress_is_rate_limited_but_phase_changes_go_through(client: TestClient) -> None:
    project, runner = make_project(client), make_runner()
    request, _ = _create(project, runner)
    written = _progress(request.id, runner.id, "Receiving objects", 10)
    assert written is not None and (written.status, written.phase, written.percent) == (
        CloneStatus.CLONING,
        "Receiving objects",
        10,
    )
    # Same phase within a second: skipped.
    assert _progress(request.id, runner.id, "Receiving objects", 20) is None
    # A new phase: written right away.
    changed = _progress(request.id, runner.id, "Resolving deltas", 150)
    assert changed is not None and (changed.phase, changed.percent) == ("Resolving deltas", 100)
    clones.forget_progress(request.id)


def test_progress_of_a_finished_or_unknown_request_is_ignored(client: TestClient) -> None:
    project, runner = make_project(client), make_runner()
    request, _ = _create(project, runner)
    _set_status(request.id, CloneStatus.SUCCEEDED)
    assert _progress(request.id, runner.id, "Receiving objects", 50) is None
    assert _progress(uuid.uuid4(), runner.id, "Receiving objects", 50) is None


def test_progress_of_another_machine_is_ignored(client: TestClient) -> None:
    project, runner = make_project(client), make_runner()
    request, _ = _create(project, runner)
    assert _progress(request.id, make_runner(name="other").id, "Receiving objects", 50) is None


def _finish(request_id: uuid.UUID, runner_id: uuid.UUID, **kwargs: Any) -> CloneRequest | None:
    async def work(session: AsyncSession) -> CloneRequest | None:
        return await clones.finish(session, request_id, runner_id, **kwargs)

    return run_db(work)


def test_finish_success_and_failure(client: TestClient) -> None:
    project, runner = make_project(client), make_runner()
    request, _ = _create(project, runner)
    done = _finish(request.id, runner.id, succeeded=True)
    assert done is not None and (done.status, done.percent, done.category) == (CloneStatus.SUCCEEDED, 100, None)
    assert done.finished_at is not None
    # Already ended: a repeated result changes nothing.
    assert _finish(request.id, runner.id, succeeded=False) is None

    other, _ = _create(project, runner)
    failed = _finish(other.id, runner.id, succeeded=False, category="destination_conflict", message="Pasta ocupada")
    assert failed is not None and (failed.status, failed.category, failed.message) == (
        CloneStatus.FAILED,
        "destination_conflict",
        "Pasta ocupada",
    )


def test_stats_keep_the_last_measurement(client: TestClient) -> None:
    from datetime import UTC, datetime

    from app.models import RunnerRepoStat

    project, runner = make_project(client), make_runner()
    repo_id = uuid.UUID(project["repositories"][0]["id"])

    async def record(size: int) -> RunnerRepoStat | None:
        from app.core.database import db

        async with db.session() as session:
            return await clones.record_stats(session, runner.id, repo_id, size, datetime(2026, 11, 17, tzinfo=UTC))

    assert asyncio.run(record(10)) is not None
    stat = asyncio.run(record(20))
    assert stat is not None and stat.size_bytes == 20

    async def unknown(session: AsyncSession) -> RunnerRepoStat | None:
        return await clones.record_stats(session, runner.id, uuid.uuid4(), 1, datetime.now(UTC))

    assert run_db(unknown) is None


def test_stats_keep_the_real_clone_path_when_the_runner_reports_it(client: TestClient) -> None:
    """#256: `path` from REPO_STATS is persisted; a later measurement without it keeps the last one."""
    from datetime import UTC, datetime

    from app.models import RunnerRepoStat

    project, runner = make_project(client), make_runner()
    repo_id = uuid.UUID(project["repositories"][0]["id"])

    async def record(size: int, path: str | None) -> RunnerRepoStat | None:
        from app.core.database import db

        async with db.session() as session:
            return await clones.record_stats(
                session,
                runner.id,
                repo_id,
                size,
                datetime(2026, 11, 17, tzinfo=UTC),
                clone_path=path,
            )

    stat = asyncio.run(record(10, "/home/dev/code/design-system"))
    assert stat is not None and stat.clone_path == "/home/dev/code/design-system"
    stat = asyncio.run(record(20, None))
    assert stat is not None and (stat.size_bytes, stat.clone_path) == (20, "/home/dev/code/design-system")


def _credentialed_url(user: str, token: str, host: str, path: str) -> str:
    """Builds a URL carrying credentials at runtime, so no credential-looking literal sits in the source."""
    userinfo = ":".join((user, token))
    return f"https://{userinfo}@{host}/{path}"


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://github.com/acme/demo", "https://github.com/acme/demo"),
        ("git@github.com:acme/demo.git", "git@github.com:acme/demo.git"),
    ],
)
def test_public_repo_url_keeps_public_urls(url: str, expected: str) -> None:
    assert clones.public_repo_url(url) == expected


def test_public_repo_url_drops_credentials() -> None:
    url = _credentialed_url("x-access-token", "fake-clone-token", "github.com", "acme/demo.git")
    # Anti-vacuity: the token really is the password of the userinfo the parser receives.
    assert urlsplit(url).password == "fake-clone-token"
    assert "fake-clone-token" in url
    assert clones.public_repo_url(url) == "https://github.com/acme/demo.git"


def test_runner_lost_fails_only_its_requests_in_flight(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    project, runner = make_project(client), make_runner()
    in_flight, _ = _create(project, runner)
    _progress(in_flight.id, runner.id, "Receiving objects", 10)
    other_machine, _ = _create(project, make_runner(name="other"))

    async def fail(session: AsyncSession) -> list[CloneRequest]:
        return await clones.fail_in_flight(session, runner.id)

    with caplog.at_level("WARNING", logger="app.services.clones"):
        [failed] = run_db(fail)
    assert failed.id == in_flight.id
    assert (failed.status, failed.category, failed.message) == (
        CloneStatus.FAILED,
        "runner_disconnected",
        "runner desconectado durante o clone",
    )
    assert failed.finished_at is not None
    events = [r for r in caplog.records if getattr(r, "event", None) == "clone_failed"]
    assert len(events) == 1
    assert getattr(events[0], "request_id") == str(in_flight.id)
    assert getattr(events[0], "category") == "runner_disconnected"
    # The other machine's request is untouched, and a repeated call has nothing left to end.
    [still] = [request for request in _requests() if request.id == other_machine.id]
    assert still.status == CloneStatus.PENDING
    assert run_db(fail) == []


def test_runner_lost_ignores_requests_that_had_already_ended(client: TestClient) -> None:
    project, runner = make_project(client), make_runner()
    request, _ = _create(project, runner)
    _set_status(request.id, CloneStatus.SUCCEEDED)

    async def fail(session: AsyncSession) -> list[CloneRequest]:
        return await clones.fail_in_flight(session, runner.id)

    assert run_db(fail) == []
    assert _requests()[0].status == CloneStatus.SUCCEEDED


def test_runner_lost_cancels_only_its_requests_awaiting_confirmation(client: TestClient) -> None:
    project, runner = make_project(client), make_runner()
    awaiting, _ = _create(project, runner)
    _set_status(awaiting.id, CloneStatus.AWAITING_CONFIRMATION)
    in_flight, _ = _create(project, make_runner(name="other"))
    _progress(in_flight.id, in_flight.runner_id, "Receiving objects", 10)

    async def cancel(session: AsyncSession) -> list[CloneRequest]:
        return await clones.cancel_awaiting(session, runner.id)

    [cancelled] = run_db(cancel)
    assert cancelled.id == awaiting.id
    assert (cancelled.status, cancelled.category, cancelled.message) == (
        CloneStatus.CANCELLED,
        "runner_disconnected",
        "máquina desconectada antes da confirmação do clone",
    )
    assert cancelled.finished_at is not None
    # A confirmed request of another machine and a request that had already ended are untouched (D18, D22).
    [other] = [request for request in _requests() if request.id == in_flight.id]
    assert other.status == CloneStatus.CLONING
    assert run_db(cancel) == []


def test_batch_clone_picks_machine_with_fewest_missing_and_confirms(client: TestClient) -> None:
    """D14: multi-repo batch pre-selects machine with fewest missing repos; confirm marks present as succeeded."""
    from app.models import Project
    from app.services.connection_manager import ConnectionManager, RunnerConnection

    class _NullSocket:
        def __init__(self) -> None:
            self.sent: list[dict[str, object]] = []

        async def send_json(self, data: dict[str, object]) -> None:
            self.sent.append(data)

        async def close(self, code: int = 1000, reason: str | None = None) -> None:
            pass

    project = make_project(
        client,
        repositories=[
            {"repo_url": "https://github.com/acme/api"},
            {"repo_url": "https://github.com/acme/web"},
            {"repo_url": "https://github.com/acme/worker"},
        ],
    )
    repo_ids = [uuid.UUID(r["id"]) for r in project["repositories"]]
    runner_a = make_runner(name="machine-a")
    runner_b = make_runner(name="machine-b")
    connections = ConnectionManager()
    conn_a = RunnerConnection(
        socket=_NullSocket(),  # type: ignore[arg-type]
        runner_id=runner_a.id,
        owner_id=runner_a.owner_id,
        token_id=runner_a.token_id,
        name=runner_a.name,
        repositories=frozenset(),
        protocol_version=16,
    )
    conn_b = RunnerConnection(
        socket=_NullSocket(),  # type: ignore[arg-type]
        runner_id=runner_b.id,
        owner_id=runner_b.owner_id,
        token_id=runner_b.token_id,
        name=runner_b.name,
        repositories=frozenset({repo_ids[0], repo_ids[1]}),
        protocol_version=16,
    )
    asyncio.run(connections.add_runner(conn_a))
    asyncio.run(connections.add_runner(conn_b))

    async def open_batch(session: AsyncSession) -> tuple[CloneRequest | None, bool]:
        return await clones.open_for_dispatch(
            session,
            runner_a.owner_id,
            uuid.UUID(project["id"]),
            connections,
            repository_ids=repo_ids,
            min_protocol=16,
        )

    head, created = run_db(open_batch)
    assert created is True and head is not None and head.batch_id is not None
    # Machine B already has 2 of 3 clones, so it is pre-selected with only 1 missing!
    assert head.runner_id == runner_b.id
    batch = [r for r in _requests() if r.batch_id == head.batch_id]
    assert [r.repository_id for r in batch] == [repo_ids[2]]

    async def read_conf(session: AsyncSession) -> Any:
        proj = await session.get(Project, uuid.UUID(project["id"]))
        assert proj is not None
        return await clones.confirmation(session, head, proj, connections)

    conf = run_db(read_conf)
    assert conf is not None and conf.batch_id == head.batch_id
    missing_by_runner = {m.runner_id: m.missing for m in conf.machines}
    assert missing_by_runner == {runner_a.id: 3, runner_b.id: 1}
