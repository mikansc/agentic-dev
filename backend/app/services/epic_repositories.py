"""The repositories an epic affects (epic 1e9a218d, D11): their preparation state, feature branch and feature PR."""

import uuid
from collections import defaultdict
from collections.abc import Iterable

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import (
    CardType,
    Epic,
    EpicRepository,
    EpicStatus,
    PrepareAction,
    PrepareStatus,
    ProjectRepository,
    TaskCard,
    TechDecision,
    TechDecisionVersion,
)
from app.schemas.epic import EpicRepositoryRead, FeaturePrRead
from app.services import project_repositories as repository_service

NO_AFFECTED = (
    "Nenhuma decisão técnica ativa cita um repositório do projeto, então não há o que preparar. Revise as "
    "decisões para indicar os repositórios afetados e aprove de novo."
)


async def rows_of(session: AsyncSession, epic_id: uuid.UUID) -> list[EpicRepository]:
    """The epic's repository rows in preparation order, with their links."""
    return list(
        (
            await session.scalars(
                select(EpicRepository)
                .options(selectinload(EpicRepository.repository))
                .where(EpicRepository.epic_id == epic_id)
                .order_by(EpicRepository.position, EpicRepository.created_at, EpicRepository.id)
            )
        ).all()
    )


async def row_of(session: AsyncSession, epic_id: uuid.UUID, repository_id: uuid.UUID | None) -> EpicRepository | None:
    if repository_id is None:
        return None
    return await session.scalar(
        select(EpicRepository)
        .options(selectinload(EpicRepository.repository))
        .where(EpicRepository.epic_id == epic_id, EpicRepository.repository_id == repository_id)
    )


def new_row(epic_id: uuid.UUID, link: ProjectRepository) -> EpicRepository:
    return EpicRepository(
        id=uuid.uuid4(),
        epic_id=epic_id,
        repository_id=link.id,
        position=link.position,
        attempts=0,
        failures=0,
        repository=link,
    )


async def feature_prs(session: AsyncSession, epic_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, list[FeaturePrRead]]:
    """The feature PRs of each epic, one per repository that has one, in preparation order (D11, D13)."""
    ids = list(epic_ids)
    if not ids:
        return {}
    rows = await session.execute(
        select(EpicRepository, ProjectRepository)
        .join(ProjectRepository, ProjectRepository.id == EpicRepository.repository_id)
        .where(
            EpicRepository.epic_id.in_(ids),
            EpicRepository.feature_pr_url.is_not(None) | EpicRepository.feature_pr_state.is_not(None),
        )
        .order_by(EpicRepository.position, EpicRepository.created_at, EpicRepository.id)
    )
    out: dict[uuid.UUID, list[FeaturePrRead]] = defaultdict(list)
    for row, link in rows.all():
        out[row.epic_id].append(
            FeaturePrRead(
                repository_id=link.id,
                label=link.label,
                repo_url=link.repo_url,
                url=row.feature_pr_url,
                state=row.feature_pr_state,
            )
        )
    return dict(out)


def current_version(decision: TechDecision) -> TechDecisionVersion:
    return next(v for v in decision.versions if v.version == decision.current_version)


def repository_ids_of(version: TechDecisionVersion) -> set[uuid.UUID]:
    """The repositories a decision version cites; empty for a project-level decision (D10)."""
    ids = set()
    for raw in version.repository_ids or []:
        try:
            ids.add(uuid.UUID(str(raw)))
        except ValueError:
            continue
    return ids


def is_project_level(decision: TechDecision) -> bool:
    """A conceptual decision that selects no repository: its ADR goes to every prepared repository (D10)."""
    return not repository_ids_of(current_version(decision))


async def active_decisions(session: AsyncSession, epic_id: uuid.UUID) -> list[TechDecision]:
    """The epic's active decisions that were not removed, in order, with their versions."""
    return list(
        (
            await session.scalars(
                select(TechDecision)
                .options(selectinload(TechDecision.versions))
                .where(
                    TechDecision.epic_id == epic_id,
                    TechDecision.removed_at.is_(None),
                    TechDecision.archived_at.is_(None),
                )
                .order_by(TechDecision.position)
            )
        ).all()
    )


async def affected_links(session: AsyncSession, epic: Epic) -> list[ProjectRepository]:
    """The active links cited by the current versions of the epic's active decisions, in the project's order
    (D5, D10): the repositories an approval prepares. An unlinked repository is never prepared."""
    cited: set[uuid.UUID] = set()
    for decision in await active_decisions(session, epic.id):
        cited |= repository_ids_of(current_version(decision))
    return [link for link in await repository_service.active_repositories(session, epic.project_id) if link.id in cited]


async def affected_rows(session: AsyncSession, epic: Epic) -> list[EpicRepository]:
    """The rows of the repositories the current approval prepares, in preparation order (D11, D12). A row left
    by a repository outside the set (one that failed or was pending before a review moved its decisions) is
    not part of it: its branch, ADRs and PR stay untouched."""
    affected = {link.id for link in await affected_links(session, epic)}
    return [row for row in await rows_of(session, epic.id) if row.repository_id in affected]


async def apply_approval(session: AsyncSession, epic: Epic, links: list[ProjectRepository]) -> None:
    """Marks the affected repositories pending (D11, D13): a new one creates the feature branch, one that has it
    updates its ADRs. Repositories outside the set keep their row, branch and PR untouched. Does not commit."""
    rows = {row.repository_id: row for row in await rows_of(session, epic.id)}
    for link in links:
        row = rows.get(link.id)
        if row is None:
            row = new_row(epic.id, link)
            session.add(row)
        row.position = link.position
        row.prepare_status = PrepareStatus.PENDING
        row.prepare_action = PrepareAction.UPDATE_ADRS if row.has_branch else PrepareAction.PREPARE
        row.prepare_error = None
        row.started_at = None
        row.finished_at = None


async def card_counts(session: AsyncSession, epic_id: uuid.UUID) -> dict[uuid.UUID, tuple[int, int]]:
    """(cards, archived cards) of the epic per repository."""
    rows = await session.execute(
        select(TaskCard.repository_id, func.count(), func.count().filter(TaskCard.is_archived.is_(True)))
        .where(TaskCard.epic_id == epic_id, TaskCard.type != CardType.EPIC, TaskCard.repository_id.is_not(None))
        .group_by(TaskCard.repository_id)
    )
    return {repository_id: (total, done) for repository_id, total, done in rows.all() if repository_id is not None}


def adr_counts(decisions: Iterable[TechDecision], repository_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, int]:
    """Number of active decisions with non-empty current ADR text applying to each repository
    (decisions citing the repository plus project-level decisions with no repository filter)."""
    repo_ids = list(repository_ids)
    counts = {repo_id: 0 for repo_id in repo_ids}
    if not repo_ids:
        return counts
    for decision in decisions:
        version = current_version(decision)
        if not (version.adr and version.adr.strip()):
            continue
        cited = repository_ids_of(version)
        if not cited:
            for repo_id in repo_ids:
                counts[repo_id] += 1
        else:
            for repo_id in repo_ids:
                if repo_id in cited:
                    counts[repo_id] += 1
    return counts


def _read(
    link: ProjectRepository,
    row: EpicRepository | None,
    counts: dict[uuid.UUID, tuple[int, int]],
    adr_count: int = 0,
) -> EpicRepositoryRead:
    total, done = counts.get(link.id, (0, 0))
    return EpicRepositoryRead(
        repository_id=link.id,
        label=link.label,
        repo_url=link.repo_url,
        default_branch=link.default_branch,
        adr_dir=link.adr_dir,
        position=row.position if row is not None else link.position,
        status=row.prepare_status if row is not None else None,
        action=row.prepare_action if row is not None else PrepareAction.PREPARE,
        error=row.prepare_error if row is not None else None,
        has_branch=row.has_branch if row is not None else False,
        feature_pr_url=row.feature_pr_url if row is not None else None,
        feature_pr_state=row.feature_pr_state if row is not None else None,
        attempts=row.attempts if row is not None else 0,
        failures=row.failures if row is not None else 0,
        cards_total=total,
        cards_done=done,
        adr_count=adr_count,
        adr_comment_status=row.adr_comment_status if row is not None else None,
        adr_comment_error=row.adr_comment_error if row is not None else None,
        adr_comment_url=row.adr_comment_url if row is not None else None,
    )


async def read(session: AsyncSession, epic: Epic) -> list[EpicRepositoryRead]:
    """`EpicRead.repositories`: while planning, the approval's preview (affected repositories, a new branch or
    an ADR update, no state); afterwards, every repository the epic prepared, with its state (D11)."""
    rows = await rows_of(session, epic.id)
    counts = await card_counts(session, epic.id)
    decisions = await active_decisions(session, epic.id)
    if epic.status == EpicStatus.PLANNING:
        by_link = {row.repository_id: row for row in rows}
        links = await affected_links(session, epic)
        adrs = adr_counts(decisions, (link.id for link in links))
        preview = []
        for link in links:
            row = by_link.get(link.id)
            item = _read(link, None, counts, adr_count=adrs.get(link.id, 0))
            if row is not None and row.has_branch:
                item = item.model_copy(
                    update={
                        "action": PrepareAction.UPDATE_ADRS,
                        "has_branch": True,
                        "feature_pr_url": row.feature_pr_url,
                        "feature_pr_state": row.feature_pr_state,
                    }
                )
            preview.append(item)
        return preview
    adrs = adr_counts(decisions, (row.repository_id for row in rows))
    return [_read(row.repository, row, counts, adr_count=adrs.get(row.repository_id, 0)) for row in rows]
