import uuid

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.security import display_prefix, generate_runner_token, hash_token
from app.models import (
    PROJECT_SCOPE_TARGETS,
    Agent,
    PipelineScope,
    PipelineStep,
    Project,
    RunnerToken,
)
from app.schemas.project import ProjectCreate, ProjectRead, ProjectUpdate
from app.schemas.agents import AgentSummary, StepRead, StepWrite
from app.schemas.ws_messages import RunnerConfig
from app.schemas.pipeline import PipelineRead, PipelineUpdate
from app.services import boards as board_service
from app.services.discover_defaults import ensure_discover_defaults
from app.services.connection_manager import manager
from app.services.errors import (
    DiscoverAgentCanWriteError,
    DiscoverAgentCustomCommandError,
    DiscoverTooManyStepsError,
    NotFoundError,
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
    """Ordered steps of one project-level pipeline, with their agent loaded (column steps: boards)."""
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
        **{scope.value: grouped.get((scope, target), []) for scope, target in PROJECT_SCOPE_TARGETS.items()}
    )


def _pipelines(data: PipelineUpdate) -> list[tuple[PipelineScope, list[StepWrite]]]:
    """The project-level pipelines the update replaces (the ones present)."""
    return [
        (scope, steps)
        for scope in PROJECT_SCOPE_TARGETS
        if (steps := getattr(data, scope.value)) is not None
    ]


async def _validate_agents(session: AsyncSession, project_id: uuid.UUID, data: PipelineUpdate) -> None:
    """Every referenced agent must exist in this project (FR-010); reports the offending step locations."""
    known = set(
        (await session.scalars(select(Agent.id).where(Agent.project_id == project_id))).all()
    )
    errors: list[dict[str, object]] = []
    for scope, steps in _pipelines(data):
        errors += [
            {"loc": [scope.value, i, "agent_id"], "msg": "Agent not found in project"}
            for i, s in enumerate(steps)
            if s.agent_id not in known
        ]
    if errors:
        raise ValidationFailed("Pipeline references unknown agents", errors=errors)


# Display name of each project-level pipeline in validation messages.
PIPELINE_LABELS = {
    PipelineScope.DISCOVER: "Discover",
    PipelineScope.TECHNICAL: "refinamento técnico",
    PipelineScope.CARD_GENERATION: "geração de cards",
}
# Pipelines run as a chat whose session is resumed: one read-only agent with the default CLI (R10).
CHAT_SCOPES = (PipelineScope.DISCOVER, PipelineScope.TECHNICAL)


async def _validate_single_agent(session: AsyncSession, data: PipelineUpdate) -> None:
    """Each project-level pipeline has at most one agent; the chat ones read only and run the default CLI."""
    for scope, steps in _pipelines(data):
        label = PIPELINE_LABELS[scope]
        if len(steps) > 1:
            raise DiscoverTooManyStepsError(
                f"O pipeline de {label} aceita um único agente",
                errors=[{"loc": [scope.value], "msg": "at most one step"}],
            )
        if not steps or scope not in CHAT_SCOPES:
            continue
        agent = await session.get(Agent, steps[0].agent_id)
        assert agent is not None  # checked by _validate_agents
        loc = [scope.value, 0, "agent_id"]
        if agent.can_write:
            raise DiscoverAgentCanWriteError(
                f"O agente de {label} não pode ter permissão de escrita",
                errors=[{"loc": loc, "msg": f"the {scope.value} agent must not write"}],
            )
        if agent.command:
            raise DiscoverAgentCustomCommandError(
                f"O agente de {label} não pode ter comando próprio",
                errors=[{"loc": loc, "msg": f"the {scope.value} agent must use the default command"}],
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


async def update_pipeline(session: AsyncSession, project_id: uuid.UUID, data: PipelineUpdate) -> PipelineRead:
    await _validate_agents(session, project_id, data)
    await _validate_single_agent(session, data)
    for scope, steps in _pipelines(data):
        # A single agent never chains a previous output.
        single = [s.model_copy(update={"chain_previous": False}) for s in steps]
        await _replace_steps(session, project_id, scope, PROJECT_SCOPE_TARGETS[scope], single)
    await session.commit()
    session.expire_all()
    return await get_pipeline(session, project_id)

