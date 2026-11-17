"""Clone requests of a project on a machine (epic 3a00a718, D3, D4, D11).

One active request per (project, machine): creation runs under the owner's lock, and the partial unique
index catches what the lock cannot (another backend process); a conflict on insert means the request
already exists and is returned as is (RF-21). Progress writes are rate limited (RNF-06): the runner sends
at most one per second, and the backend writes and broadcasts at most one per second per request, plus
every phase change.
"""

import asyncio
import contextlib
import logging
import time
import uuid
from collections.abc import AsyncIterator
from datetime import datetime
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CloneRequest, CloneStatus, Project, RunnerRepoStat
from app.models.clone import CLONE_CATEGORY_MAX, CLONE_PHASE_MAX
from app.models.enums import ACTIVE_CLONE_STATUSES
from app.models.mixins import utcnow

logger = logging.getLogger(__name__)

# Minimum seconds between two progress writes of the same request, unless the phase changes.
PROGRESS_MIN_INTERVAL_SECONDS = 1.0

_owner_locks: dict[uuid.UUID, asyncio.Lock] = {}
# Last progress written of each active request: (monotonic time, phase).
_last_progress: dict[uuid.UUID, tuple[float, str | None]] = {}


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
    if request is None or request.status not in ACTIVE_CLONE_STATUSES:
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
    if request is None or request.status not in ACTIVE_CLONE_STATUSES:
        return None
    request.status = CloneStatus.SUCCEEDED if succeeded else CloneStatus.FAILED
    if succeeded:
        request.percent = 100
    request.category = None if succeeded else (category or "clone_failed")[:CLONE_CATEGORY_MAX]
    request.message = message
    request.finished_at = utcnow()
    await session.commit()
    return request


async def fail(session: AsyncSession, request: CloneRequest, category: str, message: str) -> None:
    """Ends a request the backend could not hand to the machine (e.g. the socket closed on the send)."""
    forget_progress(request.id)
    request.status = CloneStatus.FAILED
    request.category = category
    request.message = message
    request.finished_at = utcnow()
    await session.commit()


async def record_stats(
    session: AsyncSession, runner_id: uuid.UUID, project_id: uuid.UUID, size_bytes: int, measured_at: datetime
) -> RunnerRepoStat | None:
    """REPO_STATS: keeps the machine's last measured size of the project's clone (D13); None for an unknown
    project."""
    if await session.get(Project, project_id) is None:
        return None
    stat = await session.get(RunnerRepoStat, (runner_id, project_id))
    if stat is None:
        stat = RunnerRepoStat(runner_id=runner_id, project_id=project_id)
        session.add(stat)
    stat.size_bytes = size_bytes
    stat.measured_at = measured_at
    await session.commit()
    return stat
