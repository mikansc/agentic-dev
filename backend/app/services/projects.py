import uuid

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.security import display_prefix, generate_runner_token, hash_token
from app.models import ColumnConfig, DeliveryPhase, KanbanColumn, Project, RunnerToken, StageConfig
from app.schemas.project import ProjectCreate, ProjectRead, ProjectUpdate
from app.schemas.stage_config import ColumnPipeline, PipelineRead, PipelineUpdate
from app.services.connection_manager import manager
from app.services.errors import NotFoundError


async def get_project(session: AsyncSession, project_id: uuid.UUID) -> Project:
    project = await session.get(Project, project_id)
    if project is None:
        raise NotFoundError("Project not found")
    return project


async def create_project(session: AsyncSession, data: ProjectCreate) -> tuple[Project, str]:
    project = Project(**data.model_dump())
    project.stage_configs = [StageConfig(phase=phase, agents=[]) for phase in DeliveryPhase]
    project.column_configs = [ColumnConfig(column=col, agents=[], auto_advance=False) for col in KanbanColumn]
    session.add(project)
    await session.flush()
    token = await issue_runner_token(session, project)
    await session.commit()
    return project, token


async def update_project(session: AsyncSession, project: Project, data: ProjectUpdate) -> Project:
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(project, key, value)
    await session.commit()
    return project


async def issue_runner_token(session: AsyncSession, project: Project) -> str:
    """Revokes existing tokens of the project and issues a fresh one (plaintext returned once)."""
    await session.execute(
        update(RunnerToken).where(RunnerToken.project_id == project.id).values(revoked=True)
    )
    token = generate_runner_token()
    session.add(RunnerToken(project_id=project.id, token_hash=hash_token(token), token_prefix=display_prefix(token)))
    await session.flush()
    return token


async def find_project_by_token(session: AsyncSession, token: str) -> tuple[Project, RunnerToken] | None:
    row = await session.scalar(
        select(RunnerToken)
        .options(selectinload(RunnerToken.project))
        .where(RunnerToken.token_hash == hash_token(token), RunnerToken.revoked.is_(False))
    )
    return None if row is None else (row.project, row)


async def to_read(session: AsyncSession, project: Project) -> ProjectRead:
    prefix = await session.scalar(
        select(RunnerToken.token_prefix).where(
            RunnerToken.project_id == project.id, RunnerToken.revoked.is_(False)
        )
    )
    runners = manager.runners_for(project.id)
    return ProjectRead.model_validate(project).model_copy(
        update={"runner_token_prefix": prefix, "runner_online": bool(runners), "runners": [r.name for r in runners]}
    )


async def get_pipeline(session: AsyncSession, project_id: uuid.UUID) -> PipelineRead:
    stages = (await session.scalars(select(StageConfig).where(StageConfig.project_id == project_id))).all()
    columns = (await session.scalars(select(ColumnConfig).where(ColumnConfig.project_id == project_id))).all()
    by_phase = {s.phase: s.agents for s in stages}
    by_col = {c.column: c for c in columns}
    return PipelineRead.model_validate(
        {
            "phases": {phase: by_phase.get(phase, []) for phase in DeliveryPhase},
            "columns": {
                col: ColumnPipeline.model_validate(
                    {"agents": by_col[col].agents, "auto_advance": by_col[col].auto_advance}
                    if col in by_col
                    else {"agents": []}
                )
                for col in KanbanColumn
            },
        }
    )


async def get_stage_config(session: AsyncSession, project_id: uuid.UUID, phase: DeliveryPhase) -> StageConfig:
    cfg = await session.scalar(
        select(StageConfig).where(StageConfig.project_id == project_id, StageConfig.phase == phase)
    )
    if cfg is None:
        cfg = StageConfig(project_id=project_id, phase=phase, agents=[])
        session.add(cfg)
    return cfg


async def get_column_config(session: AsyncSession, project_id: uuid.UUID, column: KanbanColumn) -> ColumnConfig:
    cfg = await session.scalar(
        select(ColumnConfig).where(ColumnConfig.project_id == project_id, ColumnConfig.column == column)
    )
    if cfg is None:
        cfg = ColumnConfig(project_id=project_id, column=column, agents=[], auto_advance=False)
        session.add(cfg)
    return cfg


async def update_pipeline(session: AsyncSession, project_id: uuid.UUID, data: PipelineUpdate) -> PipelineRead:
    for phase, agents in data.phases.items():
        stage = await get_stage_config(session, project_id, phase)
        stage.agents = [a.model_dump(mode="json") for a in agents]
    for column, pipeline in data.columns.items():
        col = await get_column_config(session, project_id, column)
        col.agents = [a.model_dump(mode="json") for a in pipeline.agents]
        col.auto_advance = pipeline.auto_advance
    await session.commit()
    return await get_pipeline(session, project_id)


async def set_auto_advance(
    session: AsyncSession, project_id: uuid.UUID, column: KanbanColumn, auto_advance: bool
) -> PipelineRead:
    col = await get_column_config(session, project_id, column)
    col.auto_advance = auto_advance
    await session.commit()
    return await get_pipeline(session, project_id)
