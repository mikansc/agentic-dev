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
from app.models import (
    AgentRun,
    CardStatus,
    CardType,
    Epic,
    EpicStatus,
    ProjectRepository,
    TaskCard,
    TechDecision,
)
from app.schemas.task_card import TaskCardCreate, TaskCardUpdate
from app.schemas.ws_messages import CardDeletedEvent
from app.services import boards as board_service
from app.services import project_repositories as repository_service
from app.services import projects as project_service
from app.services.epic_archive import ACTIVE_CARD_STATUSES, ensure_active
from app.services.epic_requirements import detect_requirement_ids
from app.services.errors import (
    CardNotEditableError,
    EpicCardAlreadyExistsError,
    EpicStateError,
    IssueRepositoryMismatchError,
    NotFoundError,
    UnknownDecisionError,
    UnknownRequirementError,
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


# ---------- manual links to decisions and PRD requirements (AD-510) ----------

_REF_FIELDS = frozenset({"decision_keys", "requirement_refs"})


def _ensure_epic_accepts_links(epic: Epic) -> None:
    ensure_active(epic)
    if epic.status == EpicStatus.COMPLETED:
        raise EpicStateError("Completed epic does not accept decision or requirement links")


def _ensure_refs_possible(epic: Epic | None, card_type: CardType) -> Epic:
    """The epic that holds the links; a card without an epic or the epic's controller has none to link."""
    if epic is None:
        raise ValidationFailed(
            "Vincular decisões ou requisitos exige um épico",
            errors=[{"loc": ["body", "epic_id"], "msg": "epic_id is required to link decisions or requirements"}],
        )
    if card_type == CardType.EPIC:
        raise ValidationFailed(
            "O card controlador do épico não recebe vínculos",
            errors=[{"loc": ["body", "type"], "msg": "epic cards do not link decisions or requirements"}],
        )
    _ensure_epic_accepts_links(epic)
    return epic


def _merge_refs(requested: list[str], current: list[str]) -> tuple[list[str], list[str]]:
    """(the list to store, the keys added): a key already on the card keeps the form it was stored in, so a
    free citation that an agent wrote is not rewritten, and only the added ones are validated."""
    stored = {item.upper(): item for item in current}
    return [stored.get(item, item) for item in requested], [item for item in requested if item not in stored]


async def _ensure_decisions_exist(session: AsyncSession, epic: Epic, added: list[str]) -> None:
    """Added decision keys must belong to the epic's active decisions, not removed ones (D9, D11)."""
    if not added:
        return
    active = set(
        await session.scalars(
            select(TechDecision.key).where(
                TechDecision.epic_id == epic.id,
                TechDecision.removed_at.is_(None),
                TechDecision.archived_at.is_(None),
            )
        )
    )
    unknown = [key for key in added if key not in active]
    if unknown:
        raise UnknownDecisionError(
            f"Decisão técnica desconhecida neste épico: {', '.join(unknown)}",
            errors=[{"loc": ["body", "decision_keys"], "msg": f"unknown_decision: {', '.join(unknown)}"}],
        )


def _ensure_requirements_exist(epic: Epic, added: list[str]) -> None:
    """Added requirements must be IDs the epic's PRD cites."""
    detected = set(detect_requirement_ids(epic.prd))
    unknown = [ref for ref in added if ref not in detected]
    if unknown:
        raise UnknownRequirementError(
            f"Requisito não encontrado no PRD do épico: {', '.join(unknown)}",
            errors=[{"loc": ["body", "requirement_refs"], "msg": f"unknown_requirement: {', '.join(unknown)}"}],
        )


async def _resolve_refs(
    session: AsyncSession,
    epic: Epic,
    decision_keys: list[str] | None,
    requirement_refs: list[str] | None,
    current_decisions: list[str],
    current_requirements: list[str],
) -> tuple[list[str], list[str]]:
    """The links the card ends with; `None` keeps that list. Validates before anything is assigned."""
    decisions, requirements = list(current_decisions), list(current_requirements)
    if decision_keys is not None:
        decisions, added = _merge_refs(decision_keys, current_decisions)
        await _ensure_decisions_exist(session, epic, added)
    if requirement_refs is not None:
        requirements, added = _merge_refs(requirement_refs, current_requirements)
        _ensure_requirements_exist(epic, added)
    return decisions, requirements


def _log_refs_updated(card: TaskCard, *, isolated: bool) -> None:
    decision_count, requirement_count = len(card.decision_keys or []), len(card.requirement_refs or [])
    logger.info(
        "card_refs_updated card_id=%s isolated=%s decision_count=%s requirement_count=%s",
        card.id,
        isolated,
        decision_count,
        requirement_count,
        extra={
            "event": "card_refs_updated",
            "card_id": str(card.id),
            "isolated": isolated,
            "decision_count": decision_count,
            "requirement_count": requirement_count,
        },
    )


async def _update_refs_only(session: AsyncSession, card: TaskCard, data: TaskCardUpdate) -> TaskCard:
    """A payload with only `decision_keys`/`requirement_refs` edits those two columns in any column and
    status, even with an agent job running: queue, column, status and job stay untouched (D8)."""
    if card.is_archived:
        raise CardNotEditableError("Archived cards cannot be edited")
    if card.epic_id is None:
        raise CardNotEditableError("Only cards linked to an epic have decision and requirement links")
    if card.type == CardType.EPIC:
        raise CardNotEditableError("The epic's controller card has no decision or requirement links")
    epic = await session.get(Epic, card.epic_id)
    assert epic is not None
    _ensure_epic_accepts_links(epic)
    decisions, requirements = await _resolve_refs(
        session,
        epic,
        data.decision_keys,
        data.requirement_refs,
        list(card.decision_keys or []),
        list(card.requirement_refs or []),
    )
    card.decision_keys = decisions
    card.requirement_refs = requirements
    await session.commit()
    await session.refresh(card, ["epic"])
    _log_refs_updated(card, isolated=True)
    await orchestrator.broadcast_card(card)
    return card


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
    decision_keys: list[str] = []
    requirement_refs: list[str] = []
    if data.decision_keys or data.requirement_refs:
        link_epic = _ensure_refs_possible(epic, data.type)
        decision_keys, requirement_refs = await _resolve_refs(
            session, link_epic, data.decision_keys, data.requirement_refs, [], []
        )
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
        decision_keys=decision_keys,
        requirement_refs=requirement_refs,
    )
    session.add(card)
    await _commit_card_change(session)
    if decision_keys or requirement_refs:
        _log_refs_updated(card, isolated=False)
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

    A payload with only `decision_keys` and/or `requirement_refs` edits just those links, in any column and
    status, even while an agent job runs (D8). Mixed with other fields it follows the Backlog rule, and the
    links are validated before anything is assigned. Changing or removing `epic_id` clears the previous
    links before the new ones are validated (D15).
    """
    fields = data.model_fields_set
    if fields <= _REF_FIELDS:
        return await _update_refs_only(session, card, data)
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

    # Another epic (or none) drops the previous links; the ones sent in the same request are all new to it.
    epic_changes = "epic_id" in fields and data.epic_id != card.epic_id
    decisions: list[str] = [] if epic_changes else list(card.decision_keys or [])
    requirements: list[str] = [] if epic_changes else list(card.requirement_refs or [])
    refs_sent = bool(fields & _REF_FIELDS)
    if refs_sent:
        link_epic = _ensure_refs_possible(target_epic if target_epic_id is not None else None, target_type)
        decisions, requirements = await _resolve_refs(
            session, link_epic, data.decision_keys, data.requirement_refs, decisions, requirements
        )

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
    if refs_sent or epic_changes:
        card.decision_keys = decisions
        card.requirement_refs = requirements
    await _commit_card_change(session)
    await session.refresh(card, ["epic"])
    if refs_sent or epic_changes:
        _log_refs_updated(card, isolated=False)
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
