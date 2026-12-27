"""Repository links of a project (epic 1e9a218d, D1 and D15)."""

import re
import uuid
from typing import Any, NoReturn, cast

from sqlalchemy import func, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Epic, EpicStatus, KanbanBoard, Project, ProjectRepository, TaskCard
from app.models.mixins import utcnow
from app.schemas.project import ProjectRepositoryCreate, ProjectRepositoryRead, ProjectRepositoryUpdate
from app.schemas.ws_messages import DispatchRepository
from app.services.errors import (
    DuplicateAliasError,
    DuplicateRepositoryError,
    LastRepositoryError,
    NotFoundError,
    RepositoryRequiredError,
    RepositoryUnlinkBlockedError,
    RepositoryUnlinkedError,
    ValidationFailed,
)
from app.services.runners import repo_slug as slug_of_url

# What a workspace folder may not contain (D4): anything but letters, digits, dots, dashes and underscores.
_FOLDER_UNSAFE = re.compile(r"[^a-z0-9._-]+")
# Shared with the runner's `FOLDER_MAX_LENGTH`: contracts/workspace-folder-cases.json (issue #447).
_FOLDER_MAX_LENGTH = 100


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


def _safe_folder(name: str, *, max_length: int = _FOLDER_MAX_LENGTH) -> str:
    """`name` reduced to `[a-z0-9._-]`, without leading or trailing `._-`, capped at `max_length`."""
    sanitized = _FOLDER_UNSAFE.sub("-", name.lower()).strip("._-")
    return sanitized[:max_length].rstrip("._-") or "repo"


def workspace_folders(links: list[ProjectRepository]) -> dict[uuid.UUID, str]:
    """The folder of each link in the planning workspace (D4): `<repo>` of its slug; links sharing a repository
    name get `<owner>-<repo>`, and a numeric suffix settles what still collides. Folders are compared in
    lower case, so they never collide on a case-insensitive filesystem."""
    names = {link.id: _safe_folder(link.repo_slug.rsplit("/", 1)[-1]) for link in links}
    shared = {name for name in names.values() if list(names.values()).count(name) > 1}
    folders: dict[uuid.UUID, str] = {}
    taken: set[str] = set()
    for link in links:
        base = names[link.id] if names[link.id] not in shared else _safe_folder(link.repo_slug.replace("/", "-"))
        folder, n = base, 2
        while folder in taken:
            suffix = f"-{n}"
            prefix = base[: _FOLDER_MAX_LENGTH - len(suffix)].rstrip("._-") or "repo"
            folder, n = f"{prefix}{suffix}", n + 1
        taken.add(folder)
        folders[link.id] = folder
    return folders


def resolve_repository_ref(
    ref: str,
    links: list[ProjectRepository],
    folders: dict[uuid.UUID, str],
) -> ProjectRepository | None:
    """Resolves a repository reference (alias, `owner/repo` slug or workspace folder, ignoring case and a
    trailing slash on folders) against `links`. Precedence: alias -> repo_slug -> folder (D9)."""
    key = ref.strip().lower()
    if not key:
        return None
    by_alias = {link.alias.strip().lower(): link for link in links if link.alias and link.alias.strip()}
    by_slug = {link.repo_slug.strip().lower(): link for link in links}
    by_folder = {folders[link.id].strip().lower(): link for link in links if link.id in folders}
    return by_alias.get(key) or by_slug.get(key) or by_folder.get(key.rstrip("/"))


async def dispatch_repositories(session: AsyncSession, project_id: uuid.UUID) -> list[DispatchRepository]:
    """DISCOVER_DISPATCH / EPIC_DISPATCH `repositories` (v16, D4): the active links with their folders."""
    links = await active_repositories(session, project_id)
    folders = workspace_folders(links)
    return [
        DispatchRepository(
            repository_id=link.id,
            repo_url=link.repo_url,
            base_branch=link.default_branch,
            label=link.label,
            folder=folders[link.id],
        )
        for link in links
    ]


async def get_repository(
    session: AsyncSession, project_id: uuid.UUID, repository_id: uuid.UUID
) -> ProjectRepository:
    link = await session.get(ProjectRepository, repository_id)
    if link is None or link.project_id != project_id:
        raise NotFoundError("Project repository not found")
    return link


async def resolve_active_repository(
    session: AsyncSession, project_id: uuid.UUID, repository_id: uuid.UUID | None = None
) -> ProjectRepository:
    """Resolves a single active repository link, requiring `repository_id` when the project has more than one."""
    if repository_id is not None:
        link = await get_repository(session, project_id, repository_id)
        if link.unlinked_at is not None:
            raise RepositoryUnlinkedError(
                f"O vínculo '{link.label}' está desvinculado e somente leitura. Inclua o repositório novamente para consultá-lo."
            )
        return link
    links = await active_repositories(session, project_id)
    if not links:
        raise NotFoundError("Project has no active repository")
    if len(links) > 1:
        raise RepositoryRequiredError("Selecione um repositório para consultar issues e labels.")
    return links[0]


def repository_choices(links: list[ProjectRepository]) -> list[dict[str, str]]:
    """The links named in a `repository_required` error, so the client can offer them (D21)."""
    return [{"id": str(link.id), "label": link.label, "slug": link.repo_slug} for link in links]


def ensure_active_link(link: ProjectRepository) -> ProjectRepository:
    if link.unlinked_at is not None:
        raise RepositoryUnlinkedError(
            f"O repositório '{link.label}' está desvinculado do projeto. Escolha um repositório ativo."
        )
    return link


async def resolve_card_repository(
    session: AsyncSession,
    project_id: uuid.UUID,
    board: KanbanBoard,
    repository_id: uuid.UUID | None = None,
) -> ProjectRepository:
    """The repository a card targets (D7): the one asked for, else the board's default, else the project's
    only active link. With several active links and no default, the card needs a choice (422
    `repository_required`, listing them); an unlinked link is refused (`repository_unlinked`).

    REST and MCP (through REST) enforce this rule; epic card generation (`epic_execution._create_cards`)
    currently falls back to `first_active` on `RepositoryRequiredError` when there are multiple active
    links and no board default."""
    if repository_id is not None:
        return ensure_active_link(await get_repository(session, project_id, repository_id))
    if board.default_repository_id is not None:
        link = await session.get(ProjectRepository, board.default_repository_id)
        if link is not None and link.project_id == project_id and link.unlinked_at is None:
            return link
    links = await active_repositories(session, project_id)
    if len(links) == 1:
        return links[0]
    raise RepositoryRequiredError(
        "Selecione o repositório do card: o projeto tem mais de um repositório e o quadro não tem um padrão.",
        repositories=repository_choices(links),
    )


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


async def ensure_alias_available(
    session: AsyncSession,
    project_id: uuid.UUID,
    alias: str | None,
) -> None:
    """Rejects a duplicate active alias before provisioning a new repository (D11)."""
    await _check_alias(session, project_id, normalize_alias(alias))


async def ensure_repository_not_active(
    session: AsyncSession,
    project_id: uuid.UUID,
    repo_slug: str,
    repo_url: str,
) -> None:
    """Rejects an already-active repository link before calling GitHub (D11)."""
    existing_id = await session.scalar(
        select(ProjectRepository.id).where(
            ProjectRepository.project_id == project_id,
            func.lower(ProjectRepository.repo_slug) == repo_slug.lower(),
            ProjectRepository.unlinked_at.is_(None),
        )
    )
    if existing_id is not None:
        raise DuplicateRepositoryError(
            f"O repositório '{repo_url}' já está vinculado ao projeto. Edite o vínculo existente."
        )


def _raise_integrity_conflict(
    exc: IntegrityError, *, repo_url: str | None = None, alias: str | None = None
) -> NoReturn:
    msg = str(exc.orig or exc).lower()
    if "uq_project_repositories_project_slug" in msg or "project_repositories.repo_slug" in msg:
        raise DuplicateRepositoryError(
            f"O repositório '{repo_url}' já está vinculado ao projeto. Edite o vínculo existente."
        ) from exc
    if "uq_project_repositories_active_alias" in msg or "project_repositories.alias" in msg:
        raise DuplicateAliasError(
            f"Já existe um vínculo ativo com o rótulo '{alias}'. Escolha outro rótulo."
        ) from exc
    raise exc


async def _commit_link_change(
    session: AsyncSession, *, repo_url: str | None = None, alias: str | None = None
) -> None:
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        _raise_integrity_conflict(exc, repo_url=repo_url, alias=alias)


async def add_repository(
    session: AsyncSession,
    project: Project,
    data: ProjectRepositoryCreate,
) -> ProjectRepository:
    """Adds a link, or reactivates a previously unlinked one with the same repository (D15)."""
    slug = normalize_slug(data.repo_url)
    alias = normalize_alias(data.alias)
    await session.execute(select(Project.id).where(Project.id == project.id).with_for_update())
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
    await _commit_link_change(session, repo_url=data.repo_url, alias=alias)
    await session.refresh(link)
    return link


async def update_repository(
    session: AsyncSession,
    project_id: uuid.UUID,
    link: ProjectRepository,
    data: ProjectRepositoryUpdate,
) -> ProjectRepository:
    await session.execute(select(Project.id).where(Project.id == project_id).with_for_update())
    await session.refresh(link)
    if link.unlinked_at is not None:
        raise RepositoryUnlinkedError(
            f"O vínculo '{link.label}' está desvinculado e somente leitura. Inclua o repositório novamente para reativá-lo."
        )
    values = data.model_dump(exclude_unset=True)
    alias = link.alias
    if "alias" in values:
        alias = normalize_alias(values["alias"])
        await _check_alias(session, project_id, alias, exclude_id=link.id)
        link.alias = alias
    for key in ("default_branch", "worktree_setup_command", "adr_dir"):
        if key in values:
            setattr(link, key, values[key])
    await _commit_link_change(session, alias=alias)
    await session.refresh(link)
    return link


async def _blockers(session: AsyncSession, project_id: uuid.UUID, link_id: uuid.UUID) -> dict[str, object]:
    """Cards and epics that still reference the repository link.

    Cards target one repository (D7): only the unarchived cards of this link block it. Epics do not store a
    repository yet (that is the per-epic multi-repository work): any non-completed, non-archived epic of
    the project conservatively blocks the unlink, as required by D15.
    """
    cards = list(
        (
            await session.execute(
                select(TaskCard.id, KanbanBoard.prefix, TaskCard.number)
                .join(KanbanBoard, KanbanBoard.id == TaskCard.board_id)
                .where(
                    TaskCard.project_id == project_id,
                    TaskCard.repository_id == link_id,
                    TaskCard.is_archived.is_(False),
                )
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
    project_id, link_id = project.id, link.id
    await session.execute(select(Project.id).where(Project.id == project_id).with_for_update())
    await session.refresh(link)
    if link.unlinked_at is not None:
        raise RepositoryUnlinkedError(f"O vínculo '{link.label}' já está desvinculado.")
    active = await active_repositories(session, project_id)
    if len(active) <= 1:
        raise LastRepositoryError(
            "Não é possível desvincular o último repositório ativo do projeto. Inclua outro repositório antes."
        )
    blockers = await _blockers(session, project_id, link_id)
    if blockers["cards"] or blockers["epics"]:
        raise RepositoryUnlinkBlockedError(
            f"O repositório '{link.label}' ainda tem trabalho ativo no projeto. "
            "Arquive os cards e conclua ou arquive os épicos antes de desvincular.",
            blockers=blockers,
        )
    other_active = (
        select(ProjectRepository.id)
        .where(
            ProjectRepository.project_id == project_id,
            ProjectRepository.id != link_id,
            ProjectRepository.unlinked_at.is_(None),
        )
        .exists()
    )
    updated = await session.execute(
        update(ProjectRepository)
        .where(
            ProjectRepository.id == link_id,
            ProjectRepository.unlinked_at.is_(None),
            other_active,
        )
        .values(unlinked_at=utcnow(), unlinked_by_id=user_id)
        .execution_options(synchronize_session="fetch")
    )
    if cast(CursorResult[Any], updated).rowcount == 0:
        await session.rollback()
        refreshed = await get_repository(session, project_id, link_id)
        if refreshed.unlinked_at is not None:
            raise RepositoryUnlinkedError(f"O vínculo '{refreshed.label}' já está desvinculado.")
        raise LastRepositoryError(
            "Não é possível desvincular o último repositório ativo do projeto. Inclua outro repositório antes."
        )
    # A board's default repository is always an active link (D7): the unlink clears it in the same transaction.
    await session.execute(
        update(KanbanBoard)
        .where(KanbanBoard.project_id == project_id, KanbanBoard.default_repository_id == link_id)
        .values(default_repository_id=None)
        .execution_options(synchronize_session="fetch")
    )
    await session.commit()
    await session.refresh(link)
    return link
