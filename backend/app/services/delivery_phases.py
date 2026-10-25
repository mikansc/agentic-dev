"""The project's delivery phase configuration: the single source of phase order and names."""

import secrets
import uuid
from collections.abc import Sequence

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    DEFAULT_PHASES,
    EXECUTION,
    FIXED_PHASES,
    TASK_BREAKDOWN,
    Delivery,
    DeliveryPhaseConfig,
    PipelineScope,
    PipelineStep,
    Project,
)
from app.schemas.phases import PhaseConfigRead, PhaseConfigUpdate, PhaseRead, PhaseWrite
from app.schemas.ws_messages import PhasesUpdatedEvent
from app.services.connection_manager import manager
from app.services.errors import NotFoundError, PhasesChangedError, PhasesLockedError, ValidationFailed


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


async def lock_project(session: AsyncSession, project_id: uuid.UUID) -> Project:
    """Row lock that serializes saving phases with creating deliveries (research R4).

    A no-op on SQLite, where writes are serialized anyway.
    """
    project = await session.scalar(select(Project).where(Project.id == project_id).with_for_update())
    if project is None:
        raise NotFoundError("Project not found")
    return project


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


def _validate(current: Sequence[DeliveryPhaseConfig], phases: list[PhaseWrite]) -> None:
    """Rules of research R3 that need the current configuration; field rules are in the schema."""
    errors: list[dict[str, object]] = []
    known = {phase.key for phase in current}
    seen_keys: set[str] = set()
    seen_names: set[str] = set()
    for i, phase in enumerate(phases):
        if phase.key is not None:
            if phase.key not in known:
                errors.append({"loc": ["body", "phases", i, "key"], "msg": "Unknown phase"})
            elif phase.key in seen_keys:
                errors.append({"loc": ["body", "phases", i, "key"], "msg": "Phase listed twice"})
            seen_keys.add(phase.key)
        folded = phase.name.casefold()
        if folded in seen_names:
            errors.append({"loc": ["body", "phases", i, "name"], "msg": "Another phase already has this name"})
        seen_names.add(folded)
    if [phase.key for phase in phases[-2:]] != list(FIXED_PHASES):
        errors.append(
            {"loc": ["body", "phases"], "msg": f"'{TASK_BREAKDOWN}' and '{EXECUTION}' must be the last two phases"}
        )
    # Existing phases keep their relative order: only new phases are inserted between them.
    order = {phase.key: phase.position for phase in current}
    kept = [order[phase.key] for phase in phases if phase.key in order]
    if kept != sorted(kept):
        errors.append({"loc": ["body", "phases"], "msg": "Existing phases cannot be reordered"})
    if errors:
        raise ValidationFailed("Invalid phase configuration", errors=errors)


async def replace_phases(session: AsyncSession, project_id: uuid.UUID, data: PhaseConfigUpdate) -> PhaseConfigRead:
    """Saves the whole ordered list at once (FR-007): adds, renames and removes phases."""
    project = await lock_project(session, project_id)
    active = await active_delivery_count(session, project_id)
    if active:
        raise PhasesLockedError("Archive or delete the active deliveries to edit the phases", active_deliveries=active)
    if data.version != project.phases_version:
        raise PhasesChangedError("The phase configuration changed; reload it", version=project.phases_version)
    current = await ordered_phases(session, project_id)
    _validate(current, data.phases)

    removed = {phase.key for phase in current} - {phase.key for phase in data.phases if phase.key}
    await session.execute(delete(DeliveryPhaseConfig).where(DeliveryPhaseConfig.project_id == project_id))
    # Flush the delete first so the (project, key) and (project, position) unique keys are free again.
    await session.flush()
    session.add_all(
        DeliveryPhaseConfig(
            project_id=project_id, key=phase.key or f"p_{secrets.token_hex(4)}", name=phase.name, position=position
        )
        for position, phase in enumerate(data.phases)
    )
    if removed:
        # Only the pipelines go: stages, runs and archive events of removed phases stay (FR-026).
        await session.execute(
            delete(PipelineStep).where(
                PipelineStep.project_id == project_id,
                PipelineStep.scope == PipelineScope.PHASE,
                PipelineStep.target.in_(removed),
            )
        )
    project.phases_version += 1
    await session.commit()
    await manager.broadcast(project_id, PhasesUpdatedEvent(project_id=project_id, version=project.phases_version))
    return await get_config(session, project_id)
