"""Handoff between Kanban columns (feature 027, ADR-0017).

A producing column's last agent leaves a structured summary; each successful run of the column saves
a new immutable version for the card. A consuming column's job carries the newest version of any other
column of the card's board (research R5), shown to its first agent only.
"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CardHandoff, CardStatus, HandoffOrigin, TaskCard, User
from app.schemas.handoff import (
    CardHandoffColumnRead,
    CardHandoffCreate,
    CardHandoffRead,
    CardHandoffsRead,
    CardHandoffVersionItem,
    DispatchHandoff,
    HandoffAuthor,
    HandoffContent,
    HandoffProducer,
)
from app.schemas.ws_messages import CardHandoffEvent
from app.services import boards as board_service
from app.services.connection_manager import manager
from app.services.errors import CardRunningError, HandoffColumnNotProducerError, HandoffNotFoundError

HANDOFF_UNAVAILABLE = "Handoff indisponível: nenhuma coluna produziu handoff para este card."
HANDOFF_MISSING = "Handoff inválido: a cadeia terminou sem um handoff válido."


async def latest_for_dispatch(session: AsyncSession, card: TaskCard) -> CardHandoff | None:
    """Newest version of the last other column of the card's board that saved a handoff (R5)."""
    return await session.scalar(
        select(CardHandoff)
        .where(
            CardHandoff.card_id == card.id,
            CardHandoff.board_id == card.board_id,
            CardHandoff.column_key != card.column,
        )
        .order_by(CardHandoff.created_at.desc(), CardHandoff.version.desc())
        .limit(1)
    )


async def to_dispatch(session: AsyncSession, card: TaskCard, handoff: CardHandoff) -> DispatchHandoff:
    return DispatchHandoff(
        column_key=handoff.column_key,
        column_name=await board_service.column_name(session, card.board_id, handoff.column_key),
        version=handoff.version,
        content=HandoffContent.model_validate(handoff.content),
    )


async def _next_version(session: AsyncSession, card_id: uuid.UUID, column_key: str) -> int:
    current = await session.scalar(
        select(func.max(CardHandoff.version)).where(
            CardHandoff.card_id == card_id, CardHandoff.column_key == column_key
        )
    )
    return (current or 0) + 1


async def create_version(
    session: AsyncSession,
    card: TaskCard,
    column_key: str,
    content: HandoffContent,
    *,
    origin: HandoffOrigin,
    agent_run_id: uuid.UUID | None = None,
    edited_by: uuid.UUID | None = None,
) -> CardHandoff:
    """Saves version max + 1 of (card, column) and commits (R9). The card row is locked meanwhile; the
    unique key backs it where the lock is ignored (SQLite), with one retry."""
    for attempt in range(2):
        await session.execute(select(TaskCard.id).where(TaskCard.id == card.id).with_for_update())
        handoff = CardHandoff(
            project_id=card.project_id,
            card_id=card.id,
            board_id=card.board_id,
            column_key=column_key,
            version=await _next_version(session, card.id, column_key),
            content=content.model_dump(),
            origin=origin,
            agent_run_id=agent_run_id,
            edited_by=edited_by,
        )
        session.add(handoff)
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            if attempt:
                raise
            continue
        return handoff
    raise AssertionError("unreachable")


async def broadcast(handoff: CardHandoff) -> None:
    await manager.broadcast(
        handoff.project_id,
        CardHandoffEvent(card_id=handoff.card_id, column_key=handoff.column_key, version=handoff.version),
    )


# ---------- reading and human edits (US3) ----------


async def _read(session: AsyncSession, card: TaskCard, handoff: CardHandoff) -> CardHandoffRead:
    author = await session.get(User, handoff.edited_by) if handoff.edited_by else None
    return CardHandoffRead(
        id=handoff.id,
        column_key=handoff.column_key,
        column_name=await board_service.column_name(session, card.board_id, handoff.column_key),
        version=handoff.version,
        origin=handoff.origin,
        agent_run_id=handoff.agent_run_id,
        edited_by=HandoffAuthor.model_validate(author) if author is not None else None,
        created_at=handoff.created_at,
        content=HandoffContent.model_validate(handoff.content),
    )


async def list_for_card(session: AsyncSession, card: TaskCard) -> CardHandoffsRead:
    versions = (
        await session.scalars(
            select(CardHandoff)
            .where(CardHandoff.card_id == card.id, CardHandoff.board_id == card.board_id)
            .order_by(CardHandoff.created_at.desc(), CardHandoff.version.desc())
        )
    ).all()
    by_column: dict[str, list[CardHandoff]] = {}
    for handoff in versions:  # newest first, so the first column seen is the most recent one
        by_column.setdefault(handoff.column_key, []).append(handoff)
    columns = [
        CardHandoffColumnRead(
            column_key=key,
            column_name=await board_service.column_name(session, card.board_id, key),
            latest=await _read(session, card, items[0]),
            versions=[
                CardHandoffVersionItem(version=h.version, origin=h.origin, created_at=h.created_at)
                for h in sorted(items, key=lambda h: h.version, reverse=True)
            ],
        )
        for key, items in by_column.items()
    ]
    producers = [
        HandoffProducer(key=c.key, name=c.name)
        for c in await board_service.active_columns(session, card.board_id)
        if c.handoff_produces
    ]
    return CardHandoffsRead(producers=producers, columns=columns)


async def get_version(session: AsyncSession, card: TaskCard, column_key: str, version: int) -> CardHandoffRead:
    handoff = await session.scalar(
        select(CardHandoff).where(
            CardHandoff.card_id == card.id, CardHandoff.column_key == column_key, CardHandoff.version == version
        )
    )
    if handoff is None:
        raise HandoffNotFoundError(f"Versão {version} do handoff de '{column_key}' não encontrada")
    return await _read(session, card, handoff)


async def create_human(
    session: AsyncSession, card: TaskCard, data: CardHandoffCreate, user_id: uuid.UUID | None
) -> CardHandoffRead:
    if card.status == CardStatus.RUNNING or card.current_job_id is not None:
        raise CardRunningError("O card está em execução; edite o handoff quando terminar.")
    column = await board_service.find_column(session, card.board_id, data.column_key)
    if column is None or column.removed_at is not None or not column.handoff_produces:
        raise HandoffColumnNotProducerError(
            "Só colunas ativas que produzem handoff recebem uma nova versão",
            errors=[{"loc": ["column_key"], "msg": "handoff_column_not_producer"}],
        )
    handoff = await create_version(
        session,
        card,
        data.column_key,
        data.content,
        origin=HandoffOrigin.HUMAN,
        edited_by=user_id,
    )
    await broadcast(handoff)
    return await _read(session, card, handoff)
