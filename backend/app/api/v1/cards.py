import uuid

from fastapi import APIRouter, status
from sqlalchemy import select

from app.api.deps import SessionDep
from app.models import AgentRun, AgentRunLog, Delivery, KanbanColumn, TaskCard
from app.schemas.agents import AgentRunRead
from app.schemas.task_card import AgentRunLogRead, CardMove, TaskCardCreate, TaskCardRead
from app.services import agents as agent_service
from app.services import deliveries as delivery_service
from app.services.delivery_archive import ensure_active
from app.services import projects as project_service
from app.services.errors import ConflictError
from app.services.orchestrator import get_card, orchestrator

router = APIRouter(tags=["cards"])


@router.get("/projects/{project_id}/board", response_model=list[TaskCardRead])
async def get_board(project_id: uuid.UUID, session: SessionDep, delivery_id: uuid.UUID | None = None) -> list[TaskCard]:
    """Active (non-archived) cards of active deliveries of the project, optionally filtered by delivery."""
    await project_service.get_project(session, project_id)
    query = (
        select(TaskCard)
        .join(Delivery, Delivery.id == TaskCard.delivery_id)
        .where(TaskCard.project_id == project_id, TaskCard.is_archived.is_(False), Delivery.archived_at.is_(None))
    )
    if delivery_id is not None:
        query = query.where(TaskCard.delivery_id == delivery_id)
    return list((await session.scalars(query.order_by(TaskCard.column, TaskCard.position))).all())


@router.get("/deliveries/{delivery_id}/cards", response_model=list[TaskCardRead])
async def list_delivery_cards(
    delivery_id: uuid.UUID, session: SessionDep, include_archived: bool = True
) -> list[TaskCard]:
    await delivery_service.get_delivery(session, delivery_id)
    query = select(TaskCard).where(TaskCard.delivery_id == delivery_id)
    if not include_archived:
        query = query.where(TaskCard.is_archived.is_(False))
    return list((await session.scalars(query.order_by(TaskCard.created_at, TaskCard.position))).all())


@router.post("/deliveries/{delivery_id}/cards", response_model=TaskCardRead, status_code=status.HTTP_201_CREATED)
async def create_card(delivery_id: uuid.UUID, data: TaskCardCreate, session: SessionDep) -> TaskCard:
    delivery = await delivery_service.get_delivery(session, delivery_id)
    ensure_active(delivery)
    card = TaskCard(
        project_id=delivery.project_id,
        delivery_id=delivery.id,
        title=data.title,
        description=data.description,
        column=KanbanColumn.BACKLOG,
        position=await orchestrator._next_position(session, delivery.id, KanbanColumn.BACKLOG),
    )
    session.add(card)
    await session.commit()
    await orchestrator.trigger_column(session, card)
    return card


async def _get_card_of_active_delivery(session: SessionDep, card_id: uuid.UUID) -> TaskCard:
    card = await get_card(session, card_id)
    delivery = await session.get(Delivery, card.delivery_id)
    assert delivery is not None
    ensure_active(delivery)
    return card


@router.get("/cards/{card_id}", response_model=TaskCardRead)
async def read_card(card_id: uuid.UUID, session: SessionDep) -> TaskCard:
    return await get_card(session, card_id)


@router.get("/cards/{card_id}/logs", response_model=list[AgentRunLogRead])
async def read_card_logs(
    card_id: uuid.UUID, session: SessionDep, job_id: uuid.UUID | None = None, limit: int = 2000
) -> list[AgentRunLog]:
    await get_card(session, card_id)
    query = select(AgentRunLog).where(AgentRunLog.card_id == card_id)
    if job_id is not None:
        query = query.where(AgentRunLog.job_id == job_id)
    rows = await session.scalars(query.order_by(AgentRunLog.created_at.desc(), AgentRunLog.seq.desc()).limit(limit))
    return list(reversed(rows.all()))


@router.get("/cards/{card_id}/runs", response_model=list[AgentRunRead])
async def read_card_runs(card_id: uuid.UUID, session: SessionDep) -> list[AgentRun]:
    """Response, skills and warnings of every agent step run for this card."""
    await get_card(session, card_id)
    return await agent_service.list_runs(session, AgentRun.card_id == card_id)


@router.post("/cards/{card_id}/move", response_model=TaskCardRead)
async def move_card(card_id: uuid.UUID, data: CardMove, session: SessionDep) -> TaskCard:
    card = await _get_card_of_active_delivery(session, card_id)
    return await orchestrator.move_card(session, card, data.column, position=data.position, force=data.force)


@router.post("/cards/{card_id}/retry", response_model=TaskCardRead)
async def retry_card(card_id: uuid.UUID, session: SessionDep) -> TaskCard:
    return await orchestrator.retry_card(session, await _get_card_of_active_delivery(session, card_id))


@router.post("/cards/{card_id}/cancel", response_model=TaskCardRead)
async def cancel_card(card_id: uuid.UUID, session: SessionDep) -> TaskCard:
    return await orchestrator.cancel_card(session, await _get_card_of_active_delivery(session, card_id))


@router.post("/cards/{card_id}/archive", response_model=TaskCardRead)
async def archive_card(card_id: uuid.UUID, session: SessionDep) -> TaskCard:
    """Manual deploy confirmation for cards in Production."""
    card = await _get_card_of_active_delivery(session, card_id)
    if card.column != KanbanColumn.PRODUCTION:
        raise ConflictError("Only cards in Production can be archived")
    return await orchestrator.archive_card(session, card)
