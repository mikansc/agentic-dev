"""The repositories an epic affects (epic 1e9a218d, D11): their preparation state, feature branch and feature PR."""

import uuid
from collections import defaultdict
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import EpicRepository, ProjectRepository
from app.schemas.epic import FeaturePrRead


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
    return EpicRepository(id=uuid.uuid4(), epic_id=epic_id, repository_id=link.id, position=link.position, repository=link)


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
