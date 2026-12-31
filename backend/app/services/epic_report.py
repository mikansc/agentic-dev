"""Builds the one-page report of an epic with a fixed number of queries (whatever the number of
cards and runs), grouped in Python (research R8 of 004)."""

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
    CardType,
    Epic,
    EpicArchiveAction,
    EpicRepository,
    PipelineScope,
    ProjectRepository,
    TaskCard,
    TechDecision,
)
from app.schemas.epic import EpicSummary
from app.schemas.epic_report import (
    ArchiveEventRead,
    CardReport,
    CardRepositoryRef,
    DecisionReport,
    EpicReport,
    ProjectRef,
    RepositoryReport,
    ReportUsage,
    RunResult,
    RunSummaryItem,
)
from app.schemas.usage import TokenTotals
from app.services import epic_repositories, project_repositories
from app.services import usage as usage_service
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
    """Order and display name of pipeline targets: the columns of the boards the epic's cards are on,
    by position (removed columns keep their last name, R18). Epic jobs and the runs of the former
    delivery phases keep their target as name."""

    def __init__(self, columns: list[BoardColumn]) -> None:
        ordered = sorted(columns, key=lambda c: (c.removed_at is not None, c.position))
        column_keys = list(dict.fromkeys(c.key for c in ordered))
        self.order = {target: i for i, target in enumerate(column_keys)}
        self.column_names: dict[str, str] = {}
        for column in ordered:
            self.column_names.setdefault(column.key, column.name)

    def rank(self, target: str) -> int:
        return self.order.get(target, len(self.order))

    def name(self, scope: PipelineScope, target: str) -> str:
        if scope == PipelineScope.COLUMN:
            return self.column_names.get(target, target)
        return target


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
        # The effort persisted with the run (D11), omitted when the snapshot predates the epic.
        effort=run.agent_snapshot.get("effort"),
    )


def latest_runs(runs: Iterable[AgentRun], targets: _Targets) -> list[RunResult]:
    """The most recent result of each agent per target (a card's column or an epic job)."""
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
    # Epic jobs before columns, columns in board order.
    return sorted(items, key=lambda i: (i.scope == PipelineScope.COLUMN, targets.rank(i.target)))


def _usage(acc: usage_service.UsageAcc | None) -> ReportUsage:
    if acc is None:
        return ReportUsage(cost_usd=None, tokens=TokenTotals(), runs=0, no_data_runs=0)
    return ReportUsage(
        cost_usd=acc.cost_usd, tokens=acc.token_totals(), runs=acc.runs, no_data_runs=acc.no_data
    )


async def repository_section(
    session: AsyncSession, epic: Epic, cards: Iterable[TaskCard], links: dict[uuid.UUID, ProjectRepository]
) -> tuple[list[RepositoryReport], ReportUsage | None]:
    """The epic per repository (D18): the repositories it was prepared in, has cards in or spent on, in preparation
    order and then the project's; and the usage without a repository (planning), None when there is none."""
    rows = {
        row.repository_id: row
        for row in await session.scalars(
            select(EpicRepository)
            .where(EpicRepository.epic_id == epic.id)
            .order_by(EpicRepository.position, EpicRepository.created_at, EpicRepository.id)
        )
    }
    counts: dict[uuid.UUID, list[int]] = defaultdict(lambda: [0, 0])
    for card in cards:
        if card.repository_id is not None:
            counts[card.repository_id][0] += 1
            counts[card.repository_id][1] += int(card.is_archived)
    usage_by_repository = (await usage_service.epic_usage_groups(session, epic.id)).by_repository
    involved = [*rows, *(link_id for link_id in links if link_id in counts or link_id in usage_by_repository)]
    section: list[RepositoryReport] = []
    for link_id in dict.fromkeys(involved):
        link = links.get(link_id)
        if link is None:
            continue
        row = rows.get(link_id)
        total, done = counts.get(link_id, [0, 0])
        section.append(
            RepositoryReport(
                repository_id=link.id,
                label=link.label,
                repo_url=link.repo_url,
                unlinked=link.unlinked_at is not None,
                feature_pr_url=row.feature_pr_url if row is not None else None,
                feature_pr_state=row.feature_pr_state if row is not None else None,
                prepare_status=row.prepare_status if row is not None else None,
                cards_total=total,
                cards_done=done,
                usage=_usage(usage_by_repository.get(link_id)),
            )
        )
    planning = usage_by_repository.get(None)
    return section, (_usage(planning) if planning is not None else None)


def _card_repository(card: TaskCard, links: dict[uuid.UUID, ProjectRepository]) -> CardRepositoryRef | None:
    link = links.get(card.repository_id) if card.repository_id is not None else None
    return CardRepositoryRef(id=link.id, label=link.label, repo_url=link.repo_url) if link is not None else None


async def build_report(session: AsyncSession, epic_id: uuid.UUID) -> EpicReport:
    epic = await session.scalar(
        select(Epic)
        .options(joinedload(Epic.project), selectinload(Epic.archive_events))
        .where(Epic.id == epic_id)
        .execution_options(populate_existing=True)
    )
    if epic is None:
        raise NotFoundError("Epic not found")
    cards = (
        await session.scalars(
            select(TaskCard)
            .where(TaskCard.epic_id == epic_id, TaskCard.type != CardType.EPIC)
            .order_by(TaskCard.created_at, TaskCard.position)
        )
    ).all()
    card_ids = [card.id for card in cards]
    runs = (
        await session.scalars(
            select(AgentRun).where(
                or_(AgentRun.epic_id == epic_id, AgentRun.card_id.in_(card_ids))
                if card_ids
                else AgentRun.epic_id == epic_id
            )
        )
    ).all()
    decisions = (
        await session.scalars(
            select(TechDecision)
            .options(selectinload(TechDecision.versions))
            .where(TechDecision.epic_id == epic_id, TechDecision.archived_at.is_(None))
            # Active decisions first; removed ones follow as history (AD-510).
            .order_by(TechDecision.removed_at.is_not(None), TechDecision.position)
        )
    ).all()

    card_runs: dict[uuid.UUID, list[AgentRun]] = defaultdict(list)
    for run in runs:
        if run.card_id is not None:
            card_runs[run.card_id].append(run)

    board_ids = {card.board_id for card in cards}
    columns = (
        list((await session.scalars(select(BoardColumn).where(BoardColumn.board_id.in_(board_ids)))).all())
        if board_ids
        else []
    )
    targets = _Targets(columns)
    history = [ArchiveEventRead.model_validate(event) for event in epic.archive_events]
    last_archive = next((e for e in reversed(history) if e.action == EpicArchiveAction.ARCHIVE), None)
    current = {d.id: next(v for v in d.versions if v.version == d.current_version) for d in decisions}
    links = {link.id: link for link in await project_repositories.all_repositories(session, epic.project_id)}
    repositories, project_level_usage = await repository_section(session, epic, cards, links)
    return EpicReport(
        epic=EpicSummary.model_validate(epic, from_attributes=True).model_copy(
            update={
                "cards_total": len(cards),
                "cards_done": sum(1 for c in cards if c.is_archived),
                "feature_prs": (await epic_repositories.feature_prs(session, [epic.id])).get(epic.id, []),
            }
        ),
        project=ProjectRef(id=epic.project.id, name=epic.project.name),
        prd=epic.prd,
        technical_summary=epic.technical_summary,
        decisions=[
            DecisionReport(
                key=d.key,
                title=current[d.id].title,
                requirement_refs=current[d.id].requirement_refs,
                cross_cutting=current[d.id].cross_cutting,
                removed=d.removed_at is not None,
            )
            for d in decisions
        ],
        archive=last_archive,
        archive_history=history,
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
                pr_url=card.pr_url,
                requirement_refs=card.requirement_refs,
                decision_keys=card.decision_keys,
                archived_at=card.archived_at,
                latest_runs=latest_runs(card_runs[card.id], targets),
                repository=_card_repository(card, links),
            )
            for card in cards
        ],
        repositories=repositories,
        project_level_usage=project_level_usage,
    )
