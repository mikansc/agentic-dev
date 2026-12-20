"""Clone requests of a project on a machine (epic 3a00a718, D3, D4, D9, D11).

One active request per (project, machine): creation runs under the owner's lock, and the partial unique
index catches what the lock cannot (another backend process); a conflict on insert means the request
already exists and is returned as is (RF-21). A dispatch without the clone opens one request per project and
owner, `awaiting_confirmation` on the least busy machine: nothing reaches a machine before the requester
confirms it (RF-09), and the items that follow wait on the same request (D4).

Progress writes are rate limited (RNF-06): the runner sends
at most one per second, and the backend writes and broadcasts at most one per second per request, plus
every phase change.
"""

import asyncio
import contextlib
import logging
import time
import uuid
from collections.abc import AsyncIterator, Iterable
from datetime import datetime
from typing import cast
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db
from app.models import CloneRequest, CloneStatus, Project, ProjectRepository, Runner, RunnerRepoStat
from app.models.clone import CLONE_CATEGORY_MAX, CLONE_PHASE_MAX
from app.models.enums import ACTIVE_CLONE_STATUSES, IN_FLIGHT_CLONE_STATUSES
from app.models.mixins import utcnow
from app.schemas.clone import CloneConfirmationRead, CloneMachineOption, CloneRequestRead, MachineCloneRead
from app.schemas.ws_messages import (
    CloneDelete,
    CloneDeleteActiveJob,
    CloneDeleteResult,
    CloneRequestMsg,
    CloneRequestStateEvent,
    CloneStateEvent,
    RunnerRescan,
    RunnerRescanProject,
)
from app.services import project_repositories as repository_service
from app.services import runners as runner_service
from app.services.connection_manager import (
    CLONE_DELETE_TIMEOUT_SECONDS,
    ConnectionManager,
    RunnerConnection,
    manager,
)
from app.services.errors import (
    AlreadyClonedError,
    CloneActiveJobsError,
    CloneConfirmNameMismatchError,
    CloneDeleteFailedError,
    CloneDeleteInProgressError,
    CloneDeleteTimeoutError,
    CloneGitPendingError,
    CloneInProgressError,
    CloneNotFoundError,
    ConflictError,
    NoRunnerError,
    NotFoundError,
    PermissionDeniedError,
    RunnerOutdatedError,
)
from app.services.repo_access import parse_repo_url

logger = logging.getLogger(__name__)

# Minimum seconds between two progress writes of the same request, unless the phase changes.
PROGRESS_MIN_INTERVAL_SECONDS = 1.0
# The error of the items that waited on a refused request (RF-08), and the request's message.
REFUSED_MESSAGE = "Clone recusado pelo usuário"
# A machine that went away with a clone in flight ends its request with this category and message (RF-24, D18).
RUNNER_LOST_CATEGORY = "runner_disconnected"
RUNNER_LOST_MESSAGE = "runner desconectado durante o clone"
# The request the machine took with it before the user confirmed it: cancelled, with its own message (D8, D22).
RUNNER_LOST_BEFORE_CONFIRMATION_MESSAGE = "máquina desconectada antes da confirmação do clone"

_owner_locks: dict[uuid.UUID, asyncio.Lock] = {}
# Last progress written of each active request: (monotonic time, phase).
_last_progress: dict[uuid.UUID, tuple[float, str | None]] = {}
# Harnesses required by the dispatch(es) waiting on an awaiting_confirmation request (feature 035).
_request_harnesses: dict[uuid.UUID, frozenset[str]] = {}


@contextlib.asynccontextmanager
async def _owner_lock(owner_id: uuid.UUID) -> AsyncIterator[None]:
    """Serializes the clone requests of an owner, as the slot decisions of the dispatch are (D4)."""
    async with _owner_locks.setdefault(owner_id, asyncio.Lock()):
        yield


async def active_request(session: AsyncSession, project_id: uuid.UUID, runner_id: uuid.UUID) -> CloneRequest | None:
    return await session.scalar(
        select(CloneRequest).where(
            CloneRequest.project_id == project_id,
            CloneRequest.runner_id == runner_id,
            CloneRequest.status.in_(ACTIVE_CLONE_STATUSES),
        )
    )


async def create_request(
    session: AsyncSession,
    *,
    owner_id: uuid.UUID,
    project_id: uuid.UUID,
    runner_id: uuid.UUID,
    requested_by_id: uuid.UUID | None,
) -> tuple[CloneRequest, bool]:
    """The active request of the project on the machine, creating it when there is none; returns whether
    it was created. The caller sends CLONE_REQUEST only for a new one, so two clicks clone once (RF-21)."""
    async with _owner_lock(owner_id):
        existing = await active_request(session, project_id, runner_id)
        if existing is not None:
            return existing, False
        request = CloneRequest(project_id=project_id, runner_id=runner_id, requested_by_id=requested_by_id)
        session.add(request)
        try:
            await session.commit()
        except IntegrityError:
            # Another process inserted it between the check and the insert: the index kept one (D4).
            await session.rollback()
            existing = await active_request(session, project_id, runner_id)
            if existing is None:
                raise
            return existing, False
        logger.info("Clone request %s created: project %s on runner %s", request.id, project_id, runner_id)
        return request, True


def public_repo_url(url: str) -> str:
    """The URL without any `user:password@` part: CLONE_REQUEST never carries a credential (RNF-01)."""
    parts = urlsplit(url.strip())
    if not parts.scheme or "@" not in parts.netloc:
        return url.strip()
    return urlunsplit(parts._replace(netloc=parts.netloc.rpartition("@")[2]))


async def _runner_request(
    session: AsyncSession, request_id: uuid.UUID, runner_id: uuid.UUID
) -> CloneRequest | None:
    """The request, only when it was sent to this machine: a runner never touches another one's requests."""
    request = await session.get(CloneRequest, request_id)
    return request if request is not None and request.runner_id == runner_id else None


async def record_progress(
    session: AsyncSession, request_id: uuid.UUID, runner_id: uuid.UUID, phase: str | None, percent: int | None
) -> CloneRequest | None:
    """Writes the progress of an active request; None when it was skipped (rate limit, unknown or finished
    request), so the caller broadcasts only what was written."""
    now = time.monotonic()
    phase = phase[:CLONE_PHASE_MAX] if phase else None
    last = _last_progress.get(request_id)
    if last is not None and last[1] == phase and now - last[0] < PROGRESS_MIN_INTERVAL_SECONDS:
        return None
    request = await _runner_request(session, request_id, runner_id)
    if request is None or request.status not in IN_FLIGHT_CLONE_STATUSES:
        return None
    request.status = CloneStatus.CLONING
    request.phase = phase
    request.percent = None if percent is None else max(0, min(100, percent))
    request.progress_at = utcnow()
    await session.commit()
    _last_progress[request_id] = (now, phase)
    return request


def forget_progress(request_id: uuid.UUID) -> None:
    """Drops the rate limit state of a request that ended."""
    _last_progress.pop(request_id, None)
    _request_harnesses.pop(request_id, None)


async def finish(
    session: AsyncSession,
    request_id: uuid.UUID,
    runner_id: uuid.UUID,
    *,
    succeeded: bool,
    category: str | None = None,
    message: str | None = None,
) -> CloneRequest | None:
    """CLONE_RESULT: ends an active request of the machine; None when unknown or already ended."""
    forget_progress(request_id)
    request = await _runner_request(session, request_id, runner_id)
    if request is None or request.status not in IN_FLIGHT_CLONE_STATUSES:
        return None
    request.status = CloneStatus.SUCCEEDED if succeeded else CloneStatus.FAILED
    if succeeded:
        request.percent = 100
    request.category = None if succeeded else (category or "clone_failed")[:CLONE_CATEGORY_MAX]
    request.message = message
    request.finished_at = utcnow()
    await session.commit()
    return request


def failure_error(request: CloneRequest) -> str:
    """The error of the items that waited on a failed request (RF-20): the runner's message carries the
    category's label, the guidance and git's output (RF-18)."""
    detail = request.message or f"categoria {request.category or 'outro'}"
    return f"Não foi possível clonar o repositório: {detail}"


async def fail(session: AsyncSession, request: CloneRequest, category: str, message: str) -> None:
    """Ends a request the backend could not hand to the machine (e.g. the socket closed on the send)."""
    forget_progress(request.id)
    request.status = CloneStatus.FAILED
    request.category = category
    request.message = message
    request.finished_at = utcnow()
    await session.commit()


async def fail_in_flight(session: AsyncSession, runner_id: uuid.UUID) -> list[CloneRequest]:
    """Ends the requests this machine had in flight when it disconnected (RF-24, D18).

    Nothing can finish them now, and a request failed this way is never reopened by itself: the user's
    retry of the card passes through the clone detection again and opens a new one (D10, D21)."""
    requests = list(
        await session.scalars(
            select(CloneRequest).where(
                CloneRequest.runner_id == runner_id,
                CloneRequest.status.in_(IN_FLIGHT_CLONE_STATUSES),
            )
        )
    )
    for request in requests:
        forget_progress(request.id)
        request.status = CloneStatus.FAILED
        request.category = RUNNER_LOST_CATEGORY
        request.message = RUNNER_LOST_MESSAGE
        request.finished_at = utcnow()
    if requests:
        await session.commit()
    return requests


async def cancel_awaiting(session: AsyncSession, runner_id: uuid.UUID) -> list[CloneRequest]:
    """Ends as `cancelled` the requests this machine was pre-selected for and nobody confirmed yet (D8, D22).

    The modal has no machine to offer anymore: the request never becomes active, so the cards waiting on it
    can go back to the queue and a new request opens on another machine, or they stay `queued` with none."""
    requests = list(
        await session.scalars(
            select(CloneRequest).where(
                CloneRequest.runner_id == runner_id,
                CloneRequest.status == CloneStatus.AWAITING_CONFIRMATION,
            )
        )
    )
    for request in requests:
        _request_harnesses.pop(request.id, None)
        request.status = CloneStatus.CANCELLED
        request.category = RUNNER_LOST_CATEGORY
        request.message = RUNNER_LOST_BEFORE_CONFIRMATION_MESSAGE
        request.finished_at = utcnow()
    if requests:
        await session.commit()
        logger.info("Runner %s went away before the confirmation: %d clone request(s) cancelled", runner_id, len(requests))
    return requests


async def record_stats(
    session: AsyncSession,
    runner_id: uuid.UUID,
    project_id: uuid.UUID,
    size_bytes: int,
    measured_at: datetime,
    dirty: bool | None = None,
    branch: str | None = None,
    worktrees_size_bytes: int | None = None,
    clone_path: str | None = None,
) -> RunnerRepoStat | None:
    """REPO_STATS: keeps the machine's last measured size of the project's clone (D13), the worktrees
    breakdown (v11, D5) and its checkout (local changes, branch; RF-29); None for an unknown project. A
    `clone_path` from an older runner is omitted, so the last known real folder stays (#256)."""
    if await session.get(Project, project_id) is None:
        return None
    stat = await session.get(RunnerRepoStat, (runner_id, project_id))
    if stat is None:
        stat = RunnerRepoStat(runner_id=runner_id, project_id=project_id)
        session.add(stat)
    stat.size_bytes = size_bytes
    stat.worktrees_size_bytes = worktrees_size_bytes
    stat.measured_at = measured_at
    stat.dirty = dirty
    stat.branch = branch
    if clone_path is not None:
        stat.clone_path = clone_path
    await session.commit()
    return stat


async def mark_removed_externally(
    session: AsyncSession,
    runner_id: uuid.UUID,
    project_id: uuid.UUID,
    reason: str,
    *,
    overwrite_reason: bool = True,
    connections: ConnectionManager = manager,
) -> RunnerRepoStat | None:
    """D6: the project's clone left the machine outside the platform (deleted, corrupt or with another origin).

    Persists when and why, invalidates what was measured (nothing is there anymore: `None` rather than zero, so
    the UI does not show a false `0 B` or a detached HEAD) and drops the project from the machine's served set,
    so the next dispatch waits for a new clone. `measured_at` and the last real `clone_path` stay, since they
    describe what was there. `overwrite_reason=False` keeps the first reason when a later RUNNER_REPOS reports
    the same absence; CLONE_MISSING, which classifies it, overwrites. A deletion the UI started is not an
    external removal and is left alone. None when nothing was written (unknown project, or a manual deletion
    in progress)."""
    if connections.clone_deletion_in_progress(runner_id, project_id):
        logger.info(
            "Project %s left runner %s during a manual deletion; no external-removal warning", project_id, runner_id
        )
        return None
    if await session.get(Project, project_id) is None:
        return None
    stat = await session.get(RunnerRepoStat, (runner_id, project_id))
    if stat is None:
        stat = RunnerRepoStat(runner_id=runner_id, project_id=project_id)
        session.add(stat)
    elif stat.removed_externally_at is not None and not overwrite_reason:
        # RUNNER_REPOS only says it is gone; CLONE_MISSING already classified it (D6).
        return stat
    stat.removed_externally_at = utcnow()
    stat.removal_reason = reason
    # No valid measurement exists for a clone that is gone: None keeps the UI from showing `0 B` and a
    # detached HEAD (`dirty` None also silences off_default_branch, #256).
    stat.size_bytes = None
    stat.worktrees_size_bytes = None
    stat.dirty = None
    stat.branch = None
    runner = await session.get(Runner, runner_id)
    if runner is not None:
        info = dict(runner.system_info or {})
        info["projects"] = [p for p in info.get("projects", []) if p != str(project_id)]
        runner.system_info = info
    await session.commit()
    logger.warning("Project %s clone reported as %s on runner %s", project_id, reason, runner_id)
    return stat


async def clear_external_removals(
    session: AsyncSession, runner_id: uuid.UUID, project_ids: Iterable[uuid.UUID]
) -> None:
    """D6: the clone is back (new clone, rescan or reconnect reporting it): the external-removal warning goes."""
    ids = list(project_ids)
    if not ids:
        return
    await session.execute(
        update(RunnerRepoStat)
        .where(RunnerRepoStat.runner_id == runner_id, RunnerRepoStat.project_id.in_(ids))
        .values(removed_externally_at=None, removal_reason=None)
    )
    await session.commit()


# ---------- the project settings (D11, D12) ----------


def _loaded_repository(project: Project, repository: ProjectRepository | None = None) -> ProjectRepository | None:
    """The link a legacy single-repository helper reads: the explicit one or the first active loaded link."""
    if repository is not None:
        return repository
    loaded = cast(list[ProjectRepository] | None, project.__dict__.get("repositories"))
    if loaded:
        active = [link for link in loaded if link.unlinked_at is None]
        if active:
            return sorted(active, key=lambda link: (link.position, link.created_at, link.id))[0]
    return None


def repo_name(project: Project, repository: ProjectRepository | None = None) -> str | None:
    """The repository folder name (`<repo>` of `<root>/<repo>`) the user repeats to force a deletion (D3)."""
    link = _loaded_repository(project, repository)
    if link is None:
        return None
    try:
        _, repo = parse_repo_url(link.repo_url)
    except ValueError:
        return None
    return repo or None


def clone_path(runner: Runner, project: Project, repository: ProjectRepository | None = None) -> str | None:
    """`<root>/<repo>` on the machine, with the repository's case as `git clone` names the folder."""
    root = runner.system_info.get("root_dir")
    if not isinstance(root, str) or not root:
        return None
    name = repo_name(project, repository)
    if name is None:
        return None
    return f"{root.rstrip('/')}/{name}"


def known_clone_path(
    runner: Runner, project: Project, stat: RunnerRepoStat | None, repository: ProjectRepository | None = None
) -> str | None:
    """The clone's real folder: the one the runner measured (REPO_STATS `path`, #256) or `<root>/<repo>`.

    A renamed folder only becomes known after a successful measurement; before that, and for older runners,
    the computed `<root>/<repo>` is still the best answer."""
    if stat is not None and stat.clone_path:
        return stat.clone_path
    return clone_path(runner, project, repository)


def off_default_branch(
    stat: RunnerRepoStat | None, project: Project, repository: ProjectRepository | None = None
) -> bool:
    """The clone is on another branch than the project's default, or on a detached HEAD (RF-29). Only known
    once the runner reported the checkout (`dirty` set): an older runner never warns."""
    link = _loaded_repository(project, repository)
    default_branch = link.default_branch if link is not None else None
    return stat is not None and stat.dirty is not None and stat.branch != default_branch


async def _latest_request(session: AsyncSession, project_id: uuid.UUID, runner_id: uuid.UUID) -> CloneRequest | None:
    return await session.scalar(
        select(CloneRequest)
        .where(CloneRequest.project_id == project_id, CloneRequest.runner_id == runner_id)
        .order_by(CloneRequest.created_at.desc(), CloneRequest.id.desc())
        .limit(1)
    )


async def machine_state(
    session: AsyncSession, project: Project, runner: Runner, connections: ConnectionManager = manager
) -> MachineCloneRead:
    conn = connections.get_runner(runner.id)
    served = conn.projects if conn is not None else runner_service.stored_projects(runner)
    cloned = project.id in served
    latest = await _latest_request(session, project.id, runner.id)
    stat = await session.get(RunnerRepoStat, (runner.id, project.id))
    repository = await repository_service.first_active(session, project.id)
    # A request awaiting confirmation keeps "Clonar": clicking it confirms the request (RF-09).
    in_flight = latest is not None and latest.status in IN_FLIGHT_CLONE_STATUSES
    return MachineCloneRead(
        runner_id=runner.id,
        runner_name=runner.name,
        online=conn is not None,
        path=known_clone_path(runner, project, stat, repository),
        repo_name=repo_name(project, repository),
        cloned=cloned,
        clone=CloneRequestRead.model_validate(latest) if latest is not None else None,
        size_bytes=stat.size_bytes if stat is not None else None,
        worktrees_size_bytes=stat.worktrees_size_bytes if stat is not None else None,
        measured_at=stat.measured_at if stat is not None else None,
        removed_externally_at=stat.removed_externally_at if stat is not None else None,
        removal_reason=stat.removal_reason if stat is not None else None,
        dirty=stat.dirty if stat is not None else None,
        branch=stat.branch if stat is not None else None,
        off_default_branch=off_default_branch(stat, project, repository),
        can_clone=conn is not None and not cloned and not in_flight,
        can_delete=cloned and conn is not None and conn.supports_clone_delete,
    )


async def project_clones(
    session: AsyncSession, owner_id: uuid.UUID, project: Project, connections: ConnectionManager = manager
) -> list[MachineCloneRead]:
    """The project's clone on each of the user's machines, never another user's (RNF-02)."""
    runners = (
        await session.scalars(select(Runner).where(Runner.owner_id == owner_id).order_by(Runner.name, Runner.id))
    ).all()
    return [await machine_state(session, project, runner, connections) for runner in runners]


async def notify_state(owner_id: uuid.UUID, project_id: uuid.UUID, runner_id: uuid.UUID) -> None:
    """CLONE_STATE to every browser socket of the machine's owner (D9, D11)."""
    async with db.session() as session:
        project = await session.get(Project, project_id)
        runner = await session.get(Runner, runner_id)
        if project is None or runner is None:
            return
        machine = await machine_state(session, project, runner)
    await manager.send_to_user(owner_id, CloneStateEvent(project_id=project_id, runner_id=runner_id, machine=machine))


async def owned_runner(session: AsyncSession, user_id: uuid.UUID, runner_id: uuid.UUID) -> Runner:
    """The user's machine: 404 when missing, 403 when it is another user's (RNF-02)."""
    runner = await session.get(Runner, runner_id)
    if runner is None:
        raise NotFoundError("Runner not found")
    if runner.owner_id != user_id:
        raise PermissionDeniedError("Só o dono da máquina pode clonar projetos nela")
    return runner


async def _send_request(session: AsyncSession, request: CloneRequest, project: Project, conn: RunnerConnection) -> None:
    """CLONE_REQUEST to the machine; a socket that closed on the send fails the request."""
    repository = await repository_service.first_active(session, project.id)
    message = CloneRequestMsg(
        request_id=request.id, project_id=project.id, repo_url=public_repo_url(repository.repo_url), attempt=request.attempt
    )
    if await manager.send_to_runner(conn, message):
        logger.info("Clone %s of project %s sent to runner %s", request.id, project.id, conn.name)
    else:
        await fail(session, request, "runner_offline", "A máquina desconectou antes de receber o pedido")
        logger.warning("Clone %s of project %s not delivered to runner %s", request.id, project.id, conn.name)


async def request_clone(session: AsyncSession, user_id: uuid.UUID, project: Project, runner_id: uuid.UUID) -> CloneRequest:
    """"Clonar" in the project settings, already confirmed (D9): the user's machine online without the
    clone gets CLONE_REQUEST, once per active request (RF-09, RF-10, RF-21, RNF-02). A request a dispatch
    opened and that waits for the confirmation is confirmed on this machine instead (RF-09)."""
    runner = await owned_runner(session, user_id, runner_id)
    conn = manager.get_runner(runner.id)
    if conn is None:
        raise NoRunnerError("A máquina está offline")
    if conn.serves(project.id):
        raise AlreadyClonedError("O projeto já está clonado nessa máquina")
    awaiting = await owner_request(session, user_id, project.id)
    if awaiting is not None and awaiting.status == CloneStatus.AWAITING_CONFIRMATION:
        return await confirm(session, user_id, project, awaiting.id, runner.id)
    request, created = await create_request(
        session, owner_id=user_id, project_id=project.id, runner_id=runner.id, requested_by_id=user_id
    )
    if created:
        await _send_request(session, request, project, conn)
    else:
        logger.info("Clone %s of project %s on runner %s already active", request.id, project.id, conn.name)
    return request


async def rescan(
    session: AsyncSession,
    user_id: uuid.UUID,
    runner_id: uuid.UUID,
    project: Project | None = None,
) -> Runner:
    """"Verificar agora" (RF-26, D11): RUNNER_RESCAN to the user's machine, which answers with RUNNER_REPOS; a
    clone made by hand then lets the items waiting on it go on (RF-27). `project` targets that project's clone;
    without it the machine verifies and measures every project it serves (v11, epic 2866c246, D1/D5). Another
    user's machine is refused with 403 (RNF-02), an offline one with 409."""
    runner = await owned_runner(session, user_id, runner_id)
    conn = manager.get_runner(runner.id)
    if conn is None:
        raise NoRunnerError("A máquina está offline")
    targets = [project] if project is not None else await _served_projects(session, conn.projects)
    links: dict[uuid.UUID, ProjectRepository] = {}
    if targets:
        rows = await session.scalars(
            select(ProjectRepository)
            .where(
                ProjectRepository.project_id.in_([target.id for target in targets]),
                ProjectRepository.unlinked_at.is_(None),
            )
            .order_by(ProjectRepository.position, ProjectRepository.created_at, ProjectRepository.id)
        )
        for link in rows:
            links.setdefault(link.project_id, link)
    message = RunnerRescan(
        projects=[
            RunnerRescanProject(
                project_id=target.id,
                repo_url=public_repo_url(links[target.id].repo_url),
            )
            for target in targets
            if target.id in links
        ]
    )
    if not await manager.send_to_runner(conn, message):
        raise NoRunnerError("A máquina está offline")
    logger.info(
        "Rescan requested on runner %s for %d project(s)", conn.name, len(message.projects)
    )
    return runner


async def _served_projects(session: AsyncSession, project_ids: frozenset[uuid.UUID]) -> list[Project]:
    """The projects the machine serves, in name order, to verify and measure them (v11, D5)."""
    if not project_ids:
        return []
    rows = await session.scalars(
        select(Project).where(Project.id.in_(project_ids)).order_by(Project.name, Project.id)
    )
    return list(rows)


# ---------- manual deletion of a clone (epic 2866c246, D2, D3, D4) ----------

# What the settings show behind each job kind that keeps a clone from being deleted (D4).
_ACTIVE_JOB_LABELS = {
    "card": "Card em execução",
    "epic": "Épico em execução",
    "discover": "Conversa de descoberta em execução",
}


def _active_jobs_for(conn: RunnerConnection, project_id: uuid.UUID) -> list[CloneDeleteActiveJob]:
    """Jobs of the project still running on the machine, the backend's pre-check before CLONE_DELETE (D2)."""
    return [
        CloneDeleteActiveJob(
            job_id=job_id,
            kind=job.kind.value,
            label=_ACTIVE_JOB_LABELS.get(job.kind.value, job.kind.value),
        )
        for job_id, job in conn.active_jobs.items()
        if job.project_id == project_id
    ]


async def _request_deletion(
    project: Project,
    conn: RunnerConnection,
    connections: ConnectionManager,
    *,
    force: bool,
    repository: ProjectRepository | None = None,
) -> CloneDeleteResult:
    """Sends CLONE_DELETE and waits for its correlated result, dropping the Future on timeout or disconnect
    (D2). A result that arrives after the caller gave up resolves nobody and is discarded by the handler."""
    link = _loaded_repository(project, repository)
    assert link is not None
    request_id = uuid.uuid4()
    future = connections.reserve_clone_delete(conn, project.id, request_id)
    message = CloneDelete(
        request_id=request_id,
        project_id=project.id,
        repo_url=public_repo_url(link.repo_url),
        force=force,
    )
    if not await connections.send_to_runner(conn, message):
        connections.forget_clone_delete(request_id)
        raise NoRunnerError("A máquina desconectou antes de receber o pedido")
    try:
        return await asyncio.wait_for(future, CLONE_DELETE_TIMEOUT_SECONDS)
    except TimeoutError:
        connections.forget_clone_delete(request_id)
        raise CloneDeleteTimeoutError("A máquina não respondeu à exclusão a tempo") from None
    except asyncio.CancelledError:
        task = asyncio.current_task()
        if task is not None and task.cancelling():
            # The request itself was cancelled (e.g. server shutdown): let it propagate.
            connections.forget_clone_delete(request_id)
            raise
        # The session went away and the manager cancelled the Future: nothing will answer it.
        connections.forget_clone_delete(request_id)
        raise NoRunnerError("A máquina desconectou durante a exclusão") from None


async def _forget_deleted_clone(
    session: AsyncSession, project: Project, runner: Runner, conn: RunnerConnection
) -> None:
    """The clone no longer exists (deleted or already gone): it leaves the live and stored state, and the
    last measurement goes with it, so the settings show the project as not cloned (D2, D6)."""
    conn.projects = conn.projects - {project.id}
    stat = await session.get(RunnerRepoStat, (runner.id, project.id))
    if stat is not None:
        await session.delete(stat)
    info = dict(runner.system_info or {})
    repository = await repository_service.first_active(session, project.id)
    slug = runner_service.repo_slug(repository.repo_url)
    info["projects"] = sorted(str(value) for value in info.get("projects", []) if str(value) != str(project.id))
    repos = list(info.get("repos", []))
    if slug is not None:
        repos = [repo for repo in repos if runner_service.repo_slug(str(repo)) != slug]
    info["repos"] = sorted(repos)
    runner.system_info = info
    await session.commit()


async def delete_clone(
    session: AsyncSession,
    user_id: uuid.UUID,
    project: Project,
    runner_id: uuid.UUID,
    *,
    force: bool = False,
    confirm_name: str | None = None,
    connections: ConnectionManager = manager,
) -> MachineCloneRead:
    """DELETE of the project's clone on the user's machine (D2, D3, D4).

    Ownership is strict (403 for another user's machine); the deletion then needs the machine online, on
    protocol v11+, with the clone present, no clone in flight and no job of this project running here. The
    runner re-checks jobs and git state authoritatively: active jobs block even `force`, while git pendings
    only yield to `force` with `confirm_name` equal to the repository folder name. `deleted` and `not_found`
    clean the stored state and return the row as it is now (200)."""
    runner = await owned_runner(session, user_id, runner_id)
    repository = await repository_service.first_active(session, project.id)
    expected = repo_name(project, repository)
    if force and (expected is None or (confirm_name or "").strip() != expected):
        raise CloneConfirmNameMismatchError("Para forçar a exclusão, confirme o nome do repositório")
    conn = connections.get_runner(runner.id)
    if conn is None:
        raise NoRunnerError("A máquina está offline")
    if not conn.supports_clone_delete:
        raise RunnerOutdatedError("A máquina precisa do runner v11 ou superior para excluir clones")
    if not conn.serves(project.id):
        raise CloneNotFoundError("O projeto não está clonado nessa máquina")
    active = await active_request(session, project.id, runner.id)
    if active is not None and active.status in IN_FLIGHT_CLONE_STATUSES:
        raise CloneInProgressError("Há um clone do projeto em andamento nessa máquina")
    jobs = _active_jobs_for(conn, project.id)
    if jobs:
        raise CloneActiveJobsError(
            "Há jobs ativos do projeto nessa máquina",
            active_jobs=[job.model_dump(mode="json") for job in jobs],
        )
    if not connections.begin_clone_deletion(runner.id, project.id):
        raise CloneDeleteInProgressError("Já existe uma exclusão do projeto em andamento nessa máquina")
    try:
        result = await _request_deletion(project, conn, connections, force=force, repository=repository)
        if result.project_id != project.id:
            raise CloneDeleteFailedError("A máquina respondeu por outro projeto")
        if result.status in ("deleted", "not_found"):
            await _forget_deleted_clone(session, project, runner, conn)
            logger.info("Clone of project %s deleted on runner %s (%s)", project.id, conn.name, result.status)
            await notify_state(runner.owner_id, project.id, runner.id)
            await connections.send_runner_status(runner.owner_id, {project.id})
            return await machine_state(session, project, runner, connections)
        if result.status == "blocked_active_jobs":
            raise CloneActiveJobsError(
                "Há jobs ativos do projeto nessa máquina",
                active_jobs=[job.model_dump(mode="json") for job in result.active_jobs],
            )
        if result.status == "blocked_git_pending":
            raise CloneGitPendingError(
                "Há alterações ou commits não enviados no clone",
                git_issues=[issue.model_dump(mode="json") for issue in result.git_issues],
            )
        raise CloneDeleteFailedError(result.message or "A máquina não conseguiu excluir o clone")
    finally:
        connections.end_clone_deletion(runner.id, project.id)


# ---------- the clone a dispatch asks for (RF-01, RF-06 to RF-09, D4, D9) ----------


async def owner_request(session: AsyncSession, owner_id: uuid.UUID, project_id: uuid.UUID) -> CloneRequest | None:
    """The owner's active request of the project, on any of their machines: the one the items wait on (D4)."""
    return await session.scalar(
        select(CloneRequest)
        .join(Runner, Runner.id == CloneRequest.runner_id)
        .where(
            Runner.owner_id == owner_id,
            CloneRequest.project_id == project_id,
            CloneRequest.status.in_(ACTIVE_CLONE_STATUSES),
        )
        .order_by(CloneRequest.created_at, CloneRequest.id)
        .limit(1)
    )


def least_busy(conns: list[RunnerConnection]) -> RunnerConnection | None:
    """The machine with the lowest occupation, slot jobs over its `max_parallel` (RF-06); by name on a tie."""
    return min(
        conns, key=lambda c: (c.slot_jobs / max(c.max_parallel, 1), c.slot_jobs, c.name, c.runner_id), default=None
    )


async def open_for_dispatch(
    session: AsyncSession,
    owner_id: uuid.UUID,
    project_id: uuid.UUID,
    connections: ConnectionManager = manager,
    *,
    required_harnesses: Iterable[str] = (),
) -> tuple[CloneRequest | None, bool]:
    """The request an item without the clone waits on, opening it `awaiting_confirmation` on the owner's least
    busy compatible machine when the owner has none; returns whether it was created. None when the owner has
    no compatible machine online (the item is then `queued`). Never sends CLONE_REQUEST: that waits for the
    confirmation (RF-09)."""
    required = frozenset(required_harnesses)
    async with _owner_lock(owner_id):
        existing = await owner_request(session, owner_id, project_id)
        if existing is not None:
            if required and existing.status == CloneStatus.AWAITING_CONFIRMATION:
                _request_harnesses[existing.id] = _request_harnesses.get(existing.id, frozenset()) | required
            return existing, False
        compatible = [c for c in connections.dispatchable_runners(owner_id) if c.supports(required)]
        machine = least_busy(compatible)
        if machine is None:
            return None, False
        request = CloneRequest(
            project_id=project_id,
            runner_id=machine.runner_id,
            requested_by_id=owner_id,
            status=CloneStatus.AWAITING_CONFIRMATION,
        )
        session.add(request)
        try:
            await session.commit()
        except IntegrityError:
            # Another process opened it between the check and the insert: the index kept one (D4).
            await session.rollback()
            existing = await owner_request(session, owner_id, project_id)
            if existing is None:
                raise
            if required and existing.status == CloneStatus.AWAITING_CONFIRMATION:
                _request_harnesses[existing.id] = _request_harnesses.get(existing.id, frozenset()) | required
            return existing, False
        if required:
            _request_harnesses[request.id] = required
        logger.info(
            "Clone request %s awaiting confirmation: project %s, pre-selected runner %s",
            request.id, project_id, machine.name,
        )
        return request, True


async def confirmation(
    session: AsyncSession,
    request: CloneRequest,
    project: Project,
    connections: ConnectionManager = manager,
    *,
    required_harnesses: Iterable[str] | None = None,
) -> CloneConfirmationRead | None:
    """What the modal shows for a request awaiting confirmation: the requester's compatible machines online
    without the clone, the least busy pre-selected (RF-06, RF-07); None once the request left that status."""
    if request.status != CloneStatus.AWAITING_CONFIRMATION:
        return None
    runner = await session.get(Runner, request.runner_id)
    if runner is None:
        return None
    required = (
        frozenset(required_harnesses)
        if required_harnesses is not None
        else _request_harnesses.get(request.id, frozenset())
    )
    conns = [
        c
        for c in connections.dispatchable_runners(runner.owner_id)
        if not c.serves(project.id) and c.supports(required)
    ]
    repository = await repository_service.first_active(session, project.id)
    machines: list[CloneMachineOption] = []
    for conn in conns:
        row = await session.get(Runner, conn.runner_id)
        stat = await session.get(RunnerRepoStat, (conn.runner_id, project.id)) if row is not None else None
        machines.append(
            CloneMachineOption(
                runner_id=conn.runner_id,
                runner_name=conn.name,
                path=known_clone_path(row, project, stat, repository) if row is not None else None,
                slot_jobs=conn.slot_jobs,
                max_parallel=conn.max_parallel,
            )
        )
    selected = least_busy(conns)
    try:
        owner, repo = parse_repo_url(repository.repo_url)
        slug = f"{owner}/{repo}"
    except ValueError:
        slug = repository.repo_url
    return CloneConfirmationRead(
        request_id=request.id,
        project_id=project.id,
        project_name=project.name,
        repo=slug,
        machines=machines,
        runner_id=selected.runner_id if selected is not None else None,
        created_at=request.created_at,
    )


async def pending_confirmation(
    session: AsyncSession, user_id: uuid.UUID, project: Project, connections: ConnectionManager = manager
) -> CloneConfirmationRead | None:
    """The project's request waiting for the user's confirmation, so a reload shows the modal again (D9)."""
    request = await owner_request(session, user_id, project.id)
    return await confirmation(session, request, project, connections) if request is not None else None


async def settle_found(
    session: AsyncSession, owner_id: uuid.UUID, project_id: uuid.UUID, runner_id: uuid.UUID
) -> tuple[CloneRequest, uuid.UUID] | None:
    """The machine reported the project's clone (RUNNER_REPOS) while the owner's request still waited for the
    confirmation, e.g. a clone made by hand (RF-27, D10): the request ends as succeeded on that machine, with
    nothing sent to any machine, so the modal closes. Returns the request and the machine it was pre-selected on;
    None when no request was waiting for the confirmation."""
    async with _owner_lock(owner_id):
        request = await owner_request(session, owner_id, project_id)
        if request is None or request.status != CloneStatus.AWAITING_CONFIRMATION:
            return None
        preselected = request.runner_id
        _request_harnesses.pop(request.id, None)
        request.runner_id = runner_id
        request.status = CloneStatus.SUCCEEDED
        request.percent = 100
        request.finished_at = utcnow()
        await session.commit()
        logger.info("Clone request %s ended: project %s found on runner %s", request.id, project_id, runner_id)
        return request, preselected


async def notify_request(
    owner_id: uuid.UUID,
    request_id: uuid.UUID,
    *,
    required_harnesses: Iterable[str] | None = None,
) -> None:
    """CLONE_REQUEST_STATE to every browser socket of the requester (D9): the modal opens or closes in all
    their tabs, and only theirs (RNF-02)."""
    async with db.session() as session:
        request = await session.get(CloneRequest, request_id)
        project = await session.get(Project, request.project_id) if request is not None else None
        if request is None or project is None:
            return
        event = CloneRequestStateEvent(
            project_id=project.id,
            request_id=request.id,
            status=request.status,
            confirmation=await confirmation(session, request, project, required_harnesses=required_harnesses),
        )
    await manager.send_to_user(owner_id, event)


async def _decision_request(
    session: AsyncSession, user_id: uuid.UUID, project: Project, request_id: uuid.UUID
) -> CloneRequest:
    """The project's request, only for the owner of its machine: 404 when missing, 403 for another user's (RNF-02)."""
    request = await session.get(CloneRequest, request_id)
    if request is None or request.project_id != project.id:
        raise NotFoundError("Pedido de clone não encontrado")
    runner = await session.get(Runner, request.runner_id)
    if runner is None or runner.owner_id != user_id:
        raise PermissionDeniedError("Só quem pediu o clone pode confirmá-lo ou recusá-lo")
    return request


async def confirm(
    session: AsyncSession,
    user_id: uuid.UUID,
    project: Project,
    request_id: uuid.UUID,
    runner_id: uuid.UUID | None = None,
    connections: ConnectionManager = manager,
) -> CloneRequest:
    """Confirms the request on the chosen machine (the pre-selected one by default) and sends CLONE_REQUEST
    there only (RF-06, RF-09). The first confirmation wins: a request already confirmed is returned as is, in
    any tab (D9). A machine that meanwhile got the clone ends the request as succeeded, without cloning."""
    request = await _decision_request(session, user_id, project, request_id)
    async with _owner_lock(user_id):
        await session.refresh(request)
        if request.status != CloneStatus.AWAITING_CONFIRMATION:
            if request.status in (*IN_FLIGHT_CLONE_STATUSES, CloneStatus.SUCCEEDED):
                return request
            raise ConflictError("O pedido de clone já foi encerrado")
        runner = await owned_runner(session, user_id, runner_id or request.runner_id)
        conn = connections.get_runner(runner.id)
        if conn is None or conn.draining:
            raise NoRunnerError("A máquina está offline")
        request.runner_id = runner.id
        request.requested_by_id = user_id
        if conn.serves(project.id):
            request.status = CloneStatus.SUCCEEDED
            request.percent = 100
            request.finished_at = utcnow()
            await session.commit()
            logger.info(
                "Clone request %s confirmed: project %s already on runner %s", request.id, project.id, conn.name
            )
            return request
        request.status = CloneStatus.PENDING
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            raise ConflictError("Já existe um clone ativo do projeto nessa máquina") from None
        logger.info("Clone request %s confirmed: project %s on runner %s", request.id, project.id, conn.name)
        await _send_request(session, request, project, conn)
    return request


async def refuse(session: AsyncSession, user_id: uuid.UUID, project: Project, request_id: uuid.UUID) -> CloneRequest:
    """Refuses a request awaiting confirmation (RF-08): it ends as `refused`, nothing reaches any machine, and
    the caller fails the items that waited on it. Refusing twice is harmless; a confirmed request is a conflict."""
    request = await _decision_request(session, user_id, project, request_id)
    async with _owner_lock(user_id):
        await session.refresh(request)
        if request.status == CloneStatus.REFUSED:
            return request
        if request.status != CloneStatus.AWAITING_CONFIRMATION:
            raise ConflictError("O clone já foi confirmado e não pode mais ser recusado")
        _request_harnesses.pop(request.id, None)
        request.status = CloneStatus.REFUSED
        request.message = REFUSED_MESSAGE
        request.finished_at = utcnow()
        await session.commit()
        logger.info("Clone request %s refused: project %s, runner %s", request.id, project.id, request.runner_id)
    return request
