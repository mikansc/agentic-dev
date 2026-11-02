"""Card rules shared by the REST API and, through it, the MCP server (feature 014, research R3).

A card belongs to a project and optionally to one active delivery of it; a card without a delivery
is a standalone card. Column transitions and agent jobs stay in the orchestrator.
"""

import logging
import uuid

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.current_user import CurrentUser
from app.models import INITIAL_KEY, AgentRun, Delivery, KanbanBoard, TaskCard
from app.schemas.task_card import TaskCardCreate, TaskCardUpdate
from app.schemas.ws_messages import CardDeletedEvent
from app.services import boards as board_service
from app.services import projects as project_service
from app.services.delivery_archive import ACTIVE_CARD_STATUSES, ensure_active
from app.services.errors import CardNotEditableError, DeliveryCardBoardError, NotFoundError
from app.services.orchestrator import orchestrator

logger = logging.getLogger(__name__)


async def ensure_card_active(session: AsyncSession, card: TaskCard) -> None:
    """Cards of archived deliveries are read-only; standalone cards always pass."""
    if card.delivery_id is None:
        return
    delivery = await session.get(Delivery, card.delivery_id)
    assert delivery is not None
    ensure_active(delivery)



def ensure_editable(card: TaskCard) -> None:
    """Only cards waiting in the Backlog, with no agent job running or queued, change (FR-005)."""
    if card.is_archived:
        raise CardNotEditableError("Archived cards cannot be edited or deleted")
    if card.column != INITIAL_KEY:
        raise CardNotEditableError("Only cards in Backlog can be edited or deleted")
    if card.status in ACTIVE_CARD_STATUSES:
        raise CardNotEditableError("The card has an agent job running or queued")


async def resolve_delivery(session: AsyncSession, project_id: uuid.UUID, delivery_id: uuid.UUID) -> Delivery:
    """The active delivery a card is linked to; it must belong to the card's project."""
    delivery = await session.get(Delivery, delivery_id)
    if delivery is None or delivery.project_id != project_id:
        raise NotFoundError("Delivery not found")
    ensure_active(delivery)
    return delivery


def ensure_delivery_board(board: KanbanBoard) -> None:
    """Cards linked to a delivery live only on the default board (FR-020)."""
    if not board.is_default:
        raise DeliveryCardBoardError(
            "Cards vinculados a entregas só existem no quadro padrão",
            errors=[{"loc": ["delivery_id"], "msg": "delivery_card_board"}],
        )


async def create_card(session: AsyncSession, project_id: uuid.UUID, data: TaskCardCreate) -> TaskCard:
    """New card at the end of the board's Backlog (the default board when none is given), standalone
    or linked to `data.delivery_id`."""
    await project_service.get_project(session, project_id)
    board = await board_service.resolve_board(session, project_id, data.board_id)
    if data.delivery_id is not None:
        ensure_delivery_board(board)
        await resolve_delivery(session, project_id, data.delivery_id)
    card = TaskCard(
        project_id=project_id,
        board=board,
        number=await board_service.allocate_card_numbers(session, board),
        delivery_id=data.delivery_id,
        title=data.title,
        description=data.description,
        column=INITIAL_KEY,
        position=await orchestrator._next_position(session, board.id, INITIAL_KEY),
    )
    session.add(card)
    await session.commit()
    await orchestrator.trigger_column(session, card)
    return card


async def update_card(session: AsyncSession, card: TaskCard, data: TaskCardUpdate) -> TaskCard:
    """Applies the fields sent; the card keeps its column and position."""
    await ensure_card_active(session, card)
    ensure_editable(card)
    fields = data.model_fields_set
    if "delivery_id" in fields and data.delivery_id is not None:
        ensure_delivery_board(card.board)
        await resolve_delivery(session, card.project_id, data.delivery_id)
    if "title" in fields and data.title is not None:
        card.title = data.title
    if "description" in fields and data.description is not None:
        card.description = data.description
    if "delivery_id" in fields:
        # Set the key, not the relationship: removing the card from Delivery.cards would delete it
        # as an orphan.
        card.delivery_id = data.delivery_id
    await session.commit()
    await orchestrator.broadcast_card(card)
    return card


async def delete_card(session: AsyncSession, card: TaskCard, user: CurrentUser) -> None:
    """Permanent: the card, its agent runs and its logs (FR-006)."""
    await ensure_card_active(session, card)
    ensure_editable(card)
    card_id, project_id, delivery_id = card.id, card.project_id, card.delivery_id
    # AgentRun is not an ORM child of TaskCard; delete its rows explicitly so the result does not
    # depend on the database enforcing ON DELETE CASCADE (SQLite in tests does not).
    await session.execute(delete(AgentRun).where(AgentRun.card_id == card_id).execution_options(synchronize_session=False))
    await session.delete(card)
    await session.commit()
    logger.info("Card %s of project %s deleted by %s", card_id, project_id, user.username)
    await orchestrator.connections.broadcast(project_id, CardDeletedEvent(card_id=card_id, delivery_id=delivery_id))
    await orchestrator.release_worktree(project_id, "card", card_id)
