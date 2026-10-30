"""Delivery lifecycle: the project's configured phases, always ending in Task Breakdown -> Execution."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import (
    EXECUTION,
    INITIAL_KEY,
    TASK_BREAKDOWN,
    Delivery,
    DeliveryStageData,
    KanbanBoard,
    StageStatus,
    TaskCard,
)
from app.schemas.delivery import DeliveryCreate, StageUpdate
from app.services import boards as board_service
from app.services.delivery_archive import broadcast_delivery, ensure_active
from app.services.delivery_phases import lock_project, next_phase, ordered_phases
from app.services.errors import ConflictError, NotFoundError
from app.services.orchestrator import orchestrator
from app.services.task_parser import parse_tasks


async def get_delivery(session: AsyncSession, delivery_id: uuid.UUID, *, with_cards: bool = False) -> Delivery:
    options = [selectinload(Delivery.stages), selectinload(Delivery.source_idea)]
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


def stage_of(delivery: Delivery, phase: str) -> DeliveryStageData:
    for stage in delivery.stages:
        if stage.phase == phase:
            return stage
    raise NotFoundError(f"Phase '{phase}' has not started for this delivery")


async def build_delivery(session: AsyncSession, project_id: uuid.UUID, data: DeliveryCreate) -> Delivery:
    """A new delivery in the project's first phase, flushed but neither committed nor broadcast,
    so callers can compose it in a larger transaction (discover confirm, feature 019)."""
    # Same lock as saving phases, so a delivery never starts in a half-saved sequence (research R4).
    await lock_project(session, project_id)
    first = (await ordered_phases(session, project_id))[0].key
    delivery = Delivery(project_id=project_id, title=data.title, objective=data.objective, phase=first)
    delivery.stages = [DeliveryStageData(phase=first, content="", artifacts={})]
    session.add(delivery)
    await session.flush()
    return delivery


async def create_delivery(session: AsyncSession, project_id: uuid.UUID, data: DeliveryCreate) -> Delivery:
    delivery = await build_delivery(session, project_id, data)
    await session.commit()
    return await get_delivery(session, delivery.id, with_cards=True)


def apply_stage_draft(
    stage: DeliveryStageData, content: str | None = None, artifacts: dict[str, Any] | None = None
) -> None:
    """Writes a phase artifact and leaves it as a draft; no commit, no broadcast (update_stage, confirm)."""
    if content is not None:
        stage.content = content
    if artifacts is not None:
        stage.artifacts = {**stage.artifacts, **artifacts}
    if stage.phase == TASK_BREAKDOWN and (content is not None and artifacts is None):
        stage.artifacts = {**stage.artifacts, "tasks": list(parse_tasks(stage.content))}
    stage.status = StageStatus.DRAFT


async def update_stage(
    session: AsyncSession, delivery: Delivery, phase: str, data: StageUpdate
) -> DeliveryStageData:
    """Manual edit of a phase artifact. Editing an approved artifact reopens it as a draft."""
    ensure_active(delivery)
    if phase != delivery.phase:
        raise ConflictError("Only the current phase of the delivery can be edited")
    stage = stage_of(delivery, phase)
    if stage.status == StageStatus.RUNNING:
        raise ConflictError("Agents are still producing this phase")
    apply_stage_draft(stage, data.content, data.artifacts)
    await session.commit()
    await _broadcast(delivery)
    return stage


async def approve_stage(session: AsyncSession, delivery: Delivery, phase: str) -> DeliveryStageData:
    ensure_active(delivery)
    if phase != delivery.phase:
        raise ConflictError("Only the current phase of the delivery can be approved")
    stage = stage_of(delivery, phase)
    if stage.status == StageStatus.RUNNING:
        raise ConflictError("Agents are still producing this phase")
    if not stage.content.strip() and not stage.artifacts.get("tasks"):
        raise ConflictError("Cannot approve an empty artifact")
    if phase == TASK_BREAKDOWN and not parse_tasks(stage.content, stage.artifacts):
        raise ConflictError("The task list has no tasks")
    stage.status = StageStatus.APPROVED
    await session.commit()
    await _broadcast(delivery)
    return stage


async def advance_delivery(session: AsyncSession, delivery: Delivery) -> tuple[Delivery, KanbanBoard | None]:
    """Moves the delivery to its next phase; requires the current phase's artifact to be approved.

    Leaving Task Breakdown generates one Backlog card per task on the project's default board and
    enters Execution; that board is returned too (None for other phases).
    """
    ensure_active(delivery)
    following = next_phase(await ordered_phases(session, delivery.project_id), delivery.phase)
    if following is None:
        raise ConflictError("Delivery is already in execution")
    current = stage_of(delivery, delivery.phase)
    if current.status != StageStatus.APPROVED:
        raise ConflictError(f"Phase '{delivery.phase}' must be approved before advancing")

    new_cards: list[TaskCard] = []
    board: KanbanBoard | None = None
    if following.key == EXECUTION:
        board = await board_service.get_default_board(session, delivery.project_id)
        tasks = parse_tasks(current.content, current.artifacts)
        start = await orchestrator._next_position(session, board.id, INITIAL_KEY)
        first = await board_service.allocate_card_numbers(session, board, len(tasks)) if tasks else 0
        for i, task in enumerate(tasks):
            new_cards.append(
                TaskCard(
                    project_id=delivery.project_id,
                    board=board,
                    number=first + i,
                    delivery_id=delivery.id,
                    title=task["title"],
                    description=task["description"],
                    column=INITIAL_KEY,
                    position=start + i,
                )
            )
        session.add_all(new_cards)
    else:
        delivery.stages.append(DeliveryStageData(phase=following.key, content="", artifacts={}))
    delivery.phase = following.key
    await session.commit()

    for card in new_cards:
        await orchestrator.trigger_column(session, card)
    await _broadcast(delivery)
    return await get_delivery(session, delivery.id, with_cards=True), board


async def execution_preview(session: AsyncSession, delivery: Delivery) -> tuple[KanbanBoard, int]:
    """Where and how many cards advancing to Execution would create (FR-034); only from an
    approved Task Breakdown that is followed by Execution."""
    ensure_active(delivery)
    following = next_phase(await ordered_phases(session, delivery.project_id), delivery.phase)
    current = stage_of(delivery, delivery.phase)
    if following is None or following.key != EXECUTION or current.status != StageStatus.APPROVED:
        raise ConflictError("A entrega não está pronta para ir para a Execução")
    board = await board_service.get_default_board(session, delivery.project_id)
    return board, len(parse_tasks(current.content, current.artifacts))


async def _broadcast(delivery: Delivery) -> None:
    await broadcast_delivery(delivery)
