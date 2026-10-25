"""The project's delivery phase configuration: the single source of phase order and names."""

import uuid
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import DEFAULT_PHASES, Delivery, DeliveryPhaseConfig, PipelineScope, PipelineStep, Project
from app.schemas.phases import PhaseConfigRead, PhaseRead
from app.services.errors import NotFoundError


async def ordered_phases(session: AsyncSession, project_id: uuid.UUID) -> list[DeliveryPhaseConfig]:
    return list(
        (
            await session.scalars(
                select(DeliveryPhaseConfig)
                .where(DeliveryPhaseConfig.project_id == project_id)
                .order_by(DeliveryPhaseConfig.position)
            )
        ).all()
    )


async def phase_names(session: AsyncSession, project_id: uuid.UUID) -> dict[str, str]:
    """key -> name of the project's current phases."""
    return {phase.key: phase.name for phase in await ordered_phases(session, project_id)}


def next_phase(phases: Sequence[DeliveryPhaseConfig], current_key: str) -> DeliveryPhaseConfig | None:
    keys = [phase.key for phase in phases]
    if current_key not in keys:
        return None
    idx = keys.index(current_key)
    return phases[idx + 1] if idx + 1 < len(phases) else None


def seed_defaults(project: Project) -> None:
    """Every project starts with the default lifecycle (FR-002)."""
    project.phases = [
        DeliveryPhaseConfig(key=key, name=name, position=position)
        for position, (key, name) in enumerate(DEFAULT_PHASES)
    ]


async def active_delivery_count(session: AsyncSession, project_id: uuid.UUID) -> int:
    count = await session.scalar(
        select(func.count()).select_from(Delivery).where(Delivery.project_id == project_id, Delivery.archived_at.is_(None))
    )
    return count or 0


async def get_config(session: AsyncSession, project_id: uuid.UUID) -> PhaseConfigRead:
    project = await session.get(Project, project_id)
    if project is None:
        raise NotFoundError("Project not found")
    agent_counts = dict(
        (
            await session.execute(
                select(PipelineStep.target, func.count())
                .where(PipelineStep.project_id == project_id, PipelineStep.scope == PipelineScope.PHASE)
                .group_by(PipelineStep.target)
            )
        ).all()
    )
    active = await active_delivery_count(session, project_id)
    return PhaseConfigRead(
        version=project.phases_version,
        editable=active == 0,
        active_deliveries=active,
        phases=[
            PhaseRead(
                key=phase.key,
                name=phase.name,
                position=phase.position,
                fixed=phase.fixed,
                agent_count=agent_counts.get(phase.key, 0),
            )
            for phase in await ordered_phases(session, project_id)
        ],
    )
