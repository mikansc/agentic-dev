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
from app.schemas.clone import (
    CloneConfirmationRead,
    CloneConfirmationRepo,
    CloneMachineOption,
    CloneRequestRead,
    MachineCloneRead,
    RepositoryClonesRead,
)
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
    MULTI_REPO_PROTOCOL_VERSION,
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
    RepositoryUnlinkedError,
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


async def active_request(
    session: AsyncSession, repository_id: uuid.UUID, runner_id: uuid.UUID
) -> CloneRequest | None:
    return await session.scalar(
        select(CloneRequest).where(
            CloneRequest.repository_id == repository_id,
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
    repository_id: uuid.UUID | None = None,
    batch_id: uuid.UUID | None = None,
) -> tuple[CloneRequest, bool]:
    """The active request of the repository on the machine, creating it when there is none; returns whether
    it was created. The caller sends CLONE_REQUEST only for a new one, so two clicks clone once (RF-21)."""
    resolved_repo_id = repository_id
    if resolved_repo_id is None:
        resolved_repo_id = (await repository_service.first_active(session, project_id)).id
    async with _owner_lock(owner_id):
        existing = await active_request(session, resolved_repo_id, runner_id)
        if existing is not None:
            return existing, False
        request = CloneRequest(
            project_id=project_id,
            repository_id=resolved_repo_id,
            batch_id=batch_id,
            runner_id=runner_id,
            requested_by_id=requested_by_id,
        )
        session.add(request)
        try:
            await session.commit()
        except IntegrityError:
            # Another process inserted it between the check and the insert: the index kept one (D4).
            await session.rollback()
            existing = await active_request(session, resolved_repo_id, runner_id)
            if existing is None:
                raise
            return existing, False
        logger.info(
            "Clone request %s created: repository %s on runner %s", request.id, resolved_repo_id, runner_id
        )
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
    if not succeeded:
        logger.warning(
            "clone_failed request_id=%s project_id=%s repository_id=%s runner_id=%s category=%s",
            request.id,
            request.project_id,
            request.repository_id,
            request.runner_id,
            request.category,
            extra={
                "event": "clone_failed",
                "request_id": str(request.id),
                "project_id": str(request.project_id),
                "repository_id": str(request.repository_id),
                "runner_id": str(request.runner_id),
                "category": request.category,
            },
        )
    return request


def failure_error(request: CloneRequest, label: str | None = None) -> str:
    """The error of the items that waited on a failed request (RF-20): names the repository when available."""
    detail = request.message or f"categoria {request.category or 'outro'}"
    if label:
        return f"Não foi possível clonar {label}: {detail}"
    return f"Não foi possível clonar o repositório: {detail}"


async def fail(session: AsyncSession, request: CloneRequest, category: str, message: str) -> None:
    """Ends a request the backend could not hand to the machine (e.g. the socket closed on the send)."""
    forget_progress(request.id)
    request.status = CloneStatus.FAILED
    request.category = category
    request.message = message
    request.finished_at = utcnow()
    await session.commit()
    logger.warning(
        "clone_failed request_id=%s project_id=%s repository_id=%s runner_id=%s category=%s",
        request.id,
        request.project_id,
        request.repository_id,
        request.runner_id,
        request.category,
        extra={
            "event": "clone_failed",
            "request_id": str(request.id),
            "project_id": str(request.project_id),
            "repository_id": str(request.repository_id),
            "runner_id": str(request.runner_id),
            "category": request.category,
        },
    )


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
    repository_id: uuid.UUID,
    size_bytes: int,
    measured_at: datetime,
    dirty: bool | None = None,
    branch: str | None = None,
    worktrees_size_bytes: int | None = None,
    clone_path: str | None = None,
) -> RunnerRepoStat | None:
    """REPO_STATS: keeps the machine's last measured size of the repository's clone (D13), the worktrees
    breakdown (v11/v16, D5) and its checkout (local changes, branch; RF-29); None for an unknown repository."""
    if await session.get(ProjectRepository, repository_id) is None:
        return None
    stat = await session.get(RunnerRepoStat, (runner_id, repository_id))
    if stat is None:
        stat = RunnerRepoStat(runner_id=runner_id, repository_id=repository_id)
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
    repository_id: uuid.UUID,
    reason: str,
    *,
    overwrite_reason: bool = True,
    connections: ConnectionManager = manager,
) -> RunnerRepoStat | None:
    """D6: the repository's clone left the machine outside the platform (deleted, corrupt or with another origin)."""
    if connections.clone_deletion_in_progress(runner_id, repository_id):
        logger.info(
            "Repository %s left runner %s during a manual deletion; no external-removal warning",
            repository_id,
            runner_id,
        )
        return None
    link = await session.get(ProjectRepository, repository_id)
    if link is None:
        return None
    stat = await session.get(RunnerRepoStat, (runner_id, repository_id))
    if stat is None:
        stat = RunnerRepoStat(runner_id=runner_id, repository_id=repository_id)
        session.add(stat)
    elif stat.removed_externally_at is not None and not overwrite_reason:
        # RUNNER_REPOS only says it is gone; CLONE_MISSING already classified it (D6).
        return stat
    stat.removed_externally_at = utcnow()
    stat.removal_reason = reason
    stat.size_bytes = None
    stat.worktrees_size_bytes = None
    stat.dirty = None
    stat.branch = None
    runner = await session.get(Runner, runner_id)
    if runner is not None:
        info = dict(runner.system_info or {})
        remaining_repos = [r for r in info.get("repositories", []) if r != str(repository_id)]
        info["repositories"] = remaining_repos
        if remaining_repos:
            other_links = await session.scalar(
                select(ProjectRepository.id).where(
                    ProjectRepository.project_id == link.project_id,
                    ProjectRepository.id.in_([uuid.UUID(r) for r in remaining_repos]),
                    ProjectRepository.unlinked_at.is_(None),
                )
            )
            if other_links is None:
                info["projects"] = [p for p in info.get("projects", []) if p != str(link.project_id)]
        else:
            info["projects"] = [p for p in info.get("projects", []) if p != str(link.project_id)]
        runner.system_info = info
    await session.commit()
    logger.warning("Repository %s clone reported as %s on runner %s", repository_id, reason, runner_id)
    return stat


async def clear_external_removals(
    session: AsyncSession, runner_id: uuid.UUID, repository_ids: Iterable[uuid.UUID]
) -> None:
    """D6: the clone is back (new clone, rescan or reconnect reporting it): the external-removal warning goes."""
    ids = list(repository_ids)
    if not ids:
        return
    await session.execute(
        update(RunnerRepoStat)
        .where(RunnerRepoStat.runner_id == runner_id, RunnerRepoStat.repository_id.in_(ids))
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


async def _latest_request(session: AsyncSession, repository_id: uuid.UUID, runner_id: uuid.UUID) -> CloneRequest | None:
    return await session.scalar(
        select(CloneRequest)
        .where(CloneRequest.repository_id == repository_id, CloneRequest.runner_id == runner_id)
        .order_by(CloneRequest.created_at.desc(), CloneRequest.id.desc())
        .limit(1)
    )


async def machine_state(
    session: AsyncSession,
    project: Project,
    runner: Runner,
    connections: ConnectionManager = manager,
    *,
    repository: ProjectRepository | None = None,
) -> MachineCloneRead:
    link = repository or await repository_service.first_active(session, project.id)
    conn = connections.get_runner(runner.id)
    served = conn.repositories if conn is not None else runner_service.stored_repositories(runner)
    cloned = link.id in served
    latest = await _latest_request(session, link.id, runner.id)
    stat = await session.get(RunnerRepoStat, (runner.id, link.id))
    # A request awaiting confirmation keeps "Clonar": clicking it confirms the request (RF-09).
    in_flight = latest is not None and latest.status in IN_FLIGHT_CLONE_STATUSES
    return MachineCloneRead(
        runner_id=runner.id,
        runner_name=runner.name,
        repository_id=link.id,
        repository_label=link.label,
        online=conn is not None,
        path=known_clone_path(runner, project, stat, link),
        repo_name=repo_name(project, link),
        cloned=cloned,
        clone=CloneRequestRead.model_validate(latest) if latest is not None else None,
        size_bytes=stat.size_bytes if stat is not None else None,
        worktrees_size_bytes=stat.worktrees_size_bytes if stat is not None else None,
        measured_at=stat.measured_at if stat is not None else None,
        removed_externally_at=stat.removed_externally_at if stat is not None else None,
        removal_reason=stat.removal_reason if stat is not None else None,
        dirty=stat.dirty if stat is not None else None,
        branch=stat.branch if stat is not None else None,
        off_default_branch=off_default_branch(stat, project, link),
        can_clone=conn is not None and not cloned and not in_flight,
        can_delete=cloned and conn is not None and conn.supports_clone_delete,
    )


async def project_clones(
    session: AsyncSession, owner_id: uuid.UUID, project: Project, connections: ConnectionManager = manager
) -> list[MachineCloneRead]:
    """The first active repository's clone on each of the user's machines (legacy flat list)."""
    runners = (
        await session.scalars(select(Runner).where(Runner.owner_id == owner_id).order_by(Runner.name, Runner.id))
    ).all()
    repository = await repository_service.first_active(session, project.id)
    return [await machine_state(session, project, runner, connections, repository=repository) for runner in runners]


async def project_clones_by_repository(
    session: AsyncSession, owner_id: uuid.UUID, project: Project, connections: ConnectionManager = manager
) -> list[RepositoryClonesRead]:
    """Clones grouped by active repository of the project across the user's machines (D5, RF-21)."""
    repos = await repository_service.active_repositories(session, project.id)
    runners = (
        await session.scalars(select(Runner).where(Runner.owner_id == owner_id).order_by(Runner.name, Runner.id))
    ).all()
    return [
        RepositoryClonesRead(
            repository_id=repo.id,
            label=repo.label,
            repo_url=repo.repo_url,
            repo_name=repo_name(project, repo),
            default_branch=repo.default_branch,
            machines=[await machine_state(session, project, runner, connections, repository=repo) for runner in runners],
        )
        for repo in repos
    ]


async def notify_state(
    owner_id: uuid.UUID,
    project_id: uuid.UUID,
    runner_id: uuid.UUID,
    repository_id: uuid.UUID | None = None,
) -> None:
    """CLONE_STATE to every browser socket of the machine's owner (D9, D11)."""
    async with db.session() as session:
        project = await session.get(Project, project_id)
        runner = await session.get(Runner, runner_id)
        if project is None or runner is None:
            return
        repository = (
            await session.get(ProjectRepository, repository_id)
            if repository_id is not None
            else await repository_service.first_active(session, project_id)
        )
        machine = await machine_state(session, project, runner, repository=repository)
    await manager.send_to_user(
        owner_id,
        CloneStateEvent(
            project_id=project_id, repository_id=machine.repository_id, runner_id=runner_id, machine=machine
        ),
    )


async def owned_runner(session: AsyncSession, user_id: uuid.UUID, runner_id: uuid.UUID) -> Runner:
    """The user's machine: 404 when missing, 403 when it is another user's (RNF-02)."""
    runner = await session.get(Runner, runner_id)
    if runner is None:
        raise NotFoundError("Runner not found")
    if runner.owner_id != user_id:
        raise PermissionDeniedError("Só o dono da máquina pode clonar projetos nela")
    return runner


async def _send_request(
    session: AsyncSession,
    request: CloneRequest,
    project: Project,
    conn: RunnerConnection,
    repository: ProjectRepository | None = None,
) -> None:
    """CLONE_REQUEST to the machine; a socket that closed on the send fails the request."""
    link = (
        repository
        or await session.get(ProjectRepository, request.repository_id)
        or await repository_service.first_active(session, project.id)
    )
    message = CloneRequestMsg(
        request_id=request.id,
        project_id=project.id,
        repository_id=link.id,
        repo_url=public_repo_url(link.repo_url),
        attempt=request.attempt,
    )
    if await manager.send_to_runner(conn, message):
        logger.info("Clone %s of repository %s sent to runner %s", request.id, link.id, conn.name)
    else:
        await fail(session, request, "runner_offline", "A máquina desconectou antes de receber o pedido")
        logger.warning("Clone %s of repository %s not delivered to runner %s", request.id, link.id, conn.name)


async def request_clone(
    session: AsyncSession,
    user_id: uuid.UUID,
    project: Project,
    runner_id: uuid.UUID,
    *,
    repository: ProjectRepository | None = None,
) -> CloneRequest:
    """"Clonar" in the project settings, already confirmed (D9): the user's machine online without the
    clone gets CLONE_REQUEST, once per active request (RF-09, RF-10, RF-21, RNF-02)."""
    link = repository or await repository_service.first_active(session, project.id)
    if link.unlinked_at is not None:
        raise RepositoryUnlinkedError(
            f"O vínculo '{link.label}' está desvinculado e não aceita novos clones."
        )
    runner = await owned_runner(session, user_id, runner_id)
    conn = manager.get_runner(runner.id)
    if conn is None:
        raise NoRunnerError("A máquina está offline")
    if conn.serves_repository(link.id):
        raise AlreadyClonedError("O repositório já está clonado nessa máquina")
    awaiting = await owner_request(session, user_id, project.id, repository_id=link.id)
    if awaiting is not None and awaiting.status == CloneStatus.AWAITING_CONFIRMATION:
        return await confirm(session, user_id, project, awaiting.id, runner.id)
    request, created = await create_request(
        session,
        owner_id=user_id,
        project_id=project.id,
        repository_id=link.id,
        runner_id=runner.id,
        requested_by_id=user_id,
    )
    if created:
        await _send_request(session, request, project, conn, repository=link)
    else:
        logger.info("Clone %s of repository %s on runner %s already active", request.id, link.id, conn.name)
    return request


async def rescan(
    session: AsyncSession,
    user_id: uuid.UUID,
    runner_id: uuid.UUID,
    project: Project | None = None,
    *,
    repository: ProjectRepository | None = None,
) -> Runner:
    """"Verificar agora" (RF-26, D11): RUNNER_RESCAN to the user's machine."""
    if repository is not None and repository.unlinked_at is not None:
        raise RepositoryUnlinkedError(
            f"O vínculo '{repository.label}' está desvinculado e não pode ser verificado."
        )
    runner = await owned_runner(session, user_id, runner_id)
    conn = manager.get_runner(runner.id)
    if conn is None:
        raise NoRunnerError("A máquina está offline")
    if repository is not None:
        links = [repository]
    elif project is not None:
        links = await repository_service.active_repositories(session, project.id)
    else:
        links = await _served_repositories(session, conn.repositories)
    message = RunnerRescan(
        repositories=[
            RunnerRescanProject(
                project_id=link.project_id,
                repository_id=link.id,
                repo_url=public_repo_url(link.repo_url),
            )
            for link in links
        ]
    )
    if not await manager.send_to_runner(conn, message):
        raise NoRunnerError("A máquina está offline")
    logger.info("Rescan requested on runner %s for %d repository(ies)", conn.name, len(message.repositories))
    return runner


async def _served_repositories(
    session: AsyncSession, repository_ids: frozenset[uuid.UUID]
) -> list[ProjectRepository]:
    """Active repository links the machine serves, to verify and measure them (v11/v16, D5)."""
    if not repository_ids:
        return []
    rows = await session.scalars(
        select(ProjectRepository)
        .where(ProjectRepository.id.in_(repository_ids), ProjectRepository.unlinked_at.is_(None))
        .order_by(ProjectRepository.project_id, ProjectRepository.position, ProjectRepository.id)
    )
    return list(rows)


# ---------- manual deletion of a clone (epic 2866c246, D2, D3, D4) ----------

# What the settings show behind each job kind that keeps a clone from being deleted (D4).
_ACTIVE_JOB_LABELS = {
    "card": "Card em execução",
    "epic": "Épico em execução",
    "discover": "Conversa de descoberta em execução",
}


def _active_jobs_for(
    conn: RunnerConnection, repository_ids: set[uuid.UUID], project_id: uuid.UUID
) -> list[CloneDeleteActiveJob]:
    """Jobs still running on the machine that use any repository link sharing the clone folder (D5, RNF-02)."""
    return [
        CloneDeleteActiveJob(
            job_id=job_id,
            kind=job.kind.value,
            label=_ACTIVE_JOB_LABELS.get(job.kind.value, job.kind.value),
        )
        for job_id, job in conn.active_jobs.items()
        if (job.repository_ids & repository_ids) or (not job.repository_ids and job.project_id == project_id)
    ]


async def _request_deletion(
    project: Project,
    conn: RunnerConnection,
    connections: ConnectionManager,
    *,
    force: bool,
    repository: ProjectRepository | None = None,
) -> CloneDeleteResult:
    """Sends CLONE_DELETE and waits for its correlated result, dropping the Future on timeout or disconnect."""
    link = _loaded_repository(project, repository)
    assert link is not None
    request_id = uuid.uuid4()
    future = connections.reserve_clone_delete(conn, link.id, request_id)
    message = CloneDelete(
        request_id=request_id,
        project_id=project.id,
        repository_id=link.id,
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
            connections.forget_clone_delete(request_id)
            raise
        connections.forget_clone_delete(request_id)
        raise NoRunnerError("A máquina desconectou durante a exclusão") from None


async def _forget_deleted_clone(
    session: AsyncSession,
    same_slug_links: list[ProjectRepository],
    runner: Runner,
    conn: RunnerConnection,
) -> set[uuid.UUID]:
    """The clone no longer exists: remove every link with the same slug from served state and stats (D5)."""
    same_slug_ids = {link.id for link in same_slug_links}
    conn.repositories = conn.repositories - same_slug_ids
    for link in same_slug_links:
        stat = await session.get(RunnerRepoStat, (runner.id, link.id))
        if stat is not None:
            await session.delete(stat)
    remaining_active_projects: set[uuid.UUID] = set()
    if conn.repositories:
        rows = await session.scalars(
            select(ProjectRepository.project_id).where(
                ProjectRepository.id.in_(conn.repositories),
                ProjectRepository.unlinked_at.is_(None),
            )
        )
        remaining_active_projects = set(rows)
    conn.projects = frozenset(remaining_active_projects)
    info = dict(runner.system_info or {})
    info["repositories"] = sorted(str(rid) for rid in conn.repositories)
    info["projects"] = sorted(str(pid) for pid in conn.projects)
    slug = same_slug_links[0].repo_slug if same_slug_links else None
    repos = list(info.get("repos", []))
    if slug is not None:
        repos = [repo for repo in repos if runner_service.repo_slug(str(repo)) != slug]
    info["repos"] = sorted(repos)
    runner.system_info = info
    await session.commit()
    return {link.project_id for link in same_slug_links if link.unlinked_at is None}


async def delete_clone(
    session: AsyncSession,
    user_id: uuid.UUID,
    project: Project,
    runner_id: uuid.UUID,
    *,
    repository: ProjectRepository | None = None,
    force: bool = False,
    confirm_name: str | None = None,
    connections: ConnectionManager = manager,
) -> MachineCloneRead:
    """DELETE of the repository's clone on the user's machine (D5, D18)."""
    link = repository or await repository_service.first_active(session, project.id)
    if link.unlinked_at is not None:
        raise RepositoryUnlinkedError(
            f"O vínculo '{link.label}' está desvinculado e não permite excluir o clone por aqui."
        )
    runner = await owned_runner(session, user_id, runner_id)
    expected = repo_name(project, link)
    if force and (expected is None or (confirm_name or "").strip() != expected):
        raise CloneConfirmNameMismatchError("Para forçar a exclusão, confirme o nome do repositório")
    conn = connections.get_runner(runner.id)
    if conn is None:
        raise NoRunnerError("A máquina está offline")
    if not conn.supports_clone_delete:
        raise RunnerOutdatedError("A máquina precisa do runner v11 ou superior para excluir clones")
    if not conn.serves_repository(link.id):
        raise CloneNotFoundError("O repositório não está clonado nessa máquina")

    same_slug_links = list(
        await session.scalars(select(ProjectRepository).where(ProjectRepository.repo_slug == link.repo_slug))
    )
    if not same_slug_links:
        same_slug_links = [link]
    same_slug_ids = {item.id for item in same_slug_links}

    in_flight_req = await session.scalar(
        select(CloneRequest.id).where(
            CloneRequest.repository_id.in_(same_slug_ids),
            CloneRequest.runner_id == runner.id,
            CloneRequest.status.in_(IN_FLIGHT_CLONE_STATUSES),
        )
    )
    if in_flight_req is not None:
        raise CloneInProgressError("Há um clone deste repositório em andamento nessa máquina")
    jobs = _active_jobs_for(conn, same_slug_ids, project.id)
    if jobs:
        raise CloneActiveJobsError(
            "Há jobs ativos usando este clone nessa máquina",
            active_jobs=[job.model_dump(mode="json") for job in jobs],
        )

    acquired: list[uuid.UUID] = []
    for rid in sorted(same_slug_ids):
        if not connections.begin_clone_deletion(runner.id, rid):
            for prev in acquired:
                connections.end_clone_deletion(runner.id, prev)
            raise CloneDeleteInProgressError("Já existe uma exclusão deste clone em andamento nessa máquina")
        acquired.append(rid)
    try:
        result = await _request_deletion(project, conn, connections, force=force, repository=link)
        if result.resolved_repository_id != link.id:
            raise CloneDeleteFailedError("A máquina respondeu por outro repositório")
        if result.status in ("deleted", "not_found"):
            affected_projects = await _forget_deleted_clone(session, same_slug_links, runner, conn)
            logger.info("Clone of repository %s deleted on runner %s (%s)", link.id, conn.name, result.status)
            for item in same_slug_links:
                if item.unlinked_at is None:
                    await notify_state(runner.owner_id, item.project_id, runner.id, repository_id=item.id)
            await connections.send_runner_status(runner.owner_id, affected_projects)
            return await machine_state(session, project, runner, connections, repository=link)
        if result.status == "blocked_active_jobs":
            raise CloneActiveJobsError(
                "Há jobs ativos usando este clone nessa máquina",
                active_jobs=[job.model_dump(mode="json") for job in result.active_jobs],
            )
        if result.status == "blocked_git_pending":
            raise CloneGitPendingError(
                "Há alterações ou commits não enviados no clone",
                git_issues=[issue.model_dump(mode="json") for issue in result.git_issues],
            )
        raise CloneDeleteFailedError(result.message or "A máquina não conseguiu excluir o clone")
    finally:
        for rid in acquired:
            connections.end_clone_deletion(runner.id, rid)


# ---------- the clone a dispatch asks for (RF-01, RF-06 to RF-09, D4, D9) ----------


async def owner_request(
    session: AsyncSession,
    owner_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    repository_id: uuid.UUID | None = None,
) -> CloneRequest | None:
    """The owner's active request of the project (or specific repository), on any of their machines."""
    stmt = (
        select(CloneRequest)
        .join(Runner, Runner.id == CloneRequest.runner_id)
        .where(
            Runner.owner_id == owner_id,
            CloneRequest.project_id == project_id,
            CloneRequest.status.in_(ACTIVE_CLONE_STATUSES),
        )
    )
    if repository_id is not None:
        stmt = stmt.where(CloneRequest.repository_id == repository_id)
    return await session.scalar(stmt.order_by(CloneRequest.created_at, CloneRequest.id).limit(1))


async def owner_batch_request(session: AsyncSession, owner_id: uuid.UUID, project_id: uuid.UUID) -> CloneRequest | None:
    """The oldest active request of a batch of the owner for the project, on any of their machines (D5, D14)."""
    return await session.scalar(
        select(CloneRequest)
        .join(Runner, Runner.id == CloneRequest.runner_id)
        .where(
            Runner.owner_id == owner_id,
            CloneRequest.project_id == project_id,
            CloneRequest.batch_id.is_not(None),
            CloneRequest.status.in_(ACTIVE_CLONE_STATUSES),
        )
        .order_by(CloneRequest.created_at, CloneRequest.id)
        .limit(1)
    )


async def batch_requests(session: AsyncSession, batch_id: uuid.UUID) -> list[CloneRequest]:
    rows = await session.scalars(
        select(CloneRequest).where(CloneRequest.batch_id == batch_id).order_by(CloneRequest.created_at, CloneRequest.id)
    )
    return list(rows)


def least_busy(conns: list[RunnerConnection]) -> RunnerConnection | None:
    """The machine with the lowest occupation, slot jobs over its `max_parallel` (RF-06); by name on a tie."""
    return min(
        conns, key=lambda c: (c.slot_jobs / max(c.max_parallel, 1), c.slot_jobs, c.name, c.runner_id), default=None
    )


def _best_for_batch(
    conns: list[RunnerConnection], required_repo_ids: Iterable[uuid.UUID]
) -> RunnerConnection | None:
    """Machine with fewest missing repositories, tie-breaking by least_busy (D14)."""
    wanted = list(required_repo_ids)
    return min(
        conns,
        key=lambda c: (
            sum(1 for rid in wanted if not c.serves_repository(rid)),
            c.slot_jobs / max(c.max_parallel, 1),
            c.slot_jobs,
            c.name,
            c.runner_id,
        ),
        default=None,
    )


async def open_for_dispatch(
    session: AsyncSession,
    owner_id: uuid.UUID,
    project_id: uuid.UUID,
    connections: ConnectionManager = manager,
    *,
    required_harnesses: Iterable[str] = (),
    repository_ids: Iterable[uuid.UUID] | None = None,
    min_protocol: int | None = None,
) -> tuple[CloneRequest | None, bool]:
    """Opens a single request (1 repo) or a batch of awaiting_confirmation requests (>1 repo) for dispatch."""
    required = frozenset(required_harnesses)
    if repository_ids is not None:
        wanted_ids = list(dict.fromkeys(repository_ids))
    else:
        wanted_ids = [(await repository_service.first_active(session, project_id)).id]

    async with _owner_lock(owner_id):
        if len(wanted_ids) <= 1:
            target_repo_id = wanted_ids[0]
            existing = await owner_request(session, owner_id, project_id, repository_id=target_repo_id)
            if existing is not None:
                if required and existing.status == CloneStatus.AWAITING_CONFIRMATION:
                    _request_harnesses[existing.id] = _request_harnesses.get(existing.id, frozenset()) | required
                return existing, False
            compatible = [
                c
                for c in connections.dispatchable_runners(owner_id)
                if c.supports(required) and (min_protocol is None or c.protocol_version >= min_protocol)
            ]
            machine = least_busy(compatible)
            if machine is None:
                return None, False
            request = CloneRequest(
                project_id=project_id,
                repository_id=target_repo_id,
                runner_id=machine.runner_id,
                requested_by_id=owner_id,
                status=CloneStatus.AWAITING_CONFIRMATION,
            )
            session.add(request)
            try:
                await session.commit()
            except IntegrityError:
                await session.rollback()
                existing = await owner_request(session, owner_id, project_id, repository_id=target_repo_id)
                if existing is None:
                    raise
                if required and existing.status == CloneStatus.AWAITING_CONFIRMATION:
                    _request_harnesses[existing.id] = _request_harnesses.get(existing.id, frozenset()) | required
                return existing, False
            if required:
                _request_harnesses[request.id] = required
            logger.info(
                "Clone request %s awaiting confirmation: repository %s, pre-selected runner %s",
                request.id,
                target_repo_id,
                machine.name,
            )
            return request, True

        # Multi-repository batch (D5, D14): requires v16+ machine.
        existing_batch_req = await owner_batch_request(session, owner_id, project_id)
        if existing_batch_req is not None:
            if required and existing_batch_req.status == CloneStatus.AWAITING_CONFIRMATION:
                _request_harnesses[existing_batch_req.id] = (
                    _request_harnesses.get(existing_batch_req.id, frozenset()) | required
                )
            return existing_batch_req, False

        effective_min = min_protocol if min_protocol is not None else MULTI_REPO_PROTOCOL_VERSION
        compatible = [
            c
            for c in connections.dispatchable_runners(owner_id)
            if c.supports(required) and c.protocol_version >= effective_min
        ]
        machine = _best_for_batch(compatible, wanted_ids)
        if machine is None:
            return None, False
        missing_ids = [rid for rid in wanted_ids if not machine.serves_repository(rid)]
        if not missing_ids:
            return None, False
        batch_id = uuid.uuid4()
        created_reqs: list[CloneRequest] = []
        for rid in missing_ids:
            req = CloneRequest(
                project_id=project_id,
                repository_id=rid,
                batch_id=batch_id,
                runner_id=machine.runner_id,
                requested_by_id=owner_id,
                status=CloneStatus.AWAITING_CONFIRMATION,
            )
            session.add(req)
            created_reqs.append(req)
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            existing = await owner_request(session, owner_id, project_id)
            if existing is None:
                raise
            return existing, False
        head = created_reqs[0]
        if required:
            _request_harnesses[head.id] = required
        logger.info(
            "Clone batch %s awaiting confirmation (%d missing repos), pre-selected runner %s",
            batch_id,
            len(created_reqs),
            machine.name,
        )
        return head, True


async def confirmation(
    session: AsyncSession,
    request: CloneRequest,
    project: Project,
    connections: ConnectionManager = manager,
    *,
    required_harnesses: Iterable[str] | None = None,
) -> CloneConfirmationRead | None:
    """What the modal shows for a request or batch awaiting confirmation (D5, D12, D14)."""
    if request.status != CloneStatus.AWAITING_CONFIRMATION:
        return None
    runner = await session.get(Runner, request.runner_id)
    if runner is None:
        return None
    batch = await batch_requests(session, request.batch_id) if request.batch_id is not None else [request]
    awaiting = [r for r in batch if r.status == CloneStatus.AWAITING_CONFIRMATION]
    if not awaiting:
        return None
    required = (
        frozenset(required_harnesses)
        if required_harnesses is not None
        else _request_harnesses.get(request.id, frozenset())
    )
    is_batch = request.batch_id is not None
    link_rows = list(
        await session.scalars(
            select(ProjectRepository)
            .where(ProjectRepository.id.in_([r.repository_id for r in awaiting]))
            .order_by(ProjectRepository.position, ProjectRepository.created_at, ProjectRepository.id)
        )
    )
    links_by_id = {link.id: link for link in link_rows}
    if is_batch:
        all_active = await repository_service.active_repositories(session, project.id)
        check_ids = [link.id for link in all_active] or [r.repository_id for r in awaiting]
        conns = [
            c
            for c in connections.dispatchable_runners(runner.owner_id)
            if c.supports(required)
            and c.protocol_version >= MULTI_REPO_PROTOCOL_VERSION
            and not c.serves_all(check_ids)
        ]
    else:
        target_repo_id = request.repository_id
        check_ids = [target_repo_id]
        conns = [
            c
            for c in connections.dispatchable_runners(runner.owner_id)
            if not c.serves_repository(target_repo_id) and c.supports(required)
        ]
    first_link = link_rows[0] if link_rows else await repository_service.first_active(session, project.id)
    machines: list[CloneMachineOption] = []
    for conn in conns:
        row = await session.get(Runner, conn.runner_id)
        stat = await session.get(RunnerRepoStat, (conn.runner_id, first_link.id)) if row is not None else None
        missing_count = sum(1 for rid in check_ids if not conn.serves_repository(rid))
        machines.append(
            CloneMachineOption(
                runner_id=conn.runner_id,
                runner_name=conn.name,
                path=known_clone_path(row, project, stat, first_link) if row is not None else None,
                slot_jobs=conn.slot_jobs,
                max_parallel=conn.max_parallel,
                missing=missing_count,
            )
        )
    selected = _best_for_batch(conns, check_ids) if is_batch else least_busy(conns)
    repos_read: list[CloneConfirmationRepo] = []
    for req in awaiting:
        link = links_by_id.get(req.repository_id)
        if link is None:
            continue
        try:
            owner, repo_part = parse_repo_url(link.repo_url)
            slug = f"{owner}/{repo_part}"
        except ValueError:
            slug = link.repo_url
        repos_read.append(CloneConfirmationRepo(repository_id=link.id, label=link.label, repo=slug))
    primary_slug = repos_read[0].repo if repos_read else first_link.repo_slug
    return CloneConfirmationRead(
        request_id=request.id,
        batch_id=request.batch_id,
        project_id=project.id,
        project_name=project.name,
        repo=primary_slug,
        repositories=repos_read,
        machines=machines,
        runner_id=selected.runner_id if selected is not None else None,
        created_at=request.created_at,
    )


async def pending_confirmation(
    session: AsyncSession, user_id: uuid.UUID, project: Project, connections: ConnectionManager = manager
) -> CloneConfirmationRead | None:
    """The project's request/batch waiting for the user's confirmation, so a reload shows the modal again."""
    request = await owner_request(session, user_id, project.id)
    return await confirmation(session, request, project, connections) if request is not None else None


async def settle_found(
    session: AsyncSession, owner_id: uuid.UUID, repository_id: uuid.UUID, runner_id: uuid.UUID
) -> tuple[CloneRequest, uuid.UUID] | None:
    """The machine reported the repository's clone (RUNNER_REPOS) while an awaiting request waited for it."""
    async with _owner_lock(owner_id):
        request = await session.scalar(
            select(CloneRequest)
            .join(Runner, Runner.id == CloneRequest.runner_id)
            .where(
                Runner.owner_id == owner_id,
                CloneRequest.repository_id == repository_id,
                CloneRequest.status == CloneStatus.AWAITING_CONFIRMATION,
            )
            .order_by(CloneRequest.created_at, CloneRequest.id)
            .limit(1)
        )
        if request is None:
            return None
        preselected = request.runner_id
        _request_harnesses.pop(request.id, None)
        request.runner_id = runner_id
        request.status = CloneStatus.SUCCEEDED
        request.percent = 100
        request.finished_at = utcnow()
        await session.commit()
        logger.info(
            "Clone request %s ended: repository %s found on runner %s", request.id, repository_id, runner_id
        )
        return request, preselected


async def notify_request(
    owner_id: uuid.UUID,
    request_id: uuid.UUID,
    *,
    required_harnesses: Iterable[str] | None = None,
) -> None:
    """CLONE_REQUEST_STATE to every browser socket of the requester (D9)."""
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


async def _decision_requests(
    session: AsyncSession, user_id: uuid.UUID, project: Project, target_id: uuid.UUID
) -> list[CloneRequest]:
    """Resolves a single request or a batch by `request_id` or `batch_id`, enforcing ownership (RNF-02)."""
    req = await session.get(CloneRequest, target_id)
    if req is not None and req.project_id == project.id:
        requests = await batch_requests(session, req.batch_id) if req.batch_id is not None else [req]
    else:
        requests = [
            r for r in await batch_requests(session, target_id) if r.project_id == project.id
        ]
    if not requests:
        raise NotFoundError("Pedido de clone não encontrado")
    runner = await session.get(Runner, requests[0].runner_id)
    if runner is None or runner.owner_id != user_id:
        raise PermissionDeniedError("Só quem pediu o clone pode confirmá-lo ou recusá-lo")
    return requests


async def confirm(
    session: AsyncSession,
    user_id: uuid.UUID,
    project: Project,
    request_or_batch_id: uuid.UUID,
    runner_id: uuid.UUID | None = None,
    connections: ConnectionManager = manager,
) -> CloneRequest:
    """Confirms a single request or batch on the chosen machine (D5, D14)."""
    requests = await _decision_requests(session, user_id, project, request_or_batch_id)
    async with _owner_lock(user_id):
        for r in requests:
            await session.refresh(r)
        awaiting = [r for r in requests if r.status == CloneStatus.AWAITING_CONFIRMATION]
        if not awaiting:
            if any(r.status in (*IN_FLIGHT_CLONE_STATUSES, CloneStatus.SUCCEEDED) for r in requests):
                return requests[0]
            raise ConflictError("O pedido de clone já foi encerrado")
        chosen_runner_id = runner_id or awaiting[0].runner_id
        runner = await owned_runner(session, user_id, chosen_runner_id)
        conn = connections.get_runner(runner.id)
        if conn is None or conn.draining:
            raise NoRunnerError("A máquina está offline")
        if awaiting[0].batch_id is not None and not conn.supports_multi_repo:
            raise RunnerOutdatedError(
                "Atualize o Local Runner para a versão mais recente (protocolo v16) para clonar em lote."
            )
        for req in awaiting:
            req.runner_id = runner.id
            req.requested_by_id = user_id
            if conn.serves_repository(req.repository_id):
                req.status = CloneStatus.SUCCEEDED
                req.percent = 100
                req.finished_at = utcnow()
            else:
                req.status = CloneStatus.PENDING
        batch_id = awaiting[0].batch_id
        if batch_id is not None:
            # The batch was opened for what the pre-selected machine lacked; the modal counts, per machine, every
            # repository of the project it lacks (UC032). Confirming on another machine clones all of them, in
            # the same batch (R6).
            in_batch = {r.repository_id for r in requests}
            for link in await repository_service.active_repositories(session, project.id):
                if link.id in in_batch or conn.serves_repository(link.id):
                    continue
                if await owner_request(session, user_id, project.id, repository_id=link.id) is not None:
                    continue
                extra = CloneRequest(
                    project_id=project.id,
                    repository_id=link.id,
                    batch_id=batch_id,
                    runner_id=runner.id,
                    requested_by_id=user_id,
                    status=CloneStatus.PENDING,
                )
                session.add(extra)
                awaiting.append(extra)
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            raise ConflictError("Já existe um clone ativo de um dos repositórios nessa máquina") from None
        logger.info("Clone request/batch %s confirmed: project %s on runner %s", request_or_batch_id, project.id, conn.name)
        for req in awaiting:
            if req.status == CloneStatus.PENDING:
                await _send_request(session, req, project, conn)
        return awaiting[0]


async def refuse(
    session: AsyncSession, user_id: uuid.UUID, project: Project, request_or_batch_id: uuid.UUID
) -> CloneRequest:
    """Refuses a single request or batch awaiting confirmation (RF-08, D14)."""
    requests = await _decision_requests(session, user_id, project, request_or_batch_id)
    async with _owner_lock(user_id):
        for r in requests:
            await session.refresh(r)
        if all(r.status == CloneStatus.REFUSED for r in requests):
            return requests[0]
        awaiting = [r for r in requests if r.status == CloneStatus.AWAITING_CONFIRMATION]
        if not awaiting:
            raise ConflictError("O clone já foi confirmado e não pode mais ser recusado")
        for req in awaiting:
            _request_harnesses.pop(req.id, None)
            req.status = CloneStatus.REFUSED
            req.message = REFUSED_MESSAGE
            req.finished_at = utcnow()
        await session.commit()
        logger.info("Clone request/batch %s refused: project %s", request_or_batch_id, project.id)
        return awaiting[0]
