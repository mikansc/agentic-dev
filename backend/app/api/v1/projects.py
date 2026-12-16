import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status
from pydantic import StringConstraints
from sqlalchemy import select

from app.api.deps import SessionDep
from app.core.current_user import CurrentUserDep
from app.models import Project
from app.schemas.github import GitHubIssueList, GitHubLabelList, RepositoryAccess
from app.schemas.project import ProjectCreate, ProjectRead, ProjectUpdate
from app.schemas.repo_template import ProjectFromTemplateCreate, ProjectFromTemplateRead
from app.schemas.slot_queue import SlotQueueRead
from app.schemas.pipeline import PipelineRead, PipelineUpdate
from app.schemas.ws_messages import AgentsChanged
from app.services import project_templates
from app.services import projects as service
from app.services import github_issues, repo_access
from app.services.connection_manager import manager
from app.services.github_client import SearchOrder
from app.services.orchestrator import orchestrator

router = APIRouter(prefix="/projects", tags=["projects"])


@router.post("", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
async def create_project(data: ProjectCreate, user: CurrentUserDep, session: SessionDep) -> ProjectRead:
    # Only repositories the creator can see through the GitHub App, stored by their canonical URL (FR-028).
    repo = await repo_access.require_access(session, user, data.repo_url)
    data = data.model_copy(update={"repo_url": repo.html_url})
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
    if data.repo_url is not None and data.repo_url != project.repo_url:
        # The same rule as creation: the UI shows the repository read-only, but the API and MCP can send one.
        repo = await repo_access.require_access(session, user, data.repo_url)
        data = data.model_copy(update={"repo_url": repo.html_url})
    project = await service.update_project(session, project, data)
    return await service.to_read(session, project)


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
    """Whether the user can see the project's repository on GitHub; never fails because of GitHub (FR-029)."""
    project = await service.get_project(session, project_id)
    return RepositoryAccess(access=await repo_access.check_access(session, user, project.repo_url))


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
    project = await service.get_project(session, project_id)
    return await github_issues.list_issues(session, user, project.repo_url, page, q, labels, order)


@router.get("/{project_id}/github/labels", response_model=GitHubLabelList)
async def list_github_labels(project_id: uuid.UUID, user: CurrentUserDep, session: SessionDep) -> GitHubLabelList:
    """Labels of the project's repository, the options of the issues filter (D1)."""
    project = await service.get_project(session, project_id)
    return await github_issues.list_labels(session, user, project.repo_url)
