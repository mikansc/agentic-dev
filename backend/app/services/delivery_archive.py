"""Archiving deliveries: read-only guard, active-work check, archive/unarchive and delete."""

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.current_user import CurrentUser
from app.models import (
    AgentRun,
    AgentRunStatus,
    CardStatus,
    Delivery,
    DeliveryArchiveAction,
    DeliveryArchiveEvent,
    DeliveryStageData,
    StageStatus,
    TaskCard,
)
from app.models.mixins import utcnow
from app.schemas.ws_messages import DeliveryEvent
from app.services.errors import DeliveryArchivedError, DeliveryBusyError
from app.services.orchestrator import orchestrator

ACTIVE_CARD_STATUSES = (CardStatus.RUNNING, CardStatus.QUEUED)
ACTIVE_RUN_STATUSES = (AgentRunStatus.PENDING, AgentRunStatus.RUNNING)


async def broadcast_delivery(delivery: Delivery) -> None:
    await orchestrator.connections.broadcast(
        delivery.project_id,
        DeliveryEvent(delivery_id=delivery.id, phase=delivery.phase, archived=delivery.archived_at is not None),
    )


def ensure_active(delivery: Delivery) -> None:
    """Archived deliveries are read-only; every mutation of them or their cards calls this first."""
    if delivery.archived_at is not None:
        raise DeliveryArchivedError("Delivery is archived and read-only")


async def active_work(session: AsyncSession, delivery: Delivery) -> dict[str, list[str]]:
    """Phases and cards with agent work pending or running (queued cards included: they would
    start on their own once a runner connects)."""
    running_stages = await session.scalars(
        select(DeliveryStageData.phase).where(
            DeliveryStageData.delivery_id == delivery.id, DeliveryStageData.status == StageStatus.RUNNING
        )
    )
    stage_runs = await session.scalars(
        select(AgentRun.target).where(AgentRun.delivery_id == delivery.id, AgentRun.status.in_(ACTIVE_RUN_STATUSES))
    )
    card_ids = select(TaskCard.id).where(TaskCard.delivery_id == delivery.id)
    busy_cards = await session.scalars(
        select(TaskCard.id).where(TaskCard.delivery_id == delivery.id, TaskCard.status.in_(ACTIVE_CARD_STATUSES))
    )
    card_runs = await session.scalars(
        select(AgentRun.card_id).where(AgentRun.card_id.in_(card_ids), AgentRun.status.in_(ACTIVE_RUN_STATUSES))
    )
    stages = {str(phase) for phase in running_stages} | set(stage_runs)
    cards = {str(card_id) for card_id in [*busy_cards, *card_runs] if card_id is not None}
    return {"stages": sorted(stages), "cards": sorted(cards)}


async def _ensure_idle(session: AsyncSession, delivery: Delivery) -> None:
    active = await active_work(session, delivery)
    if active["stages"] or active["cards"]:
        raise DeliveryBusyError(
            "Agent runs are pending or in progress; wait for them to finish or cancel them first", active=active
        )


async def archive_delivery(session: AsyncSession, delivery: Delivery, reason: str, user: CurrentUser) -> None:
    ensure_active(delivery)
    await _ensure_idle(session, delivery)
    # Conditional update: of two concurrent archives only one matches the row.
    result = await session.execute(
        update(Delivery)
        .where(Delivery.id == delivery.id, Delivery.archived_at.is_(None))
        .values(archived_at=utcnow(), archived_by=user.username, archive_reason=reason)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount == 0:  # type: ignore[attr-defined]
        await session.rollback()
        raise DeliveryArchivedError("Delivery is archived and read-only")
    session.add(
        DeliveryArchiveEvent(
            delivery_id=delivery.id,
            action=DeliveryArchiveAction.ARCHIVE,
            reason=reason,
            actor=user.username,
            phase=delivery.phase,
        )
    )
    await session.commit()
    await session.refresh(delivery)
    await broadcast_delivery(delivery)
