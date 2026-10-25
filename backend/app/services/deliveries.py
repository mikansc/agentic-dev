"""Delivery lifecycle: Discovery -> Technical Studies -> Technical Decisions -> Task Breakdown -> Execution."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Delivery, DeliveryPhase, DeliveryStageData, KanbanColumn, StageStatus, TaskCard
from app.schemas.delivery import DeliveryCreate, StageUpdate
from app.services.delivery_archive import broadcast_delivery, ensure_active
from app.services.errors import ConflictError, NotFoundError
from app.services.orchestrator import orchestrator
from app.services.task_parser import parse_tasks


async def get_delivery(session: AsyncSession, delivery_id: uuid.UUID, *, with_cards: bool = False) -> Delivery:
    options = [selectinload(Delivery.stages)]
    if with_cards:
        options.append(selectinload(Delivery.cards))
    delivery = await session.scalar(
        select(Delivery)
        .options(*options)
        .where(Delivery.id == delivery_id)
        .execution_options(populate_existing=True)
    )
    if delivery is None:
        raise NotFoundError("Delivery not found")
    return delivery


def stage_of(delivery: Delivery, phase: DeliveryPhase) -> DeliveryStageData:
    for stage in delivery.stages:
        if stage.phase == phase:
            return stage
    raise NotFoundError(f"Phase '{phase}' has not started for this delivery")


async def create_delivery(session: AsyncSession, project_id: uuid.UUID, data: DeliveryCreate) -> Delivery:
    delivery = Delivery(project_id=project_id, title=data.title, objective=data.objective, phase=DeliveryPhase.DISCOVERY)
    delivery.stages = [DeliveryStageData(phase=DeliveryPhase.DISCOVERY, content="", artifacts={})]
    session.add(delivery)
    await session.commit()
    return await get_delivery(session, delivery.id, with_cards=True)


async def update_stage(
    session: AsyncSession, delivery: Delivery, phase: DeliveryPhase, data: StageUpdate
) -> DeliveryStageData:
    """Manual edit of a phase artifact. Editing an approved artifact reopens it as a draft."""
    ensure_active(delivery)
    if phase != delivery.phase:
        raise ConflictError("Only the current phase of the delivery can be edited")
    stage = stage_of(delivery, phase)
    if stage.status == StageStatus.RUNNING:
        raise ConflictError("Agents are still producing this phase")
    if data.content is not None:
        stage.content = data.content
    if data.artifacts is not None:
        stage.artifacts = {**stage.artifacts, **data.artifacts}
    if phase == DeliveryPhase.TASK_BREAKDOWN and (data.content is not None and data.artifacts is None):
        stage.artifacts = {**stage.artifacts, "tasks": list(parse_tasks(stage.content))}
    stage.status = StageStatus.DRAFT
    await session.commit()
    await _broadcast(delivery)
    return stage


async def approve_stage(session: AsyncSession, delivery: Delivery, phase: DeliveryPhase) -> DeliveryStageData:
    ensure_active(delivery)
    if phase != delivery.phase:
        raise ConflictError("Only the current phase of the delivery can be approved")
    stage = stage_of(delivery, phase)
    if stage.status == StageStatus.RUNNING:
        raise ConflictError("Agents are still producing this phase")
    if not stage.content.strip() and not stage.artifacts.get("tasks"):
        raise ConflictError("Cannot approve an empty artifact")
    if phase == DeliveryPhase.TASK_BREAKDOWN and not parse_tasks(stage.content, stage.artifacts):
        raise ConflictError("The task list has no tasks")
    stage.status = StageStatus.APPROVED
    await session.commit()
    await _broadcast(delivery)
    return stage


async def advance_delivery(session: AsyncSession, delivery: Delivery) -> Delivery:
    """Moves the delivery to its next phase; requires the current phase's artifact to be approved.

    Leaving Task Breakdown generates one Backlog card per task and enters Execution.
    """
    ensure_active(delivery)
    next_phase = delivery.phase.next()
    if next_phase is None:
        raise ConflictError("Delivery is already in execution")
    current = stage_of(delivery, delivery.phase)
    if current.status != StageStatus.APPROVED:
        raise ConflictError(f"Phase '{delivery.phase}' must be approved before advancing")

    new_cards: list[TaskCard] = []
    if next_phase == DeliveryPhase.EXECUTION:
        for position, task in enumerate(parse_tasks(current.content, current.artifacts)):
            new_cards.append(
                TaskCard(
                    project_id=delivery.project_id,
                    delivery_id=delivery.id,
                    title=task["title"],
                    description=task["description"],
                    column=KanbanColumn.BACKLOG,
                    position=position,
                )
            )
        session.add_all(new_cards)
    else:
        delivery.stages.append(DeliveryStageData(phase=next_phase, content="", artifacts={}))
    delivery.phase = next_phase
    await session.commit()

    for card in new_cards:
        await orchestrator.trigger_column(session, card)
    await _broadcast(delivery)
    return await get_delivery(session, delivery.id, with_cards=True)


async def _broadcast(delivery: Delivery) -> None:
    await broadcast_delivery(delivery)
