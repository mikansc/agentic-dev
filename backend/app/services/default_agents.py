"""The default agent of each project-level stage: discover, technical refinement and card generation
(feature 030, research R1 and R2).

One rule for the three stages, the one feature 019 (R10) set for discover: a compatible agent with the
default's name is linked; otherwise the default is created under the first free name of `names`; when
both names are taken by incompatible agents the stage stays empty. Migrations 0010 and 0018 replicate it
in SQL.

Kept free of ORM imports at module level, like the presets it reads.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import CARD_GENERATION_TARGET, DISCOVER_TARGET, TECHNICAL_TARGET, PipelineScope
from app.services.agent_presets import CARD_GENERATOR, TECHNICAL_ARCHITECT
from app.services.discover_defaults import DEFAULT_DISCOVER_AGENT

if TYPE_CHECKING:
    from app.models import Agent, Project


def is_chat_compatible(can_write: bool, command: str | None) -> bool:
    """A chat agent (discover, technical) reads only and runs the default CLI, which `--resume` depends on."""
    return not can_write and command is None


def is_card_generation_compatible(can_write: bool, command: str | None) -> bool:
    """The card generator reads the repository and writes nothing; a custom command is fine."""
    return not can_write


@dataclass(frozen=True)
class StageDefault:
    scope: PipelineScope
    target: str
    name: str
    description: str
    prompt: str
    # Accepted names, in order of preference: "<nome>", then "<nome> (padrão)".
    names: tuple[str, str]
    is_compatible: Callable[[bool, str | None], bool]


def _stage(
    scope: PipelineScope, target: str, name: str, description: str, prompt: str, compatible: Callable[[bool, str | None], bool]
) -> StageDefault:
    return StageDefault(scope, target, name, description, prompt, (name, f"{name} (padrão)"), compatible)


STAGE_DEFAULTS: dict[PipelineScope, StageDefault] = {
    PipelineScope.DISCOVER: _stage(
        PipelineScope.DISCOVER,
        DISCOVER_TARGET,
        DEFAULT_DISCOVER_AGENT.name,
        DEFAULT_DISCOVER_AGENT.description,
        DEFAULT_DISCOVER_AGENT.prompt,
        is_chat_compatible,
    ),
    PipelineScope.TECHNICAL: _stage(
        PipelineScope.TECHNICAL,
        TECHNICAL_TARGET,
        TECHNICAL_ARCHITECT.name,
        TECHNICAL_ARCHITECT.description,
        TECHNICAL_ARCHITECT.prompt,
        is_chat_compatible,
    ),
    PipelineScope.CARD_GENERATION: _stage(
        PipelineScope.CARD_GENERATION,
        CARD_GENERATION_TARGET,
        CARD_GENERATOR.name,
        CARD_GENERATOR.description,
        CARD_GENERATOR.prompt,
        is_card_generation_compatible,
    ),
}


async def ensure_stage_default(session: AsyncSession, project_id: uuid.UUID, scope: PipelineScope) -> "Agent | None":
    """Gives the project's stage its default agent when the stage has no step; idempotent.

    Returns the linked agent, or None when the stage already had a step or no accepted name was usable.
    Flushes, never commits.
    """
    from app.models import Agent, PipelineStep

    stage = STAGE_DEFAULTS[scope]
    existing = await session.scalar(
        select(PipelineStep.id).where(
            PipelineStep.project_id == project_id, PipelineStep.board_id.is_(None), PipelineStep.scope == scope
        )
    )
    if existing is not None:
        return None
    rows = (
        await session.scalars(
            select(Agent).where(
                or_(Agent.project_id == project_id, Agent.project_id.is_(None)),
                Agent.name.in_(stage.names),
            )
        )
    ).all()
    local_by_name = {a.name: a for a in rows if a.project_id is not None}
    global_by_name = {a.name: a for a in rows if a.project_id is None}
    agent: Agent | None = None
    for name in stage.names:
        local = local_by_name.get(name)
        if local is not None:
            if stage.is_compatible(local.can_write, local.command):
                agent = local
                break
            # Local agent shadows any global of the same name and blocks creating a duplicate local.
            continue
        global_ = global_by_name.get(name)
        if global_ is not None and stage.is_compatible(global_.can_write, global_.command):
            agent = global_
            break
        agent = Agent(
            id=uuid.uuid4(),
            project_id=project_id,
            name=name,
            description=stage.description,
            prompt=stage.prompt,
            skills=[],
            command=None,
            can_write=False,
        )
        session.add(agent)
        break
    if agent is None:
        return None
    await session.flush()
    session.add(PipelineStep(project_id=project_id, scope=scope, target=stage.target, position=0, agent_id=agent.id))
    await session.flush()
    return agent


async def ensure_default_agents(session: AsyncSession, project: "Project") -> None:
    """Seeds the three project-level stages of a project (FR-001)."""
    for scope in STAGE_DEFAULTS:
        await ensure_stage_default(session, project.id, scope)
