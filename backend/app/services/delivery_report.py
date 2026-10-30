"""Builds the one-page report of a delivery with a fixed number of queries (six, whatever the
number of cards and runs), grouped in Python (research R8 of 004)."""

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
    BoardColumn,
    Delivery,
    DeliveryArchiveAction,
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
from app.services.delivery_phases import ordered_phases
from app.services.errors import NotFoundError

# Runs that produced a result; pending and skipped ones only count in the summary.
RESULT_STATUSES = (AgentRunStatus.SUCCESS, AgentRunStatus.FAILED, AgentRunStatus.CANCELLED)
_EPOCH = datetime.min.replace(tzinfo=UTC)


def _aware(value: datetime | None) -> datetime:
    # SQLite returns naive datetimes; treat them as UTC so they compare with PostgreSQL's.
    if value is None:
        return _EPOCH
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _agent_key(run: AgentRun) -> str:
    return str(run.agent_id) if run.agent_id else f"name:{run.agent_snapshot.get('name', '')}"


class _Targets:
    """Order and display name of pipeline targets: the project's phases, then the columns of the
    boards the delivery's cards are on, by position (removed columns keep their last name, R18)."""

    def __init__(self, phase_keys: list[str], phase_names: dict[str, str], columns: list[BoardColumn]) -> None:
        ordered = sorted(columns, key=lambda c: (c.removed_at is not None, c.position))
        column_keys = list(dict.fromkeys(c.key for c in ordered))
        self.order = {target: i for i, target in enumerate([*phase_keys, *column_keys])}
        self.names = phase_names
        self.column_names: dict[str, str] = {}
        for column in ordered:
            self.column_names.setdefault(column.key, column.name)

    def rank(self, target: str) -> int:
        return self.order.get(target, len(self.order))

    def name(self, scope: PipelineScope, target: str) -> str:
        if scope == PipelineScope.PHASE:
            return self.names.get(target, target)
        return self.column_names.get(target, target)


def _result(run: AgentRun, targets: _Targets) -> RunResult:
    return RunResult(
        agent_id=run.agent_id,
        agent_name=str(run.agent_snapshot.get("name", "")),
        scope=run.scope,
        target=run.target,
        target_name=targets.name(run.scope, run.target),
        step_index=run.step_index,
        status=run.status,
        output=run.output,
        error=run.error,
        warnings=run.warnings,
        skills_called=run.skills_called,
        started_at=run.started_at,
        finished_at=run.finished_at,
    )


def latest_runs(runs: Iterable[AgentRun], targets: _Targets) -> list[RunResult]:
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
    ordered = sorted(latest.values(), key=lambda r: (targets.rank(r.target), r.step_index, _agent_key(r)))
    return [_result(run, targets) for run in ordered]


def run_summary(runs: Iterable[AgentRun], targets: _Targets) -> list[RunSummaryItem]:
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
                target_name=targets.name(scope, target),
                total=len(group),
                success=counts[AgentRunStatus.SUCCESS],
                failed=counts[AgentRunStatus.FAILED],
                cancelled=counts[AgentRunStatus.CANCELLED],
                skipped=counts[AgentRunStatus.SKIPPED],
                duration_seconds=duration,
            )
        )
    # Phases before columns, each in lifecycle order.
    return sorted(items, key=lambda i: (i.scope != PipelineScope.PHASE, targets.rank(i.target)))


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

    phases = await ordered_phases(session, delivery.project_id)
    names = {phase.key: phase.name for phase in phases}
    board_ids = {card.board_id for card in cards}
    columns = (
        list((await session.scalars(select(BoardColumn).where(BoardColumn.board_id.in_(board_ids)))).all())
        if board_ids
        else []
    )
    targets = _Targets([phase.key for phase in phases], names, columns)
    stages_by_phase = {stage.phase: stage for stage in delivery.stages}
    # The project's phases in order, then any stage whose phase is no longer configured, so
    # nothing the delivery produced is left out.
    keys = [phase.key for phase in phases]
    keys += [stage.phase for stage in delivery.stages if stage.phase not in names]
    stages = []
    for position, key in enumerate(keys):
        stage = stages_by_phase.get(key)
        stages.append(
            StageReport(
                phase=key,
                name=names.get(key, key),
                position=position,
                status=stage.status if stage else "not_started",
                content=stage.content if stage else "",
                artifacts=stage.artifacts if stage else {},
                latest_runs=latest_runs(phase_runs[key], targets),
            )
        )

    history = [
        ArchiveEventRead.model_validate(event).model_copy(update={"phase_name": names.get(event.phase, event.phase)})
        for event in delivery.archive_events
    ]
    last_archive = next((e for e in reversed(history) if e.action == DeliveryArchiveAction.ARCHIVE), None)
    return DeliveryReport(
        delivery=DeliverySummary.model_validate(delivery, from_attributes=True).model_copy(
            update={"phase_name": names.get(delivery.phase, delivery.phase)}
        ),
        project=ProjectRef(id=delivery.project.id, name=delivery.project.name),
        archive=last_archive,
        archive_history=history,
        stages=stages,
        run_summary=run_summary(runs, targets),
        cards=[
            CardReport(
                id=card.id,
                title=card.title,
                column=card.column,
                column_name=targets.name(PipelineScope.COLUMN, card.column),
                status=card.status,
                branch_name=card.branch_name,
                commit_hash=card.commit_hash,
                archived_at=card.archived_at,
                latest_runs=latest_runs(card_runs[card.id], targets),
            )
            for card in cards
        ],
    )
