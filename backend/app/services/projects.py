import uuid

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.security import display_prefix, generate_runner_token, hash_token
from app.models import (
    DISCOVER_TARGET,
    Agent,
    EXECUTION,
    PipelineScope,
    PipelineStep,
    Project,
    RunnerToken,
)
from app.schemas.project import ProjectCreate, ProjectRead, ProjectUpdate
from app.schemas.agents import AgentSummary, StepRead, StepWrite
from app.schemas.ws_messages import RunnerConfig
from app.schemas.stage_config import PhasePipelineRead, PipelineRead, PipelineUpdate
from app.services import boards as board_service
from app.services.delivery_phases import ordered_phases, seed_defaults
from app.services.discover_defaults import ensure_discover_defaults
from app.services.connection_manager import manager
from app.services.errors import (
    DiscoverAgentCanWriteError,
    DiscoverAgentCustomCommandError,
    DiscoverTooManyStepsError,
    NotFoundError,
    UnknownPhaseError,
    ValidationFailed,
)


async def get_project(session: AsyncSession, project_id: uuid.UUID) -> Project:
    project = await session.get(Project, project_id)
    if project is None:
        raise NotFoundError("Project not found")
    return project


async def create_project(session: AsyncSession, data: ProjectCreate) -> tuple[Project, str]:
    project = Project(**data.model_dump())
    # The default board copies the global auto-advance once: later changes never reach existing boards.
    project.boards = [await board_service.new_default_board(session, project)]
    seed_defaults(project)
    session.add(project)
    await session.flush()
    await ensure_discover_defaults(session, project)
    token = await issue_runner_token(session, project)
    await session.commit()
    return project, token


async def update_project(session: AsyncSession, project: Project, data: ProjectUpdate) -> Project:
    previous_max_parallel = project.max_parallel
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(project, key, value)
    await session.commit()
    if project.max_parallel != previous_max_parallel:
        # Runners apply the new limit without reconnecting (feature 028, contracts/runner-protocol.md).
        config = RunnerConfig(project_id=project.id, max_parallel=project.max_parallel)
        for runner in manager.runners_for(project.id):
            await manager.send_to_runner(runner, config)
        # A higher limit opens slots right away (contracts/api-and-events.md). Imported here: the
        # orchestrator depends on this module.
        from app.services.orchestrator import orchestrator

        await orchestrator.drain_queue(project.id)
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


def _step_read(step: PipelineStep) -> StepRead:
    return StepRead(
        agent_id=step.agent_id, chain_previous=step.chain_previous, agent=AgentSummary.model_validate(step.agent)
    )


async def get_steps(
    session: AsyncSession, project_id: uuid.UUID, scope: PipelineScope, target: str
) -> list[PipelineStep]:
    """Ordered steps of one phase or discover pipeline, with their agent loaded (column steps: boards)."""
    return list(
        (
            await session.scalars(
                select(PipelineStep)
                .where(
                    PipelineStep.project_id == project_id,
                    PipelineStep.board_id.is_(None),
                    PipelineStep.scope == scope,
                    PipelineStep.target == target,
                )
                .order_by(PipelineStep.position)
            )
        ).all()
    )


async def get_pipeline(session: AsyncSession, project_id: uuid.UUID) -> PipelineRead:
    steps = (
        await session.scalars(
            select(PipelineStep)
            .where(PipelineStep.project_id == project_id, PipelineStep.board_id.is_(None))
            .order_by(PipelineStep.position)
        )
    ).all()
    grouped: dict[tuple[PipelineScope, str], list[StepRead]] = {}
    for step in steps:
        grouped.setdefault((step.scope, step.target), []).append(_step_read(step))
    return PipelineRead(
        phases=[
            PhasePipelineRead(key=phase.key, name=phase.name, steps=grouped.get((PipelineScope.PHASE, phase.key), []))
            for phase in await ordered_phases(session, project_id)
            if phase.key != EXECUTION
        ],
        discover=grouped.get((PipelineScope.DISCOVER, DISCOVER_TARGET), []),
    )


async def _validate_agents(session: AsyncSession, project_id: uuid.UUID, data: PipelineUpdate) -> None:
    """Every referenced agent must exist in this project (FR-010); reports the offending step locations."""
    known = set(
        (await session.scalars(select(Agent.id).where(Agent.project_id == project_id))).all()
    )
    errors: list[dict[str, object]] = []
    for phase, steps in data.phases.items():
        errors += [
            {"loc": ["phases", phase, i, "agent_id"], "msg": "Agent not found in project"}
            for i, s in enumerate(steps)
            if s.agent_id not in known
        ]
    if data.discover is not None:
        errors += [
            {"loc": ["discover", i, "agent_id"], "msg": "Agent not found in project"}
            for i, s in enumerate(data.discover)
            if s.agent_id not in known
        ]
    if errors:
        raise ValidationFailed("Pipeline references unknown agents", errors=errors)


async def _validate_discover(session: AsyncSession, data: PipelineUpdate) -> None:
    """One read-only agent with the default CLI, whose session can be resumed (R10)."""
    if not data.discover:
        return
    if len(data.discover) > 1:
        raise DiscoverTooManyStepsError(
            "O Discover aceita um único agente", errors=[{"loc": ["discover"], "msg": "at most one step"}]
        )
    agent = await session.get(Agent, data.discover[0].agent_id)
    assert agent is not None  # checked by _validate_agents
    loc = ["discover", 0, "agent_id"]
    if agent.can_write:
        raise DiscoverAgentCanWriteError(
            "O agente de Discover não pode ter permissão de escrita",
            errors=[{"loc": loc, "msg": "the discover agent must not write"}],
        )
    if agent.command:
        raise DiscoverAgentCustomCommandError(
            "O agente de Discover não pode ter comando próprio",
            errors=[{"loc": loc, "msg": "the discover agent must use the default command"}],
        )


async def _replace_steps(
    session: AsyncSession, project_id: uuid.UUID, scope: PipelineScope, target: str, steps: list[StepWrite]
) -> None:
    await session.execute(
        delete(PipelineStep).where(
            PipelineStep.project_id == project_id,
            PipelineStep.board_id.is_(None),
            PipelineStep.scope == scope,
            PipelineStep.target == target,
        )
    )
    # Flush the delete first so the (project, scope, target, position) unique key is free again.
    await session.flush()
    session.add_all(
        PipelineStep(
            project_id=project_id,
            scope=scope,
            target=target,
            position=i,
            agent_id=s.agent_id,
            chain_previous=s.chain_previous and i > 0,
        )
        for i, s in enumerate(steps)
    )


async def _validate_phase_keys(session: AsyncSession, project_id: uuid.UUID, data: PipelineUpdate) -> None:
    """Phase pipelines exist for the project's refinement phases only; Execution's agents live in the columns."""
    keys = {phase.key for phase in await ordered_phases(session, project_id)} - {EXECUTION}
    unknown = [key for key in data.phases if key not in keys]
    if unknown:
        raise UnknownPhaseError(
            "Pipeline references unknown phases",
            errors=[{"loc": ["phases", key], "msg": "Phase not found in project"} for key in unknown],
        )


async def update_pipeline(session: AsyncSession, project_id: uuid.UUID, data: PipelineUpdate) -> PipelineRead:
    await _validate_phase_keys(session, project_id, data)
    await _validate_agents(session, project_id, data)
    await _validate_discover(session, data)
    for phase, steps in data.phases.items():
        await _replace_steps(session, project_id, PipelineScope.PHASE, phase, steps)
    if data.discover is not None:
        # The discover agent never chains a previous output.
        steps = [s.model_copy(update={"chain_previous": False}) for s in data.discover]
        await _replace_steps(session, project_id, PipelineScope.DISCOVER, DISCOVER_TARGET, steps)
    await session.commit()
    session.expire_all()
    return await get_pipeline(session, project_id)

