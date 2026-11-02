"""Archiving deliveries: read-only guard, active-work check, permanent archive with its
report snapshot, and delete."""

import logging
import uuid
from collections.abc import Callable
from typing import Any

from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.current_user import CurrentUser
from app.models import (
    AgentRun,
    AgentRunStatus,
    CardStatus,
    Delivery,
    DeliveryArchiveAction,
    DeliveryArchiveEvent,
    DeliveryDeletion,
    DeliveryStageData,
    StageStatus,
    TaskCard,
)
from app.models.mixins import utcnow
from app.schemas.delivery_report import DeliveryReport
from app.schemas.ws_messages import DeliveryDeletedEvent, DeliveryEvent
from app.services import delivery_report
from app.services.errors import DeliveryArchivedError, DeliveryBusyError, ValidationFailed
from app.services.orchestrator import orchestrator

ACTIVE_CARD_STATUSES = (CardStatus.RUNNING, CardStatus.QUEUED, CardStatus.WAITING_SLOT)
# Phases with agent work pending or running; `waiting_slot` starts on its own (feature 028, FR-027).
ACTIVE_STAGE_STATUSES = (StageStatus.RUNNING, StageStatus.WAITING_SLOT)
ACTIVE_RUN_STATUSES = (AgentRunStatus.PENDING, AgentRunStatus.RUNNING)
SNAPSHOT_SCHEMA_VERSION = 1

logger = logging.getLogger(__name__)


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
    """Phases and cards with agent work pending or running (queued and waiting cards and phases
    included: they would start on their own once a runner or a slot is free)."""
    running_stages = await session.scalars(
        select(DeliveryStageData.phase).where(
            DeliveryStageData.delivery_id == delivery.id, DeliveryStageData.status.in_(ACTIVE_STAGE_STATUSES)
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
    card_ids = await _card_ids(session, delivery.id)
    # Conditional update: of two concurrent archives only one matches the row.
    result = await session.execute(
        update(Delivery)
        .where(Delivery.id == delivery.id, Delivery.archived_at.is_(None))
        .values(archived_at=utcnow(), archived_by=user.username, archived_by_id=user.id, archive_reason=reason)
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
            actor_id=user.id,
            phase=delivery.phase,
        )
    )
    # Archive, event and snapshot commit together: if the report fails, nothing is archived (FR-020).
    await session.flush()
    report = await delivery_report.build_report(session, delivery.id)
    await save_snapshot(session, delivery.id, report, backfilled=False)
    await session.commit()
    await session.refresh(delivery)
    await broadcast_delivery(delivery)
    await _release_worktrees(delivery.project_id, delivery.id, card_ids)


def snapshot_envelope(report: DeliveryReport, *, backfilled: bool) -> dict[str, Any]:
    return {
        "schema_version": SNAPSHOT_SCHEMA_VERSION,
        "generated_at": utcnow().isoformat(),
        "backfilled": backfilled,
        "report": report.model_dump(mode="json"),
    }


async def save_snapshot(
    session: AsyncSession, delivery_id: uuid.UUID, report: DeliveryReport, *, backfilled: bool
) -> None:
    """Writes the audit snapshot once; the `IS NULL` guard keeps it immutable (FR-021)."""
    await session.execute(
        update(Delivery)
        .where(Delivery.id == delivery_id, Delivery.report_snapshot.is_(None))
        .values(report_snapshot=snapshot_envelope(report, backfilled=backfilled))
        .execution_options(synchronize_session=False)
    )


async def backfill_report_snapshots(session_factory: Callable[[], AsyncSession]) -> int:
    """Snapshots archived deliveries that predate them (research R7). Idempotent; one commit per
    delivery, so a failing report is logged and skipped without blocking the others."""
    async with session_factory() as session:
        ids = list(
            await session.scalars(
                select(Delivery.id).where(Delivery.archived_at.is_not(None), Delivery.report_snapshot.is_(None))
            )
        )
    filled = 0
    for delivery_id in ids:
        try:
            async with session_factory() as session:
                report = await delivery_report.build_report(session, delivery_id)
                await save_snapshot(session, delivery_id, report, backfilled=True)
                await session.commit()
            filled += 1
        except Exception:
            logger.exception("Could not snapshot the report of archived delivery %s", delivery_id)
    return filled


async def delete_delivery(session: AsyncSession, delivery: Delivery, confirm_title: str, user: CurrentUser) -> None:
    """Permanent removal of the delivery and everything under it, leaving only a DeliveryDeletion."""
    if confirm_title.strip() != delivery.title.strip():
        raise ValidationFailed(
            "The confirmation does not match the delivery title",
            errors=[{"loc": ["body", "confirm_title"], "msg": "must match the delivery title"}],
        )
    await _ensure_idle(session, delivery)
    delivery_id, project_id = delivery.id, delivery.project_id
    released_cards = await _card_ids(session, delivery_id)
    session.add(
        DeliveryDeletion(delivery_id=delivery_id, project_id=project_id, title=delivery.title, deleted_by=user.username, deleted_by_id=user.id)
    )
    # AgentRun is not an ORM child of Delivery; delete its rows explicitly so the result does
    # not depend on the database enforcing ON DELETE CASCADE (SQLite in tests does not).
    card_ids = select(TaskCard.id).where(TaskCard.delivery_id == delivery_id)
    await session.execute(
        delete(AgentRun)
        .where(or_(AgentRun.delivery_id == delivery_id, AgentRun.card_id.in_(card_ids)))
        .execution_options(synchronize_session=False)
    )
    await session.delete(delivery)
    await session.commit()
    await orchestrator.connections.broadcast(project_id, DeliveryDeletedEvent(delivery_id=delivery_id))
    await _release_worktrees(project_id, delivery_id, released_cards)


async def _card_ids(session: AsyncSession, delivery_id: uuid.UUID) -> list[uuid.UUID]:
    return list(await session.scalars(select(TaskCard.id).where(TaskCard.delivery_id == delivery_id)))


async def _release_worktrees(project_id: uuid.UUID, delivery_id: uuid.UUID, card_ids: list[uuid.UUID]) -> None:
    """The delivery ended its cycle: its worktree and those of its cards go away (feature 028, FR-036)."""
    await orchestrator.release_worktrees(
        project_id, [("delivery", delivery_id), *(("card", card_id) for card_id in card_ids)]
    )
