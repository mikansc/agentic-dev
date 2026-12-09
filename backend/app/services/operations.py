"""Cross-project operating picture for the app shell (feature 037).

Read-only aggregate: job counts (running / queued / failed), tokens spent today, and a short
recent-activity list. The counts come from the same state the board shows (``TaskCard.status``) plus
in-flight epic jobs (``Epic.job_action``); tokens reuse the usage aggregation of feature 020.
"""

import uuid
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Epic, Project, TaskCard
from app.models.enums import CardStatus
from app.schemas.operations import ActivityItem, OperationsCounts, OperationsSummaryRead, TokensToday
from app.services import usage as usage_service
from app.services.errors import NotFoundError

RECENT_LIMIT = 8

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


async def _count_cards(session: AsyncSession, statuses: tuple[CardStatus, ...], project_id: uuid.UUID | None) -> int:
    stmt = (
        select(func.count())
        .select_from(TaskCard)
        .where(TaskCard.is_archived.is_(False), TaskCard.status.in_(statuses))
    )
    if project_id is not None:
        stmt = stmt.where(TaskCard.project_id == project_id)
    return int((await session.execute(stmt)).scalar_one())


async def _count_epic_jobs(session: AsyncSession, project_id: uuid.UUID | None) -> tuple[int, int]:
    """(running, queued) epic jobs: in-flight when ``job_action`` is set, dispatched once ``job_id`` exists."""
    base = select(func.count()).select_from(Epic).where(Epic.archived_at.is_(None), Epic.job_action.is_not(None))
    if project_id is not None:
        base = base.where(Epic.project_id == project_id)
    total = int((await session.execute(base)).scalar_one())
    running = int((await session.execute(base.where(Epic.job_id.is_not(None)))).scalar_one())
    return running, total - running


async def _tokens_today(
    session: AsyncSession, project_id: uuid.UUID | None, tz: ZoneInfo
) -> TokensToday:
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
    instance-wide summary is simply unfiltered.
    """
    if project_id is not None and await session.get(Project, project_id) is None:
        raise NotFoundError("Projeto não encontrado")

    running = await _count_cards(session, (CardStatus.RUNNING,), project_id)
    queued = await _count_cards(session, QUEUED_STATUSES, project_id)
    failed = await _count_cards(session, FAILED_STATUSES, project_id)
    epic_running, epic_queued = await _count_epic_jobs(session, project_id)
    running += epic_running
    queued += epic_queued

    tz = _timezone(tz_name)
    return OperationsSummaryRead(
        counts=OperationsCounts(running=running, queued=queued, failed=failed),
        tokens_today=await _tokens_today(session, project_id, tz),
        recent=await _recent(session, project_id),
    )


__all__ = ["summarize", "STATE_BY_STATUS", "RECENT_LIMIT"]
