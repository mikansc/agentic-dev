import logging
import uuid

from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import PROJECT_SCOPE_TARGETS, Agent, PipelineScope, PipelineStep, Project, ProjectRepository
from app.schemas.project import ProjectCreate, ProjectRead, ProjectUpdate
from app.schemas.agents import AgentSummary, StepRead, StepWrite
from app.schemas.pipeline import PipelineRead, PipelineUpdate
from app.services import boards as board_service
from app.services.default_agents import ensure_default_agents
from app.services import project_repositories as repository_service
from app.services.errors import (
    DiscoverAgentCanWriteError,
    DiscoverAgentCustomCommandError,
    DiscoverTooManyStepsError,
    DuplicateAliasError,
    DuplicateRepositoryError,
    NotFoundError,
    RepositoryRequiredError,
    ValidationFailed,
)

logger = logging.getLogger(__name__)

# Distinguishes an omitted internal override from an explicit `None` in `create_project`.
_UNSET: object = object()


async def get_project(session: AsyncSession, project_id: uuid.UUID) -> Project:
    project = await session.get(Project, project_id)
    if project is None:
        raise NotFoundError("Project not found")
    return project


async def create_project(
    session: AsyncSession,
    data: ProjectCreate,
    *,
    worktree_setup_command: str | None | object = _UNSET,
    adr_dir: str | object = _UNSET,
    from_template: bool = False,
) -> Project:
    """Creates the project, its repository links, default board and default agents.

    Provisioning from a template passes `worktree_setup_command` and `adr_dir` from the template's
    `project_defaults`; they apply to the single repository the template creates (D5, D2).
    """
    if not data.repositories:
        raise RepositoryRequiredError(
            "Informe ao menos um repositório para criar o projeto.",
            errors=[{"loc": ["repositories"], "msg": "at least one repository is required"}],
        )
    project = Project(name=data.name, description=data.description, write_adrs=data.write_adrs)
    # The default board copies the global auto-advance once: later changes never reach existing boards.
    project.boards = [await board_service.new_default_board(session, project)]
    session.add(project)
    await session.flush()
    seen_slugs: set[str] = set()
    seen_aliases: set[str] = set()
    links: list[ProjectRepository] = []
    for position, item in enumerate(data.repositories):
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
        setup = item.worktree_setup_command
        adr = item.adr_dir
        if position == 0 and worktree_setup_command is not _UNSET:
            setup = worktree_setup_command  # type: ignore[assignment]
        if position == 0 and adr_dir is not _UNSET:
            adr = adr_dir  # type: ignore[assignment]
        links.append(
            ProjectRepository(
                project_id=project.id,
                repo_url=item.repo_url,
                repo_slug=slug,
                alias=alias,
                default_branch=item.default_branch,
                worktree_setup_command=setup,
                adr_dir=adr,
                position=position,
            )
        )
    session.add_all(links)
    await session.flush()
    await ensure_default_agents(session, project)
    await session.commit()
    logger.info(
        "project_created project_id=%s write_adrs=%s from_template=%s",
        project.id,
        project.write_adrs,
        from_template,
        extra={
            "event": "project_created",
            "project_id": str(project.id),
            "write_adrs": project.write_adrs,
            "from_template": from_template,
        },
    )
    return project

async def update_project(session: AsyncSession, project: Project, data: ProjectUpdate) -> Project:
    previous_write_adrs = project.write_adrs
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(project, key, value)
    await session.commit()
    if project.write_adrs != previous_write_adrs:
        logger.info(
            "project_write_adrs_changed project_id=%s write_adrs=%s",
            project.id,
            project.write_adrs,
            extra={
                "event": "project_write_adrs_changed",
                "project_id": str(project.id),
                "write_adrs": project.write_adrs,
            },
        )
    return project


async def to_read(session: AsyncSession, project: Project) -> ProjectRead:
    links = await repository_service.active_repositories(session, project.id)
    return ProjectRead(
        id=project.id,
        name=project.name,
        description=project.description,
        write_adrs=project.write_adrs,
        repositories=[await repository_service.to_read(link) for link in links],
        created_at=project.created_at,
        updated_at=project.updated_at,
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
    """Every referenced agent must exist in this project or globally (FR-010, RF-05); reports the offending step locations."""
    known = set(
        (
            await session.scalars(
                select(Agent.id).where(or_(Agent.project_id == project_id, Agent.project_id.is_(None)))
            )
        ).all()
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

