"""Card rules shared by the REST API and, through it, the MCP server (feature 014, research R3).

A card belongs to a project and optionally to one active epic of it, on any of its boards (feature
029); a card without an epic is a standalone card. Column transitions and agent jobs stay in the orchestrator.
"""

import logging
import uuid

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.current_user import CurrentUser
from app.models import INITIAL_KEY, AgentRun, Epic, TaskCard
from app.schemas.task_card import TaskCardCreate, TaskCardUpdate
from app.schemas.ws_messages import CardDeletedEvent
from app.services import boards as board_service
from app.services import projects as project_service
from app.services.epic_archive import ACTIVE_CARD_STATUSES, ensure_active
from app.services.errors import CardNotEditableError, NotFoundError
from app.services.orchestrator import orchestrator

logger = logging.getLogger(__name__)


async def ensure_card_active(session: AsyncSession, card: TaskCard) -> None:
    """Cards of archived epics are read-only; standalone cards always pass."""
    if card.epic_id is None:
        return
    epic = await session.get(Epic, card.epic_id)
    assert epic is not None
    ensure_active(epic)

def ensure_editable(card: TaskCard) -> None:
    """Only cards waiting in the Backlog, with no agent job running or queued, change (FR-005)."""
    if card.is_archived:
        raise CardNotEditableError("Archived cards cannot be edited or deleted")
    if card.column != INITIAL_KEY:
        raise CardNotEditableError("Only cards in Backlog can be edited or deleted")
    if card.status in ACTIVE_CARD_STATUSES:
        raise CardNotEditableError("The card has an agent job running or queued")


async def resolve_epic(session: AsyncSession, project_id: uuid.UUID, epic_id: uuid.UUID) -> Epic:
    """The active epic a card is linked to; it must belong to the card's project."""
    epic = await session.get(Epic, epic_id)
    if epic is None or epic.project_id != project_id:
        raise NotFoundError("Epic not found")
    ensure_active(epic)
    return epic


async def create_card(session: AsyncSession, project_id: uuid.UUID, data: TaskCardCreate) -> TaskCard:
    """New card at the end of the board's Backlog (the default board when none is given), standalone
    or linked to `data.epic_id`."""
    await project_service.get_project(session, project_id)
    board = await board_service.resolve_board(session, project_id, data.board_id)
    epic = await resolve_epic(session, project_id, data.epic_id) if data.epic_id is not None else None
    card = TaskCard(
        project_id=project_id,
        board=board,
        number=await board_service.allocate_card_numbers(session, board),
        epic=epic,
        type=data.type,
        title=data.title,
        description=data.description,
        column=INITIAL_KEY,
        position=await orchestrator._next_position(session, board.id, INITIAL_KEY),
        agentic_execution=data.agentic_execution,
    )
    session.add(card)
    await session.commit()
    await orchestrator.trigger_column(session, card)
    return card


async def update_card(session: AsyncSession, card: TaskCard, data: TaskCardUpdate) -> TaskCard:
    """Applies the fields sent; the card keeps its column, position and board.

    A payload with only `type` changes the type in any column and status, including a running job,
    and on an archived card (D2); a card that is not archived stays read-only while its epic is
    archived. Any other payload stays restricted to an idle Backlog card of an active epic; a
    payload mixing `type` with another field follows that rule and applies nothing when refused.
    """
    fields = data.model_fields_set
    type_only = fields == {"type"}
    # An archived card may change its type; a card that is not archived remains read-only while its
    # epic is archived.
    if not type_only or not card.is_archived:
        await ensure_card_active(session, card)
    if not type_only:
        ensure_editable(card)
    if "epic_id" in fields and data.epic_id is not None:
        await resolve_epic(session, card.project_id, data.epic_id)
    if "type" in fields:
        assert data.type is not None  # the schema refuses `type: null`
        card.type = data.type
    if "title" in fields and data.title is not None:
        card.title = data.title
    if "description" in fields and data.description is not None:
        card.description = data.description
    if "epic_id" in fields:
        # Set the key, not the relationship: removing the card from Epic.cards would delete it
        # as an orphan.
        card.epic_id = data.epic_id
    await session.commit()
    await session.refresh(card, ["epic"])
    await orchestrator.broadcast_card(card)
    return card


async def delete_card(session: AsyncSession, card: TaskCard, user: CurrentUser) -> None:
    """Permanent: the card, its agent runs and its logs (FR-006)."""
    await ensure_card_active(session, card)
    ensure_editable(card)
    card_id, project_id, epic_id = card.id, card.project_id, card.epic_id
    # AgentRun is not an ORM child of TaskCard; delete its rows explicitly so the result does not
    # depend on the database enforcing ON DELETE CASCADE (SQLite in tests does not).
    await session.execute(delete(AgentRun).where(AgentRun.card_id == card_id).execution_options(synchronize_session=False))
    await session.delete(card)
    await session.commit()
    logger.info("Card %s of project %s deleted by %s", card_id, project_id, user.username)
    await orchestrator.connections.broadcast(project_id, CardDeletedEvent(card_id=card_id, epic_id=epic_id))
    await orchestrator.release_worktree(project_id, "card", card_id)
    # The last active card of an epic may have gone: the epic then finalizes its feature PR (US5).
    await orchestrator.on_card_closed(session, epic_id)
