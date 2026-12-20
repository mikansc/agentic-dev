import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response, status
from pydantic import StringConstraints
from sqlalchemy import select

from app.api.deps import SessionDep
from app.core.current_user import CurrentUserDep
from app.models import Project
from app.schemas.github import GitHubIssueList, GitHubLabelList, RepositoryAccess, RepositoryAccessItem
from app.schemas.project import (
    ProjectCreate,
    ProjectRead,
    ProjectRepositoryCreate,
    ProjectRepositoryRead,
    ProjectRepositoryUpdate,
    ProjectUpdate,
)
from app.schemas.repo_template import (
    ProjectFromTemplateCreate,
    ProjectFromTemplateRead,
    ProjectRepositoryFromTemplateCreate,
    ProjectRepositoryFromTemplateRead,
)
from app.schemas.slot_queue import SlotQueueRead
from app.schemas.pipeline import PipelineRead, PipelineUpdate
from app.schemas.ws_messages import AgentsChanged, ProjectUpdatedEvent
from app.services import project_templates
from app.services import project_repositories as repository_service
from app.services import projects as service
from app.services import github_issues, repo_access
from app.services.errors import DuplicateAliasError, DuplicateRepositoryError, RepoAccessDeniedError
from app.services.connection_manager import manager
from app.services.github_client import SearchOrder
from app.services.orchestrator import orchestrator

router = APIRouter(prefix="/projects", tags=["projects"])


async def _validate_new_repositories(
    session: SessionDep, user: CurrentUserDep, repositories: list[ProjectRepositoryCreate]
) -> list[ProjectRepositoryCreate]:
    """Rejects duplicate repositories/aliases and checks GitHub access for every repository (D2, D6)."""
    seen_slugs: set[str] = set()
    seen_aliases: set[str] = set()
    for item in repositories:
        slug = repository_service.normalize_slug(item.repo_url)
        if slug in seen_slugs:
            raise DuplicateRepositoryError(
                f"O repositório '{item.repo_url}' foi enviado mais de uma vez. Remova a repetição."
            )
        seen_slugs.add(slug)
        alias = repository_service.normalize_alias(item.alias)
        if alias is not None:
            key = alias.lower()
            if key in seen_aliases:
                raise DuplicateAliasError(f"O rótulo '{alias}' foi enviado mais de uma vez. Escolha rótulos distintos.")
            seen_aliases.add(key)
    checked: list[ProjectRepositoryCreate] = []
    for item in repositories:
        try:
            repo = await repo_access.require_access(session, user, item.repo_url)
        except RepoAccessDeniedError:
            label = item.alias or repository_service.normalize_slug(item.repo_url)
            raise RepoAccessDeniedError(
                f"Você não tem acesso ao repositório '{label}' no GitHub. Peça acesso ou escolha outro repositório.",
                repositories=[{"repo_url": item.repo_url, "label": label}],
            ) from None
        checked.append(item.model_copy(update={"repo_url": repo.html_url}))
    return checked


@router.post("", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
async def create_project(data: ProjectCreate, user: CurrentUserDep, session: SessionDep) -> ProjectRead:
    # Only repositories the creator can see through the GitHub App, stored by their canonical URL (FR-028).
    repositories = await _validate_new_repositories(session, user, data.repositories)
    data = data.model_copy(update={"repositories": repositories})
    project = await service.create_project(session, data)
    return await service.to_read(session, project)


@router.post("/from-template", response_model=ProjectFromTemplateRead, status_code=status.HTTP_201_CREATED)
async def create_project_from_template(
    data: ProjectFromTemplateCreate, user: CurrentUserDep, session: SessionDep
) -> ProjectFromTemplateRead:
    """Creates a GitHub repository from a template and registers its project atomically (RF-06, D5)."""
    return await project_templates.instantiate_project(session, user, data)


@router.get("", response_model=list[ProjectRead])
async def list_projects(session: SessionDep) -> list[ProjectRead]:
    projects = (await session.scalars(select(Project).order_by(Project.created_at.desc()))).all()
    return [await service.to_read(session, p) for p in projects]


@router.get("/{project_id}", response_model=ProjectRead)
async def get_project(project_id: uuid.UUID, session: SessionDep) -> ProjectRead:
    return await service.to_read(session, await service.get_project(session, project_id))


@router.patch("/{project_id}", response_model=ProjectRead)
async def update_project(
    project_id: uuid.UUID, data: ProjectUpdate, user: CurrentUserDep, session: SessionDep
) -> ProjectRead:
    project = await service.get_project(session, project_id)
    project = await service.update_project(session, project, data)
    await manager.broadcast(project_id, ProjectUpdatedEvent(project_id=project_id))
    return await service.to_read(session, project)


@router.get("/{project_id}/repositories", response_model=list[ProjectRepositoryRead])
async def list_project_repositories(project_id: uuid.UUID, session: SessionDep) -> list[ProjectRepositoryRead]:
    await service.get_project(session, project_id)
    links = await repository_service.active_repositories(session, project_id)
    return [await repository_service.to_read(link) for link in links]


@router.post(
    "/{project_id}/repositories",
    response_model=ProjectRepositoryRead,
    status_code=status.HTTP_201_CREATED,
)
async def add_project_repository(
    project_id: uuid.UUID,
    data: ProjectRepositoryCreate,
    user: CurrentUserDep,
    session: SessionDep,
) -> ProjectRepositoryRead:
    project = await service.get_project(session, project_id)
    [checked] = await _validate_new_repositories(session, user, [data])
    link = await repository_service.add_repository(session, project, checked)
    await manager.broadcast(project_id, ProjectUpdatedEvent(project_id=project_id))
    return await repository_service.to_read(link)


@router.post(
    "/{project_id}/repositories/from-template",
    response_model=ProjectRepositoryFromTemplateRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_project_repository_from_template(
    project_id: uuid.UUID,
    data: ProjectRepositoryFromTemplateCreate,
    user: CurrentUserDep,
    session: SessionDep,
) -> ProjectRepositoryFromTemplateRead:
    """Creates a GitHub repository from a template and links it to an existing project (RF-03, D16)."""
    result = await project_templates.instantiate_project_repository(session, user, project_id, data)
    await manager.broadcast(project_id, ProjectUpdatedEvent(project_id=project_id))
    return result


@router.patch("/{project_id}/repositories/{repository_id}", response_model=ProjectRepositoryRead)
async def update_project_repository(
    project_id: uuid.UUID,
    repository_id: uuid.UUID,
    data: ProjectRepositoryUpdate,
    session: SessionDep,
) -> ProjectRepositoryRead:
    await service.get_project(session, project_id)
    link = await repository_service.get_repository(session, project_id, repository_id)
    link = await repository_service.update_repository(session, project_id, link, data)
    await manager.broadcast(project_id, ProjectUpdatedEvent(project_id=project_id))
    return await repository_service.to_read(link)


@router.delete("/{project_id}/repositories/{repository_id}", status_code=status.HTTP_204_NO_CONTENT)
async def unlink_project_repository(
    project_id: uuid.UUID,
    repository_id: uuid.UUID,
    user: CurrentUserDep,
    session: SessionDep,
) -> Response:
    project = await service.get_project(session, project_id)
    link = await repository_service.get_repository(session, project_id, repository_id)
    await repository_service.unlink_repository(session, project, link, user.id)
    await manager.broadcast(project_id, ProjectUpdatedEvent(project_id=project_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{project_id}/slot-queue", response_model=SlotQueueRead)
async def get_slot_queue(project_id: uuid.UUID, session: SessionDep) -> SlotQueueRead:
    """Cards and epic jobs waiting for a free runner slot, in dispatch order (feature 028)."""
    await service.get_project(session, project_id)
    return await orchestrator.slot_queue(session, project_id)



@router.get("/{project_id}/pipeline", response_model=PipelineRead)
async def get_pipeline(project_id: uuid.UUID, session: SessionDep) -> PipelineRead:
    await service.get_project(session, project_id)
    return await service.get_pipeline(session, project_id)


@router.put("/{project_id}/pipeline", response_model=PipelineRead)
async def update_pipeline(project_id: uuid.UUID, data: PipelineUpdate, session: SessionDep) -> PipelineRead:
    await service.get_project(session, project_id)
    pipeline = await service.update_pipeline(session, project_id, data)
    # Agent usages and the column chains shown in open cards changed (feature 016).
    await manager.broadcast(project_id, AgentsChanged(project_id=project_id))
    return pipeline


@router.get("/{project_id}/repository-access", response_model=RepositoryAccess)
async def get_repository_access(project_id: uuid.UUID, user: CurrentUserDep, session: SessionDep) -> RepositoryAccess:
    """Whether the user can see each project repository on GitHub, plus the aggregate; never fails because of GitHub (FR-029, D6)."""
    await service.get_project(session, project_id)
    links = await repository_service.active_repositories(session, project_id)
    items: list[RepositoryAccessItem] = []
    for link in links:
        items.append(
            RepositoryAccessItem(
                repo_url=link.repo_url,
                label=link.label,
                access=await repo_access.check_access(session, user, link.repo_url),
            )
        )
    accesses = [item.access for item in items]
    aggregate = "denied" if "denied" in accesses else "unknown" if "unknown" in accesses else "granted"
    return RepositoryAccess(access=aggregate, repositories=items)


@router.get("/{project_id}/github/issues", response_model=GitHubIssueList)
async def list_github_issues(
    project_id: uuid.UUID,
    user: CurrentUserDep,
    session: SessionDep,
    page: Annotated[int, Query(ge=1, le=github_issues.MAX_PAGE)] = 1,
    q: Annotated[str, Query(max_length=github_issues.MAX_TERM_LENGTH)] = "",
    labels: Annotated[
        list[Annotated[str, StringConstraints(max_length=github_issues.MAX_LABEL_LENGTH)]],
        Query(max_length=github_issues.MAX_FILTER_LABELS),
    ] = [],
    order: SearchOrder = "desc",
) -> GitHubIssueList:
    """Open issues of the project's repository, read with the user's own GitHub access (D1, D2)."""
    await service.get_project(session, project_id)
    link = await repository_service.first_active(session, project_id)
    return await github_issues.list_issues(session, user, link.repo_url, page, q, labels, order)


@router.get("/{project_id}/github/labels", response_model=GitHubLabelList)
async def list_github_labels(project_id: uuid.UUID, user: CurrentUserDep, session: SessionDep) -> GitHubLabelList:
    """Labels of the project's repository, the options of the issues filter (D1)."""
    await service.get_project(session, project_id)
    link = await repository_service.first_active(session, project_id)
    return await github_issues.list_labels(session, user, link.repo_url)
