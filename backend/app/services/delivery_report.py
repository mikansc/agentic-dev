"""Builds the one-page report of a delivery with a fixed number of queries (five, whatever the
number of cards and runs), grouped in Python (research R8)."""

import uuid
from collections import defaultdict
from collections.abc import Iterable
from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from app.models import (
    AgentRun,
    AgentRunStatus,
    Delivery,
    DeliveryArchiveAction,
    DeliveryPhase,
    KanbanColumn,
    PipelineScope,
    TaskCard,
)
from app.schemas.delivery import DeliverySummary
from app.schemas.delivery_report import (
    ArchiveEventRead,
    CardReport,
    DeliveryReport,
    ProjectRef,
    RunResult,
    RunSummaryItem,
    StageReport,
)
from app.services.errors import NotFoundError

# Runs that produced a result; pending and skipped ones only count in the summary.
RESULT_STATUSES = (AgentRunStatus.SUCCESS, AgentRunStatus.FAILED, AgentRunStatus.CANCELLED)
TARGET_ORDER = {target: i for i, target in enumerate([*DeliveryPhase, *KanbanColumn])}
_EPOCH = datetime.min.replace(tzinfo=UTC)


def _aware(value: datetime | None) -> datetime:
    # SQLite returns naive datetimes; treat them as UTC so they compare with PostgreSQL's.
    if value is None:
        return _EPOCH
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _agent_key(run: AgentRun) -> str:
    return str(run.agent_id) if run.agent_id else f"name:{run.agent_snapshot.get('name', '')}"


def _result(run: AgentRun) -> RunResult:
    return RunResult(
        agent_id=run.agent_id,
        agent_name=str(run.agent_snapshot.get("name", "")),
        scope=run.scope,
        target=run.target,
        step_index=run.step_index,
        status=run.status,
        output=run.output,
        error=run.error,
        warnings=run.warnings,
        skills_called=run.skills_called,
        started_at=run.started_at,
        finished_at=run.finished_at,
    )


def latest_runs(runs: Iterable[AgentRun]) -> list[RunResult]:
    """The most recent result of each agent per target (a card's column or a phase)."""
    latest: dict[tuple[str, str], AgentRun] = {}
    for run in runs:
        if run.status not in RESULT_STATUSES:
            continue
        key = (run.target, _agent_key(run))
        current = latest.get(key)
        if current is None or (_aware(run.started_at), _aware(run.created_at)) > (
            _aware(current.started_at),
            _aware(current.created_at),
        ):
            latest[key] = run
    ordered = sorted(latest.values(), key=lambda r: (TARGET_ORDER.get(r.target, 99), r.step_index, _agent_key(r)))
    return [_result(run) for run in ordered]


def run_summary(runs: Iterable[AgentRun]) -> list[RunSummaryItem]:
    groups: dict[tuple[PipelineScope, str], list[AgentRun]] = defaultdict(list)
    for run in runs:
        groups[(run.scope, run.target)].append(run)
    items = []
    for (scope, target), group in groups.items():
        counts = {status: sum(1 for r in group if r.status == status) for status in AgentRunStatus}
        duration = sum(
            (_aware(r.finished_at) - _aware(r.started_at)).total_seconds()
            for r in group
            if r.started_at is not None and r.finished_at is not None
        )
        items.append(
            RunSummaryItem(
                scope=scope,
                target=target,
                total=len(group),
                success=counts[AgentRunStatus.SUCCESS],
                failed=counts[AgentRunStatus.FAILED],
                cancelled=counts[AgentRunStatus.CANCELLED],
                skipped=counts[AgentRunStatus.SKIPPED],
                duration_seconds=duration,
            )
        )
    # Phases before columns, each in lifecycle order.
    return sorted(items, key=lambda i: (i.scope != PipelineScope.PHASE, TARGET_ORDER.get(i.target, 99)))


async def build_report(session: AsyncSession, delivery_id: uuid.UUID) -> DeliveryReport:
    delivery = await session.scalar(
        select(Delivery)
        .options(joinedload(Delivery.project), selectinload(Delivery.stages), selectinload(Delivery.archive_events))
        .where(Delivery.id == delivery_id)
        .execution_options(populate_existing=True)
    )
    if delivery is None:
        raise NotFoundError("Delivery not found")
    cards = (
        await session.scalars(
            select(TaskCard).where(TaskCard.delivery_id == delivery_id).order_by(TaskCard.created_at, TaskCard.position)
        )
    ).all()
    card_ids = [card.id for card in cards]
    runs = (
        await session.scalars(
            select(AgentRun).where(
                or_(AgentRun.delivery_id == delivery_id, AgentRun.card_id.in_(card_ids))
                if card_ids
                else AgentRun.delivery_id == delivery_id
            )
        )
    ).all()

    phase_runs: dict[str, list[AgentRun]] = defaultdict(list)
    card_runs: dict[uuid.UUID, list[AgentRun]] = defaultdict(list)
    for run in runs:
        if run.card_id is not None:
            card_runs[run.card_id].append(run)
        else:
            phase_runs[run.target].append(run)

    stages_by_phase = {stage.phase: stage for stage in delivery.stages}
    stages = []
    for phase in DeliveryPhase:
        stage = stages_by_phase.get(phase)
        stages.append(
            StageReport(
                phase=phase,
                status=stage.status if stage else "not_started",
                content=stage.content if stage else "",
                artifacts=stage.artifacts if stage else {},
                latest_runs=latest_runs(phase_runs[phase.value]),
            )
        )

    history = [ArchiveEventRead.model_validate(event) for event in delivery.archive_events]
    last_archive = next((e for e in reversed(history) if e.action == DeliveryArchiveAction.ARCHIVE), None)
    return DeliveryReport(
        delivery=DeliverySummary.model_validate(delivery, from_attributes=True),
        project=ProjectRef(id=delivery.project.id, name=delivery.project.name),
        archive=last_archive,
        archive_history=history,
        stages=stages,
        run_summary=run_summary(runs),
        cards=[
            CardReport(
                id=card.id,
                title=card.title,
                column=card.column,
                status=card.status,
                branch_name=card.branch_name,
                commit_hash=card.commit_hash,
                archived_at=card.archived_at,
                latest_runs=latest_runs(card_runs[card.id]),
            )
            for card in cards
        ],
    )
