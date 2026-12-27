"""Archiving epics: read-only guard, active-work check, permanent archive with its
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
    DiscoverIdea,
    Epic,
    EpicArchiveAction,
    EpicArchiveEvent,
    EpicDeletion,
    IdeaKind,
    TaskCard,
    TechDecision,
    TechDecisionVersion,
    TechRound,
)
from app.models.mixins import utcnow
from app.schemas.epic_report import EpicReport
from app.schemas.ws_messages import EpicDeletedEvent, EpicEvent
from app.services import epic_execution, epic_report
from app.services.errors import EpicArchivedError, EpicBusyError, ProductInReviewError, ValidationFailed
from app.services.orchestrator import orchestrator

ACTIVE_CARD_STATUSES = (CardStatus.RUNNING, CardStatus.QUEUED, CardStatus.WAITING_SLOT)
ACTIVE_RUN_STATUSES = (AgentRunStatus.PENDING, AgentRunStatus.RUNNING)
# 1 was the delivery report (before feature 029), 2 the epic report before repositories (D18); see
# schemas/epic_report.SNAPSHOT_SCHEMAS.
SNAPSHOT_SCHEMA_VERSION = 3

logger = logging.getLogger(__name__)


async def broadcast_epic(epic: Epic) -> None:
    await orchestrator.connections.broadcast(
        epic.project_id,
        EpicEvent(
            epic_id=epic.id,
            status=epic.status,
            archived=epic.archived_at is not None,
            product_in_review=epic.product_review_at is not None,
            job_state=epic_execution.job_state(epic),
        ),
    )


def ensure_active(epic: Epic) -> None:
    """Archived epics are read-only; every mutation of them or their cards calls this first."""
    if epic.archived_at is not None:
        raise EpicArchivedError("Epic is archived and read-only")


def ensure_product_not_in_review(epic: Epic) -> None:
    """While the product conversation is reopened, the technical actions and the approval wait for the
    new PRD (recomeçar conversas, D6)."""
    if epic.product_review_at is not None:
        raise ProductInReviewError("O produto do épico está em revisão: confirme o PRD novo antes de continuar")


async def active_work(session: AsyncSession, epic: Epic) -> dict[str, list[str]]:
    """Epic jobs and cards with agent work pending or running (queued and waiting cards included:
    they would start on their own once a runner or a slot is free)."""
    epic_runs = await session.scalars(
        select(AgentRun.target).where(AgentRun.epic_id == epic.id, AgentRun.status.in_(ACTIVE_RUN_STATUSES))
    )
    card_ids = select(TaskCard.id).where(TaskCard.epic_id == epic.id)
    busy_cards = await session.scalars(
        select(TaskCard.id).where(TaskCard.epic_id == epic.id, TaskCard.status.in_(ACTIVE_CARD_STATUSES))
    )
    card_runs = await session.scalars(
        select(AgentRun.card_id).where(AgentRun.card_id.in_(card_ids), AgentRun.status.in_(ACTIVE_RUN_STATUSES))
    )
    jobs = set(epic_runs)
    cards = {str(card_id) for card_id in [*busy_cards, *card_runs] if card_id is not None}
    return {"jobs": sorted(jobs), "cards": sorted(cards)}


async def _ensure_idle(session: AsyncSession, epic: Epic) -> None:
    active = await active_work(session, epic)
    if active["jobs"] or active["cards"]:
        raise EpicBusyError(
            "Agent runs are pending or in progress; wait for them to finish or cancel them first", active=active
        )


async def archive_epic(session: AsyncSession, epic: Epic, reason: str, user: CurrentUser) -> None:
    ensure_active(epic)
    await _ensure_idle(session, epic)
    card_ids = await _card_ids(session, epic.id)
    # Conditional update: of two concurrent archives only one matches the row.
    result = await session.execute(
        update(Epic)
        .where(Epic.id == epic.id, Epic.archived_at.is_(None))
        .values(archived_at=utcnow(), archived_by=user.username, archived_by_id=user.id, archive_reason=reason)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount == 0:  # type: ignore[attr-defined]
        await session.rollback()
        raise EpicArchivedError("Epic is archived and read-only")
    session.add(
        EpicArchiveEvent(
            epic_id=epic.id,
            action=EpicArchiveAction.ARCHIVE,
            reason=reason,
            actor=user.username,
            actor_id=user.id,
            status=epic.status,
        )
    )
    # Archive, event and snapshot commit together: if the report fails, nothing is archived (FR-020).
    await session.flush()
    report = await epic_report.build_report(session, epic.id)
    await save_snapshot(session, epic.id, report, backfilled=False)
    await session.commit()
    await session.refresh(epic)
    await broadcast_epic(epic)
    await _release_worktrees(epic.project_id, epic.id, card_ids)


def snapshot_envelope(report: EpicReport, *, backfilled: bool) -> dict[str, Any]:
    return {
        "schema_version": SNAPSHOT_SCHEMA_VERSION,
        "generated_at": utcnow().isoformat(),
        "backfilled": backfilled,
        "report": report.model_dump(mode="json"),
    }


async def save_snapshot(
    session: AsyncSession, epic_id: uuid.UUID, report: EpicReport, *, backfilled: bool
) -> None:
    """Writes the audit snapshot once; the `IS NULL` guard keeps it immutable (FR-021)."""
    await session.execute(
        update(Epic)
        .where(Epic.id == epic_id, Epic.report_snapshot.is_(None))
        .values(report_snapshot=snapshot_envelope(report, backfilled=backfilled))
        .execution_options(synchronize_session=False)
    )


async def backfill_report_snapshots(session_factory: Callable[[], AsyncSession]) -> int:
    """Snapshots archived epics that predate them (research R7). Idempotent; one commit per
    epic, so a failing report is logged and skipped without blocking the others."""
    async with session_factory() as session:
        ids = list(
            await session.scalars(
                select(Epic.id).where(Epic.archived_at.is_not(None), Epic.report_snapshot.is_(None))
            )
        )
    filled = 0
    for epic_id in ids:
        try:
            async with session_factory() as session:
                report = await epic_report.build_report(session, epic_id)
                await save_snapshot(session, epic_id, report, backfilled=True)
                await session.commit()
            filled += 1
        except Exception:
            logger.exception("Could not snapshot the report of archived epic %s", epic_id)
    return filled


async def delete_epic(session: AsyncSession, epic: Epic, confirm_title: str, user: CurrentUser) -> None:
    """Permanent removal of the epic and everything under it, leaving only an EpicDeletion."""
    if confirm_title.strip() != epic.title.strip():
        raise ValidationFailed(
            "The confirmation does not match the epic title",
            errors=[{"loc": ["body", "confirm_title"], "msg": "must match the epic title"}],
        )
    await _ensure_idle(session, epic)
    epic_id, project_id = epic.id, epic.project_id
    released_cards = await _card_ids(session, epic_id)
    session.add(
        EpicDeletion(epic_id=epic_id, project_id=project_id, title=epic.title, deleted_by=user.username, deleted_by_id=user.id)
    )
    # AgentRun is not an ORM child of Epic; delete its rows explicitly so the result does
    # not depend on the database enforcing ON DELETE CASCADE (SQLite in tests does not).
    card_ids = select(TaskCard.id).where(TaskCard.epic_id == epic_id)
    await session.execute(
        delete(AgentRun)
        .where(or_(AgentRun.epic_id == epic_id, AgentRun.card_id.in_(card_ids)))
        .execution_options(synchronize_session=False)
    )
    # The technical epic too, archived rows included (a reconfirmed PRD keeps them, D8).
    decisions = select(TechDecision.id).where(TechDecision.epic_id == epic_id)
    for statement in (
        delete(TechDecisionVersion).where(TechDecisionVersion.decision_id.in_(decisions)),
        delete(TechDecision).where(TechDecision.epic_id == epic_id),
        delete(TechRound).where(TechRound.epic_id == epic_id),
    ):
        await session.execute(statement.execution_options(synchronize_session=False))
    # The technical conversations belong to the epic, archived ones included; the product idea it came
    # from stays (unlinked).
    await session.execute(
        delete(DiscoverIdea)
        .where(DiscoverIdea.epic_id == epic_id, DiscoverIdea.kind == IdeaKind.TECHNICAL)
        .execution_options(synchronize_session=False)
    )
    await session.delete(epic)
    await session.commit()
    await orchestrator.connections.broadcast(project_id, EpicDeletedEvent(epic_id=epic_id))
    await _release_worktrees(project_id, epic_id, released_cards)


async def _card_ids(session: AsyncSession, epic_id: uuid.UUID) -> list[uuid.UUID]:
    return list(await session.scalars(select(TaskCard.id).where(TaskCard.epic_id == epic_id)))


async def _release_worktrees(project_id: uuid.UUID, epic_id: uuid.UUID, card_ids: list[uuid.UUID]) -> None:
    """The epic ended its cycle: its worktree and those of its cards go away (feature 028, FR-036)."""
    await orchestrator.release_worktrees(
        project_id, [("epic", epic_id), *(("card", card_id) for card_id in card_ids)]
    )
