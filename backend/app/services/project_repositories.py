"""Repository links of a project (epic 1e9a218d, D1 and D15)."""

import uuid
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Epic, EpicStatus, KanbanBoard, Project, ProjectRepository, TaskCard
from app.models.mixins import utcnow
from app.schemas.project import ProjectRepositoryCreate, ProjectRepositoryRead, ProjectRepositoryUpdate
from app.services.errors import (
    DuplicateAliasError,
    DuplicateRepositoryError,
    LastRepositoryError,
    NotFoundError,
    RepositoryUnlinkBlockedError,
    RepositoryUnlinkedError,
    ValidationFailed,
)
from app.services.runners import repo_slug as slug_of_url


async def active_repositories(session: AsyncSession, project_id: uuid.UUID) -> list[ProjectRepository]:
    """The project's active links in display order."""
    rows = await session.scalars(
        select(ProjectRepository)
        .where(ProjectRepository.project_id == project_id, ProjectRepository.unlinked_at.is_(None))
        .order_by(ProjectRepository.position, ProjectRepository.created_at, ProjectRepository.id)
    )
    return list(rows)


async def all_repositories(session: AsyncSession, project_id: uuid.UUID) -> list[ProjectRepository]:
    rows = await session.scalars(
        select(ProjectRepository)
        .where(ProjectRepository.project_id == project_id)
        .order_by(ProjectRepository.position, ProjectRepository.created_at, ProjectRepository.id)
    )
    return list(rows)


async def first_active(session: AsyncSession, project_id: uuid.UUID) -> ProjectRepository:
    """The first active link; legacy single-repository readers use it until per-repo planning lands."""
    link = await session.scalar(
        select(ProjectRepository)
        .where(ProjectRepository.project_id == project_id, ProjectRepository.unlinked_at.is_(None))
        .order_by(ProjectRepository.position, ProjectRepository.created_at, ProjectRepository.id)
        .limit(1)
    )
    if link is None:
        raise NotFoundError("Project has no active repository")
    return link


async def get_repository(
    session: AsyncSession, project_id: uuid.UUID, repository_id: uuid.UUID
) -> ProjectRepository:
    link = await session.get(ProjectRepository, repository_id)
    if link is None or link.project_id != project_id:
        raise NotFoundError("Project repository not found")
    return link


async def to_read(link: ProjectRepository) -> ProjectRepositoryRead:
    return ProjectRepositoryRead.model_validate(link)


def normalize_alias(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


def normalize_slug(repo_url: str) -> str:
    slug = slug_of_url(repo_url)
    if slug is None:
        raise ValidationFailed(
            "Invalid repository URL",
            errors=[{"loc": ["repo_url"], "msg": "repo_url must be a GitHub repository URL"}],
        )
    return slug


async def _check_alias(
    session: AsyncSession,
    project_id: uuid.UUID,
    alias: str | None,
    *,
    exclude_id: uuid.UUID | None = None,
) -> None:
    if alias is None:
        return
    stmt = select(ProjectRepository.id).where(
        ProjectRepository.project_id == project_id,
        ProjectRepository.unlinked_at.is_(None),
        func.lower(ProjectRepository.alias) == alias.lower(),
    )
    if exclude_id is not None:
        stmt = stmt.where(ProjectRepository.id != exclude_id)
    if await session.scalar(stmt) is not None:
        raise DuplicateAliasError(f"Já existe um vínculo ativo com o rótulo '{alias}'. Escolha outro rótulo.")


async def add_repository(
    session: AsyncSession,
    project: Project,
    data: ProjectRepositoryCreate,
) -> ProjectRepository:
    """Adds a link, or reactivates a previously unlinked one with the same repository (D15)."""
    slug = normalize_slug(data.repo_url)
    alias = normalize_alias(data.alias)
    existing = await session.scalar(
        select(ProjectRepository).where(
            ProjectRepository.project_id == project.id,
            ProjectRepository.repo_slug == slug,
        )
    )
    if existing is not None and existing.unlinked_at is None:
        raise DuplicateRepositoryError(
            f"O repositório '{data.repo_url}' já está vinculado ao projeto. Edite o vínculo existente."
        )
    await _check_alias(session, project.id, alias, exclude_id=existing.id if existing is not None else None)
    if existing is not None:
        # Reactivation keeps the same row, id and history; only the editable configuration is renewed.
        existing.repo_url = data.repo_url
        existing.alias = alias
        existing.default_branch = data.default_branch
        existing.worktree_setup_command = data.worktree_setup_command
        existing.adr_dir = data.adr_dir
        existing.unlinked_at = None
        existing.unlinked_by_id = None
        link = existing
    else:
        count = await session.scalar(
            select(func.count(ProjectRepository.id)).where(ProjectRepository.project_id == project.id)
        )
        link = ProjectRepository(
            project_id=project.id,
            repo_url=data.repo_url,
            repo_slug=slug,
            alias=alias,
            default_branch=data.default_branch,
            worktree_setup_command=data.worktree_setup_command,
            adr_dir=data.adr_dir,
            position=int(count or 0),
        )
        session.add(link)
    await session.commit()
    await session.refresh(link)
    return link


async def update_repository(
    session: AsyncSession,
    project_id: uuid.UUID,
    link: ProjectRepository,
    data: ProjectRepositoryUpdate,
) -> ProjectRepository:
    if link.unlinked_at is not None:
        raise RepositoryUnlinkedError(
            f"O vínculo '{link.label}' está desvinculado e somente leitura. Inclua o repositório novamente para reativá-lo."
        )
    values = data.model_dump(exclude_unset=True)
    if "alias" in values:
        alias = normalize_alias(values["alias"])
        await _check_alias(session, project_id, alias, exclude_id=link.id)
        link.alias = alias
    for key in ("default_branch", "worktree_setup_command", "adr_dir"):
        if key in values:
            setattr(link, key, values[key])
    await session.commit()
    await session.refresh(link)
    return link


async def _blockers(session: AsyncSession, project_id: uuid.UUID) -> dict[str, object]:
    """Cards and epics that still reference the project's repository.

    Cards and epics do not yet store a repository id (that is the per-item multi-repository work):
    any unarchived card or non-completed/non-archived epic of the project conservatively blocks the unlink,
    as required by D15. When one item targets a repository, only its link is returned.
    """
    cards = list(
        (
            await session.execute(
                select(TaskCard.id, KanbanBoard.prefix, TaskCard.number)
                .join(KanbanBoard, KanbanBoard.id == TaskCard.board_id)
                .where(TaskCard.project_id == project_id, TaskCard.is_archived.is_(False))
                .order_by(TaskCard.created_at)
            )
        ).all()
    )
    epics = list(
        (
            await session.execute(
                select(Epic.id, Epic.title)
                .where(
                    Epic.project_id == project_id,
                    Epic.archived_at.is_(None),
                    Epic.status != EpicStatus.COMPLETED,
                )
                .order_by(Epic.created_at)
            )
        ).all()
    )
    return {
        "cards": [{"card_id": str(card_id), "key": f"{prefix}-{number}"} for card_id, prefix, number in cards],
        "epics": [{"epic_id": str(epic_id), "title": title} for epic_id, title in epics],
    }


async def unlink_repository(
    session: AsyncSession,
    project: Project,
    link: ProjectRepository,
    user_id: uuid.UUID,
) -> ProjectRepository:
    if link.unlinked_at is not None:
        raise RepositoryUnlinkedError(f"O vínculo '{link.label}' já está desvinculado.")
    active = await active_repositories(session, project.id)
    if len(active) <= 1:
        raise LastRepositoryError(
            "Não é possível desvincular o último repositório ativo do projeto. Inclua outro repositório antes."
        )
    blockers = await _blockers(session, project.id)
    if blockers["cards"] or blockers["epics"]:
        raise RepositoryUnlinkBlockedError(
            f"O repositório '{link.label}' ainda tem trabalho ativo no projeto. "
            "Arquive os cards e conclua ou arquive os épicos antes de desvincular.",
            blockers=blockers,
        )
    link.unlinked_at = utcnow()
    link.unlinked_by_id = user_id
    await session.commit()
    await session.refresh(link)
    return link
