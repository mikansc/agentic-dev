"""Card rules shared by the REST API and, through it, the MCP server (feature 014, research R3).

A card belongs to a project and optionally to one active epic of it, on any of its boards (feature
029); a card without an epic is a standalone card. Column transitions and agent jobs stay in the orchestrator.
"""

import logging
import re
import uuid

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.current_user import CurrentUser
from app.models import AgentRun, CardStatus, CardType, Epic, EpicStatus, ProjectRepository, TaskCard
from app.schemas.task_card import TaskCardCreate, TaskCardUpdate
from app.schemas.ws_messages import CardDeletedEvent
from app.services import boards as board_service
from app.services import project_repositories as repository_service
from app.services import projects as project_service
from app.services.epic_archive import ACTIVE_CARD_STATUSES, ensure_active
from app.services.errors import (
    CardNotEditableError,
    EpicCardAlreadyExistsError,
    EpicStateError,
    IssueRepositoryMismatchError,
    NotFoundError,
    ValidationFailed,
)
from app.services.orchestrator import orchestrator

logger = logging.getLogger(__name__)

# Readable card key, e.g. SPEC-7. Shared by the by-key route, the MCP server and archived search (D3).
CARD_KEY = re.compile(r"^([A-Za-z]{2,10})-([1-9][0-9]*)$")


def parse_card_key(key: str) -> tuple[str, int] | None:
    """`(uppercase prefix, number)` when `key` has the readable card key shape; None otherwise."""
    match = CARD_KEY.match(key.strip())
    if match is None:
        return None
    return match.group(1).upper(), int(match.group(2))


async def ensure_card_active(session: AsyncSession, card: TaskCard) -> None:
    """Cards of archived epics are read-only; standalone cards always pass."""
    if card.epic_id is None:
        return
    epic = await session.get(Epic, card.epic_id)
    assert epic is not None
    ensure_active(epic)

async def ensure_editable(session: AsyncSession, card: TaskCard) -> None:
    """Only cards waiting in the board's initial column, with no agent job running or queued, change (FR-005)."""
    if card.is_archived:
        raise CardNotEditableError("Archived cards cannot be edited or deleted")
    initial = await board_service.initial_column(session, card.board_id)
    if card.column != initial.key:
        raise CardNotEditableError(f"Only cards in {initial.name} can be edited or deleted")
    if card.status in ACTIVE_CARD_STATUSES:
        raise CardNotEditableError("The card has an agent job running or queued")


async def resolve_epic(session: AsyncSession, project_id: uuid.UUID, epic_id: uuid.UUID) -> Epic:
    """The active epic a card is linked to; it must belong to the card's project."""
    epic = await session.get(Epic, epic_id)
    if epic is None or epic.project_id != project_id:
        raise NotFoundError("Epic not found")
    ensure_active(epic)
    return epic


def _ensure_epic_accepts_controller(epic: Epic) -> None:
    if epic.status == EpicStatus.COMPLETED:
        raise EpicStateError("Completed epic cannot be linked to an epic card")


def _ensure_epic_linked_for_epic_type(card_type: CardType, epic_id: uuid.UUID | None) -> None:
    if card_type == CardType.EPIC and epic_id is None:
        raise ValidationFailed(
            "Epic cards must be linked to an epic",
            errors=[{"loc": ["body", "epic_id"], "msg": "epic_id is required when type is epic"}],
        )


async def _ensure_unique_epic_controller(
    session: AsyncSession, epic_id: uuid.UUID, *, exclude_card_id: uuid.UUID | None = None
) -> None:
    query = select(TaskCard.id).where(TaskCard.epic_id == epic_id, TaskCard.type == CardType.EPIC)
    if exclude_card_id is not None:
        query = query.where(TaskCard.id != exclude_card_id)
    if await session.scalar(query.limit(1)) is not None:
        raise EpicCardAlreadyExistsError("Epic already has an epic controller card")


def _is_epic_controller_conflict(exc: IntegrityError) -> bool:
    msg = str(exc.orig or exc)
    return "uq_task_cards_epic_controller" in msg or "task_cards.epic_id" in msg


async def _commit_card_change(session: AsyncSession) -> None:
    try:
        await session.commit()
    except IntegrityError as exc:
        if _is_epic_controller_conflict(exc):
            await session.rollback()
            raise EpicCardAlreadyExistsError("Epic already has an epic controller card") from exc
        raise


async def _target_repository(
    session: AsyncSession, card: TaskCard, target_type: CardType, data: TaskCardUpdate
) -> tuple[bool, ProjectRepository | None]:
    """Whether the edited card's repository changes, and the one it ends with (D7, D8).

    Becoming the epic's controller clears it; `repository_id` picks another active link (the Backlog rule
    already applied); leaving `epic` resolves one like a new card does, in any column, or fails with 422."""
    if target_type == CardType.EPIC:
        return card.repository_id is not None, None
    if "repository_id" in data.model_fields_set:
        assert data.repository_id is not None  # the schema refuses `repository_id: null`
        if data.repository_id == card.repository_id:
            return False, None
        return True, await repository_service.resolve_card_repository(
            session, card.project_id, card.board, data.repository_id
        )
    if card.repository_id is None:
        return True, await repository_service.resolve_card_repository(session, card.project_id, card.board)
    return False, None


def _ensure_issue_in_repository(issue_repository: str | None, repository: ProjectRepository | None) -> None:
    """An issue given by URL must live in the card's repository; numbers always resolve in it (D7)."""
    if issue_repository is None or repository is None:
        return
    if issue_repository != repository.repo_slug.lower():
        raise IssueRepositoryMismatchError(
            f"A issue informada é do repositório '{issue_repository}', mas o card é do repositório "
            f"'{repository.label}'. Informe uma issue de '{repository.repo_slug}'.",
            errors=[{"loc": ["body", "github_issue_number"], "msg": "issue_repository_mismatch"}],
        )


def _ensure_issue_follows_repository(card: TaskCard, data: TaskCardUpdate) -> None:
    """Moving a card with an issue to another repository needs the issue decided in the same request:
    `github_issue_number` null or an issue of the new repository (D7)."""
    if card.github_issue_number is None or "github_issue_number" in data.model_fields_set:
        return
    raise ValidationFailed(
        "O card tem uma issue vinculada ao repositório atual. Ao trocar de repositório, informe a issue do "
        "novo repositório ou remova o vínculo (github_issue_number nulo).",
        errors=[{"loc": ["body", "github_issue_number"], "msg": "required when repository_id changes"}],
    )


async def create_card(session: AsyncSession, project_id: uuid.UUID, data: TaskCardCreate) -> TaskCard:
    """New card at the end of the board's Backlog (the default board when none is given), standalone
    or linked to `data.epic_id`."""
    await project_service.get_project(session, project_id)
    board = await board_service.resolve_board(session, project_id, data.board_id)
    epic = await resolve_epic(session, project_id, data.epic_id) if data.epic_id is not None else None
    _ensure_epic_linked_for_epic_type(data.type, epic.id if epic is not None else None)
    if data.type == CardType.EPIC and epic is not None:
        _ensure_epic_accepts_controller(epic)
        await _ensure_unique_epic_controller(session, epic.id)
    # The epic's controller never targets a repository (D8); any other card resolves one (D7).
    repository = (
        None
        if data.type == CardType.EPIC
        else await repository_service.resolve_card_repository(session, project_id, board, data.repository_id)
    )
    _ensure_issue_in_repository(data.github_issue_repository, repository)
    issue_number = data.github_issue_number
    assert issue_number is None or isinstance(issue_number, int)
    initial = await board_service.initial_column(session, board.id)
    card = TaskCard(
        project_id=project_id,
        board=board,
        number=await board_service.allocate_card_numbers(session, board),
        epic=epic,
        type=data.type,
        title=data.title,
        description=data.description,
        column=initial.key,
        position=await orchestrator._next_position(session, board.id, initial.key),
        agentic_execution=False if data.type == CardType.EPIC else data.agentic_execution,
        github_issue_number=issue_number,
        repository_id=repository.id if repository is not None else None,
        repository_link=repository,
    )
    session.add(card)
    await _commit_card_change(session)
    await orchestrator.trigger_column(session, card)
    return card


async def update_card(session: AsyncSession, card: TaskCard, data: TaskCardUpdate) -> TaskCard:
    """Applies the fields sent; the card keeps its column, position and board.

    A payload with only `type` changes the type in any column and status, including a running job,
    and on an archived card (D2) — except when transitioning to `epic`, which is rejected on archived
    cards and cards with active/queued jobs (ADR fefb9785-D2); a card that is not archived stays
    read-only while its epic is archived. Any other payload stays restricted to an idle Backlog card
    of an active epic; a payload mixing `type` with another field follows that rule and applies
    nothing when refused.
    """
    fields = data.model_fields_set
    type_only = fields == {"type"}
    # An archived card may change its type (except to `epic`); a card that is not archived remains
    # read-only while its epic is archived.
    if not type_only or not card.is_archived:
        await ensure_card_active(session, card)
    if not type_only:
        await ensure_editable(session, card)
    elif data.type == CardType.EPIC:
        if card.is_archived:
            raise CardNotEditableError("Archived cards cannot be changed to epic")
        if card.status in (*ACTIVE_CARD_STATUSES, CardStatus.WAITING_CLONE):
            raise CardNotEditableError("The card has an agent job running or queued")

    target_epic: Epic | None = None
    if "epic_id" in fields and data.epic_id is not None:
        target_epic = await resolve_epic(session, card.project_id, data.epic_id)
    elif "epic_id" not in fields and card.epic_id is not None:
        target_epic = await session.get(Epic, card.epic_id)

    target_type = data.type if "type" in fields and data.type is not None else card.type
    target_epic_id = data.epic_id if "epic_id" in fields else card.epic_id
    _ensure_epic_linked_for_epic_type(target_type, target_epic_id)
    if target_type == CardType.EPIC and target_epic_id is not None:
        if target_epic is not None and (target_type != card.type or target_epic_id != card.epic_id):
            _ensure_epic_accepts_controller(target_epic)
        await _ensure_unique_epic_controller(session, target_epic_id, exclude_card_id=card.id)

    repository_changes, repository = await _target_repository(session, card, target_type, data)
    if repository_changes and card.repository_id is not None and repository is not None:
        _ensure_issue_follows_repository(card, data)
    if "github_issue_number" in fields and data.github_issue_repository is not None:
        current = card.repository or (
            await session.get(ProjectRepository, card.repository_id) if card.repository_id is not None else None
        )
        _ensure_issue_in_repository(data.github_issue_repository, repository if repository_changes else current)

    if repository_changes:
        # Both the key and the relationship: the card read shows the new label before any reload.
        card.repository_id = repository.id if repository is not None else None
        card.repository_link = repository
    if "type" in fields:
        assert data.type is not None  # the schema refuses `type: null`
        card.type = data.type
        if data.type == CardType.EPIC:
            card.agentic_execution = False
    if "title" in fields and data.title is not None:
        card.title = data.title
    if "description" in fields and data.description is not None:
        card.description = data.description
    if "epic_id" in fields:
        # Set the key, not the relationship: removing the card from Epic.cards would delete it
        # as an orphan.
        card.epic_id = data.epic_id
    if "github_issue_number" in fields:
        assert data.github_issue_number is None or isinstance(data.github_issue_number, int)
        card.github_issue_number = data.github_issue_number
    await _commit_card_change(session)
    await session.refresh(card, ["epic"])
    await orchestrator.broadcast_card(card)
    return card


async def delete_card(session: AsyncSession, card: TaskCard, user: CurrentUser) -> None:
    """Permanent: the card, its agent runs and its logs (FR-006)."""
    await ensure_card_active(session, card)
    await ensure_editable(session, card)
    card_id, project_id, epic_id = card.id, card.project_id, card.epic_id
    # AgentRun is not an ORM child of TaskCard; delete its rows explicitly so the result does not
    # depend on the database enforcing ON DELETE CASCADE (SQLite in tests does not).
    await session.execute(delete(AgentRun).where(AgentRun.card_id == card_id).execution_options(synchronize_session=False))
    await session.delete(card)
    await session.commit()
    logger.info("Card %s of project %s deleted by %s", card_id, project_id, user.username)
    await orchestrator.connections.broadcast(project_id, CardDeletedEvent(card_id=card_id, epic_id=epic_id))
    await orchestrator.release_worktree(project_id, "card", card_id)
