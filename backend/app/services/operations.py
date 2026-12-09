"""Cross-project operating picture for the app shell (features 037 & 038).

Read-only aggregate: job counts (running / queued / failed), tokens spent today, a short
recent-activity list, and per-project counts for the home cards. The counts come from the same state
the board shows (``TaskCard.status``) plus in-flight epic jobs (``Epic.job_action``); tokens reuse the
usage aggregation of feature 020.
"""

import uuid
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Epic, Project, TaskCard
from app.models.enums import CardStatus
from app.schemas.operations import (
    ActivityItem,
    OperationsCounts,
    OperationsSummaryRead,
    ProjectOperations,
    TokensToday,
)
from app.services import usage as usage_service
from app.services.errors import NotFoundError

RECENT_LIMIT = 8

RUNNING_STATUSES = (CardStatus.RUNNING,)
QUEUED_STATUSES = (CardStatus.QUEUED, CardStatus.WAITING_SLOT, CardStatus.WAITING_CLONE)
FAILED_STATUSES = (CardStatus.FAILED, CardStatus.RUNNER_DISCONNECTED)

# Card status -> summary vocabulary of the shell (contracts/operations-summary.md). `idle` is absent:
# an idle card has no recent change and never reaches the recent list.
STATE_BY_STATUS: dict[CardStatus, str] = {
    CardStatus.RUNNING: "running",
    CardStatus.QUEUED: "queued",
    CardStatus.WAITING_SLOT: "queued",
    CardStatus.WAITING_CLONE: "queued",
    CardStatus.READY_FOR_REVIEW: "ready_for_review",
    CardStatus.SUCCESS: "success",
    CardStatus.FAILED: "failed",
    CardStatus.RUNNER_DISCONNECTED: "failed",
    CardStatus.CANCELLED: "cancelled",
}


def _timezone(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


async def _card_counts_by_project(
    session: AsyncSession, statuses: tuple[CardStatus, ...]
) -> dict[uuid.UUID, int]:
    """Cards in `statuses`, counted per project (feature 038, for the home chips)."""
    rows = await session.execute(
        select(TaskCard.project_id, func.count())
        .where(TaskCard.is_archived.is_(False), TaskCard.status.in_(statuses))
        .group_by(TaskCard.project_id)
    )
    return {project_id: int(count) for project_id, count in rows.all()}


async def _epic_counts_by_project(session: AsyncSession) -> tuple[dict[uuid.UUID, int], dict[uuid.UUID, int]]:
    """(running, queued) epic jobs per project: dispatched once ``job_id`` exists, else queued."""
    rows = (
        await session.execute(
            select(Epic.project_id, Epic.job_id).where(
                Epic.archived_at.is_(None), Epic.job_action.is_not(None)
            )
        )
    ).all()
    running: dict[uuid.UUID, int] = {}
    queued: dict[uuid.UUID, int] = {}
    for project_id, job_id in rows:
        bucket = running if job_id is not None else queued
        bucket[project_id] = bucket.get(project_id, 0) + 1
    return running, queued


async def _tokens_today(session: AsyncSession, project_id: uuid.UUID | None, tz: ZoneInfo) -> TokensToday:
    today = datetime.now(tz).date()
    summary = await usage_service.summarize(
        session, date_from=today, date_to=today, tz_name=str(tz), project_id=project_id
    )
    return TokensToday(total=summary.totals.tokens.total, cost_usd=float(summary.totals.cost_usd or 0.0))


async def _recent(session: AsyncSession, project_id: uuid.UUID | None) -> list[ActivityItem]:
    stmt = (
        select(TaskCard, Project.name)
        .join(Project, Project.id == TaskCard.project_id)
        .where(TaskCard.is_archived.is_(False), TaskCard.status != CardStatus.IDLE)
        .order_by(TaskCard.updated_at.desc())
        .limit(RECENT_LIMIT)
    )
    if project_id is not None:
        stmt = stmt.where(TaskCard.project_id == project_id)
    rows = (await session.execute(stmt)).all()
    items: list[ActivityItem] = []
    for card, project_name in rows:
        state = STATE_BY_STATUS.get(card.status)
        if state is None:
            continue
        items.append(
            ActivityItem(
                id=str(card.id),
                project_id=str(card.project_id),
                project_name=project_name,
                kind="card",
                state=state,
                title=card.title,
                updated_at=card.updated_at,
            )
        )
    return items


async def summarize(
    session: AsyncSession, *, project_id: uuid.UUID | None = None, tz_name: str = "UTC"
) -> OperationsSummaryRead:
    """The operating picture for the signed-in caller; ``project_id`` narrows it to one project.

    Every signed-in user shares the instance's projects (there is no per-project ACL), so the
    instance-wide summary is simply unfiltered. The instance counts are the sum of the per-project
    counts, so the two never disagree.
    """
    if project_id is not None and await session.get(Project, project_id) is None:
        raise NotFoundError("Projeto não encontrado")

    if project_id is not None:
        project_ids = [project_id]
    else:
        project_ids = list((await session.execute(select(Project.id))).scalars().all())

    card_running = await _card_counts_by_project(session, RUNNING_STATUSES)
    card_queued = await _card_counts_by_project(session, QUEUED_STATUSES)
    card_failed = await _card_counts_by_project(session, FAILED_STATUSES)
    epic_running, epic_queued = await _epic_counts_by_project(session)

    projects = [
        ProjectOperations(
            project_id=str(pid),
            running=card_running.get(pid, 0) + epic_running.get(pid, 0),
            queued=card_queued.get(pid, 0) + epic_queued.get(pid, 0),
            failed=card_failed.get(pid, 0),
        )
        for pid in project_ids
    ]

    tz = _timezone(tz_name)
    return OperationsSummaryRead(
        counts=OperationsCounts(
            running=sum(p.running for p in projects),
            queued=sum(p.queued for p in projects),
            failed=sum(p.failed for p in projects),
        ),
        tokens_today=await _tokens_today(session, project_id, tz),
        recent=await _recent(session, project_id),
        projects=projects,
    )


__all__ = ["summarize", "STATE_BY_STATUS", "RECENT_LIMIT"]
