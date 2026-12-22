"""Cross-project operating picture for the app shell (features 037 & 038).

Read-only aggregate: job counts (running / queued / failed), tokens spent today, a short
recent-activity list, and per-project counts for the home cards. The counts come from the same state
the board shows (``TaskCard.status``) plus in-flight epic jobs (``Epic.job_action``); tokens reuse the
usage aggregation of feature 020.
"""

import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AuditEvent,
    CloneRequest,
    DiscoverTurn,
    Epic,
    EpicRepository,
    Project,
    ProjectRepository,
    TaskCard,
    UsageRecord,
)
from app.models.enums import (
    AuditEventType,
    CardStatus,
    CloneStatus,
    DiscoverTurnStatus,
    EpicStatus,
    PrepareStatus,
)
from app.models.mixins import utcnow
from app.schemas.operations import (
    ActivityItem,
    MultiRepoClones,
    MultiRepoCostSplit,
    MultiRepoEpics,
    MultiRepoOperationsRead,
    MultiRepoPreparation,
    MultiRepoProjects,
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


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _pct(part: int | float, total: int | float) -> float:
    if total <= 0:
        return 0.0
    return round((part / total) * 100.0, 2)


async def multi_repo_metrics(session: AsyncSession, *, days: int = 30) -> MultiRepoOperationsRead:
    """Multi-repository operational indicators over the last `days` days (D19, RF-23, RNF-03)."""
    until = utcnow()
    since = until - timedelta(days=days)

    # 1. Projects (active and created in period) with 2+ active repositories.
    active_counts = (
        await session.execute(
            select(ProjectRepository.project_id, func.count())
            .where(ProjectRepository.unlinked_at.is_(None))
            .group_by(ProjectRepository.project_id)
        )
    ).all()
    repo_count_by_project = {pid: int(cnt) for pid, cnt in active_counts}

    all_projects = (await session.execute(select(Project.id, Project.created_at))).all()
    active_total = len(all_projects)
    active_multi = sum(1 for pid, _ in all_projects if repo_count_by_project.get(pid, 0) >= 2)
    created_projects = [pid for pid, created_at in all_projects if _as_utc(created_at) >= since]
    created_total = len(created_projects)
    created_multi = sum(1 for pid in created_projects if repo_count_by_project.get(pid, 0) >= 2)

    # 2. Epics completed in the period with 2+ repositories in epic_repositories.
    completed_epic_ids = list(
        (
            await session.execute(
                select(Epic.id).where(
                    Epic.status == EpicStatus.COMPLETED,
                    func.coalesce(Epic.completed_at, Epic.updated_at) >= since,
                )
            )
        )
        .scalars()
        .all()
    )
    completed_total = len(completed_epic_ids)
    completed_multi = 0
    if completed_epic_ids:
        epic_repo_counts = (
            await session.execute(
                select(EpicRepository.epic_id, func.count())
                .where(EpicRepository.epic_id.in_(completed_epic_ids))
                .group_by(EpicRepository.epic_id)
            )
        ).all()
        completed_multi = sum(1 for _, cnt in epic_repo_counts if int(cnt) >= 2)

    # 3. Preparation partial failures and recoveries in the period.
    prep_rows = (
        await session.execute(
            select(EpicRepository.epic_id, EpicRepository.prepare_status, EpicRepository.failures).where(
                EpicRepository.updated_at >= since
            )
        )
    ).all()
    partial_failure_epics = {
        epic_id
        for epic_id, status, failures in prep_rows
        if failures > 0 or status == PrepareStatus.FAILED
    }
    recoveries = sum(1 for _, status, failures in prep_rows if failures > 0 and status == PrepareStatus.DONE)

    # 4. Clone waits and failures (planning DiscoverTurn + cards/CloneRequest).
    planning_waiting = int(
        await session.scalar(
            select(func.count())
            .select_from(DiscoverTurn)
            .where(DiscoverTurn.status == DiscoverTurnStatus.WAITING_CLONE, DiscoverTurn.started_at >= since)
        )
        or 0
    )
    planning_failed_errors = (
        await session.execute(
            select(DiscoverTurn.error).where(
                DiscoverTurn.status == DiscoverTurnStatus.FAILED,
                DiscoverTurn.started_at >= since,
                DiscoverTurn.error.is_not(None),
            )
        )
    ).scalars().all()
    planning_failed = sum(1 for err in planning_failed_errors if err is not None and "clon" in err.lower())
    cards_waiting = int(
        await session.scalar(
            select(func.count())
            .select_from(TaskCard)
            .where(
                TaskCard.is_archived.is_(False),
                TaskCard.status == CardStatus.WAITING_CLONE,
                TaskCard.updated_at >= since,
            )
        )
        or 0
    )
    cards_failed = int(
        await session.scalar(
            select(func.count())
            .select_from(CloneRequest)
            .where(CloneRequest.status == CloneStatus.FAILED, CloneRequest.created_at >= since)
        )
        or 0
    )

    # 5. Partial permission blocks recorded in audit_events.
    dispatch_access_denied = int(
        await session.scalar(
            select(func.count())
            .select_from(AuditEvent)
            .where(AuditEvent.type == AuditEventType.DISPATCH_ACCESS_DENIED, AuditEvent.created_at >= since)
        )
        or 0
    )

    # 6. Cost split between project-level planning (repository_id IS NULL) and repository runs.
    cost_rows = (
        await session.execute(
            select(UsageRecord.repository_id.is_(None), func.coalesce(func.sum(UsageRecord.cost_usd), 0))
            .where(UsageRecord.occurred_at >= since)
            .group_by(UsageRecord.repository_id.is_(None))
        )
    ).all()
    planning_cost = 0.0
    repositories_cost = 0.0
    for is_planning, cost_sum in cost_rows:
        if is_planning:
            planning_cost = float(cost_sum or 0.0)
        else:
            repositories_cost = float(cost_sum or 0.0)
    total_cost = planning_cost + repositories_cost

    return MultiRepoOperationsRead(
        days=days,
        since=since,
        until=until,
        projects=MultiRepoProjects(
            active_total=active_total,
            active_multi_repo=active_multi,
            active_multi_repo_pct=_pct(active_multi, active_total),
            created_total=created_total,
            created_multi_repo=created_multi,
            created_multi_repo_pct=_pct(created_multi, created_total),
        ),
        epics=MultiRepoEpics(
            completed_total=completed_total,
            completed_multi_repo=completed_multi,
            completed_multi_repo_pct=_pct(completed_multi, completed_total),
        ),
        preparation=MultiRepoPreparation(
            partial_failures=len(partial_failure_epics),
            recoveries=recoveries,
        ),
        clones=MultiRepoClones(
            planning_waiting=planning_waiting,
            planning_failed=planning_failed,
            cards_waiting=cards_waiting,
            cards_failed=cards_failed,
        ),
        dispatch_access_denied=dispatch_access_denied,
        cost_split=MultiRepoCostSplit(
            planning_cost_usd=round(planning_cost, 6),
            repositories_cost_usd=round(repositories_cost, 6),
            total_cost_usd=round(total_cost, 6),
            planning_pct=_pct(planning_cost, total_cost),
            repositories_pct=_pct(repositories_cost, total_cost),
        ),
    )


__all__ = ["summarize", "multi_repo_metrics", "STATE_BY_STATUS", "RECENT_LIMIT"]
