import uuid

from fastapi import APIRouter, status
from sqlalchemy import select

from app.api.deps import SessionDep
from app.models import KanbanColumn, Project
from app.schemas.project import ProjectCreate, ProjectCreated, ProjectRead, ProjectUpdate, RunnerTokenIssued
from app.schemas.stage_config import AutoAdvanceUpdate, PipelineRead, PipelineUpdate
from app.core.security import display_prefix
from app.services import projects as service

router = APIRouter(prefix="/projects", tags=["projects"])


@router.post("", response_model=ProjectCreated, status_code=status.HTTP_201_CREATED)
async def create_project(data: ProjectCreate, session: SessionDep) -> ProjectCreated:
    project, token = await service.create_project(session, data)
    read = await service.to_read(session, project)
    return ProjectCreated(**read.model_dump(), runner_token=token)


@router.get("", response_model=list[ProjectRead])
async def list_projects(session: SessionDep) -> list[ProjectRead]:
    projects = (await session.scalars(select(Project).order_by(Project.created_at.desc()))).all()
    return [await service.to_read(session, p) for p in projects]


@router.get("/{project_id}", response_model=ProjectRead)
async def get_project(project_id: uuid.UUID, session: SessionDep) -> ProjectRead:
    return await service.to_read(session, await service.get_project(session, project_id))


@router.patch("/{project_id}", response_model=ProjectRead)
async def update_project(project_id: uuid.UUID, data: ProjectUpdate, session: SessionDep) -> ProjectRead:
    project = await service.update_project(session, await service.get_project(session, project_id), data)
    return await service.to_read(session, project)


@router.post("/{project_id}/runner-token", response_model=RunnerTokenIssued)
async def rotate_runner_token(project_id: uuid.UUID, session: SessionDep) -> RunnerTokenIssued:
    project = await service.get_project(session, project_id)
    token = await service.issue_runner_token(session, project)
    await session.commit()
    return RunnerTokenIssued(runner_token=token, runner_token_prefix=display_prefix(token))


@router.get("/{project_id}/pipeline", response_model=PipelineRead)
async def get_pipeline(project_id: uuid.UUID, session: SessionDep) -> PipelineRead:
    await service.get_project(session, project_id)
    return await service.get_pipeline(session, project_id)


@router.put("/{project_id}/pipeline", response_model=PipelineRead)
async def update_pipeline(project_id: uuid.UUID, data: PipelineUpdate, session: SessionDep) -> PipelineRead:
    await service.get_project(session, project_id)
    return await service.update_pipeline(session, project_id, data)


@router.put("/{project_id}/columns/{column_name}/auto-advance", response_model=PipelineRead)
async def set_auto_advance(
    project_id: uuid.UUID, column_name: KanbanColumn, data: AutoAdvanceUpdate, session: SessionDep
) -> PipelineRead:
    await service.get_project(session, project_id)
    return await service.set_auto_advance(session, project_id, column_name, data.auto_advance)
