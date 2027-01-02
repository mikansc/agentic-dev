"""Epics: the work of one idea, from the approved PRD to the merge of its feature branch (feature 029)."""

import logging
import uuid
from collections.abc import Iterable

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload, undefer

from app.core.current_user import CurrentUser
from app.models import (
    AgentRun,
    BoardColumn,
    CardStatus,
    CardType,
    DecisionReviewState,
    DiscoverIdea,
    Epic,
    EpicStatus,
    IdeaKind,
    KanbanBoard,
    PipelineScope,
    Project,
    ProjectRepository,
    TaskCard,
    TechDecision,
    TechRound,
    TechRoundKind,
    User,
)
from app.models.mixins import utcnow
from app.schemas.epic import (
    ColumnCount,
    EpicCreate,
    EpicProgress,
    EpicRead,
    EpicSummary,
    EpicUpdate,
    RepositoryCount,
)
from app.schemas.agents import FallbackLogsRead
from app.schemas.task_card import TaskCardRead
from app.schemas.tech_decision import TechDecisionRead, TechRoundRead
from app.services import epic_execution, epic_repositories, epic_technical, project_repositories
from app.services.epic_archive import broadcast_epic, ensure_active, ensure_product_not_in_review
from app.services.epic_requirements import detect_requirement_ids
from app.services.errors import (
    BoardNotFoundError,
    EpicStateError,
    NoAffectedRepositoriesError,
    NotFoundError,
    RoundOpenError,
    TechnicalChangedError,
)

logger = logging.getLogger(__name__)


async def get_epic(session: AsyncSession, epic_id: uuid.UUID, *, with_cards: bool = False) -> Epic:
    options = [selectinload(Epic.cards)] if with_cards else []
    epic = await session.scalar(
        select(Epic).options(*options).where(Epic.id == epic_id).execution_options(populate_existing=True)
    )
    if epic is None:
        raise NotFoundError("Epic not found")
    return epic


def build_epic(
    session: AsyncSession, project_id: uuid.UUID, data: EpicCreate, approved_by: uuid.UUID | None
) -> Epic:
    """A new epic with its PRD approved by `approved_by`, added but neither flushed nor committed, so
    callers can compose it in a larger transaction (discover confirm, feature 019)."""
    epic = Epic(
        id=uuid.uuid4(),
        project_id=project_id,
        title=data.title,
        objective=data.objective,
        prd=data.prd,
        status=EpicStatus.PLANNING,
        prd_approved_at=utcnow(),
        prd_approved_by_id=approved_by,
    )
    session.add(epic)
    return epic


async def build_epic_with_card(
    session: AsyncSession, project_id: uuid.UUID, data: EpicCreate, approved_by: uuid.UUID | None
) -> tuple[Epic, TaskCard]:
    """Creates the epic and its controller `type='epic'` card in the Backlog of the resolved board,
    added to `session` without committing so callers can compose both in one transaction (D1)."""
    from app.services import boards as board_service
    from app.services.orchestrator import orchestrator

    board = await board_service.resolve_board(session, project_id, data.board_id)
    epic = build_epic(session, project_id, data, approved_by)
    epic.target_board_id = board.id
    number = await board_service.allocate_card_numbers(session, board)
    initial = await board_service.initial_column(session, board.id)
    position = await orchestrator._next_position(session, board.id, initial.key)
    card = TaskCard(
        project_id=project_id,
        board=board,
        epic=epic,
        number=number,
        type=CardType.EPIC,
        title=epic.title,
        description=epic.objective,
        column=initial.key,
        position=position,
        status=CardStatus.IDLE,
        agentic_execution=False,
    )
    session.add(card)
    return epic, card


async def create_epic(session: AsyncSession, project_id: uuid.UUID, data: EpicCreate, user: CurrentUser) -> Epic:
    from app.services.orchestrator import orchestrator

    epic, card = await build_epic_with_card(session, project_id, data, user.id)
    await session.commit()
    await broadcast_epic(epic)
    await orchestrator.broadcast_card(card)
    return await get_epic(session, epic.id, with_cards=True)


async def update_epic(session: AsyncSession, epic: Epic, data: EpicUpdate) -> Epic:
    ensure_active(epic)
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    if "prd" in changes and epic.status != EpicStatus.PLANNING:
        raise EpicStateError("O PRD só pode ser editado enquanto o épico está em planejamento")
    for key, value in changes.items():
        setattr(epic, key, value)
    await session.commit()
    await broadcast_epic(epic)
    return await get_epic(session, epic.id, with_cards=True)


async def approve_epic(
    session: AsyncSession, epic: Epic, revision: int, board_id: uuid.UUID, user: CurrentUser
) -> None:
    """The second gate: approves the technical epic at `revision` and starts preparing it (FR-019).

    There must be active decisions, every one approved, and no round open; `board_id` (any board of the
    project) receives the cards. `technical_revision` never goes back, even when a reconfirmed PRD archives
    the technical epic, so the active decisions (not the revision) tell whether it was refined.

    The affected repositories (cited by the active decisions) are prepared; without any, the approval is
    refused with `no_affected_repositories` (epic 1e9a218d, D5, D10).
    """
    ensure_active(epic)
    if epic.status != EpicStatus.PLANNING:
        raise EpicStateError("Só um épico em planejamento pode ser aprovado")
    ensure_product_not_in_review(epic)
    if await session.scalar(
        select(TechRound.id).where(
            TechRound.epic_id == epic.id, TechRound.closed_at.is_(None), TechRound.archived_at.is_(None)
        )
    ):
        raise RoundOpenError("Feche a rodada do refinamento técnico antes de aprovar")
    states = list(
        await session.scalars(
            select(TechDecision.review_state).where(
                TechDecision.epic_id == epic.id,
                TechDecision.removed_at.is_(None),
                TechDecision.archived_at.is_(None),
            )
        )
    )
    if not states:
        raise EpicStateError("Refine o épico técnico antes de aprovar")
    if revision != epic.technical_revision:
        raise TechnicalChangedError("O épico técnico mudou; recarregue")
    if DecisionReviewState.REVIEW in states:
        raise EpicStateError("Há decisões marcadas para revisão")
    board = await session.get(KanbanBoard, board_id)
    if board is None or board.project_id != epic.project_id:
        raise BoardNotFoundError("Quadro não encontrado no projeto")
    affected = await epic_repositories.affected_links(session, epic)
    if not affected:
        raise NoAffectedRepositoriesError(epic_repositories.NO_AFFECTED)
    await _reapprove(session, epic, revision, board.id, user, affected)


async def _reapprove(
    session: AsyncSession,
    epic: Epic,
    revision: int,
    board_id: uuid.UUID | None,
    user: CurrentUser,
    affected: list[ProjectRepository],
) -> None:
    """What an approval does once its checks passed: marks the repositories pending, records the gate (the
    frozen `write_adrs` and, with `board_id` None, the frozen `target_board_id` stay), moves the epic to
    PREPARING and starts the preparation."""
    await epic_repositories.apply_approval(session, epic, affected)
    first_approval = epic.write_adrs is None
    if first_approval:
        project = await session.get(Project, epic.project_id)
        assert project is not None
        epic.write_adrs = project.write_adrs
    epic.approved_at = utcnow()
    epic.approved_by_id = user.id
    epic.approved_revision = revision
    if board_id is not None:
        epic.target_board_id = board_id
    epic.status = EpicStatus.PREPARING
    epic.prepare_error = None
    await session.commit()
    logger.info(
        "epic_approved epic_id=%s project_id=%s write_adrs=%s first_approval=%s",
        epic.id,
        epic.project_id,
        epic.write_adrs,
        first_approval,
        extra={
            "event": "epic_approved",
            "epic_id": str(epic.id),
            "project_id": str(epic.project_id),
            "write_adrs": epic.write_adrs,
            "first_approval": first_approval,
        },
    )
    await on_approved(session, epic, user.id)
    await broadcast_epic(epic)


async def confirm_changes(session: AsyncSession, epic: Epic, revision: int, user: CurrentUser) -> None:
    """Confirms the additive novelties as a re-approval (AD-509, D5): the decisions proposed after the approval
    are accepted at `revision`, the ADRs are updated in the frozen mode and the cards for the changes are left
    on demand ("Gerar cards para as mudanças"); a repository new to the epic is prepared and its cards generated.
    """
    ensure_active(epic)
    if epic.status not in (EpicStatus.EXECUTING, EpicStatus.PREPARE_FAILED):
        raise EpicStateError("Só um épico em execução ou com preparação falha pode confirmar novidades")
    ensure_product_not_in_review(epic)
    epic_execution.ensure_no_job_in_flight(epic)
    if await session.scalar(
        select(TechRound.id).where(
            TechRound.epic_id == epic.id, TechRound.closed_at.is_(None), TechRound.archived_at.is_(None)
        )
    ):
        raise RoundOpenError("Feche a rodada do refinamento técnico antes de confirmar")
    states = list(
        await session.scalars(
            select(TechDecision.review_state).where(
                TechDecision.epic_id == epic.id,
                TechDecision.removed_at.is_(None),
                TechDecision.archived_at.is_(None),
            )
        )
    )
    if DecisionReviewState.REVIEW in states:
        raise EpicStateError("Há decisões marcadas para revisão")
    if revision != epic.technical_revision:
        raise TechnicalChangedError("O épico técnico mudou; recarregue")
    # The same signal that blocks the epic jobs (AD-507): confirming is the way out of it.
    if not epic_execution.pending_confirmation(epic):
        raise EpicStateError("Não há novidades para confirmar")
    affected = await epic_repositories.affected_links(session, epic)
    if not affected:
        raise NoAffectedRepositoriesError(epic_repositories.NO_AFFECTED)
    rows = {row.repository_id: row for row in await epic_repositories.rows_of(session, epic.id)}
    new_repository = any(link.id not in rows or not rows[link.id].has_branch for link in affected)
    await _reapprove(session, epic, revision, None, user, affected)
    logger.info(
        "epic_changes_confirmed epic_id=%s project_id=%s revision=%d new_repository=%s",
        epic.id,
        epic.project_id,
        revision,
        new_repository,
        extra={
            "event": "epic_changes_confirmed",
            "epic_id": str(epic.id),
            "project_id": str(epic.project_id),
            "revision": revision,
            "new_repository": new_repository,
        },
    )


async def on_approved(session: AsyncSession, epic: Epic, requested_by: uuid.UUID | None = None) -> None:
    """What follows an approval: preparing the feature branch, ADRs and cards (US4), on the runners of
    the approver (D1)."""
    await epic_execution.start_preparation(session, epic, requested_by)


async def card_counts(session: AsyncSession, epic_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, tuple[int, int]]:
    """(cards, archived cards) of each epic, in one query."""
    ids = list(epic_ids)
    if not ids:
        return {}
    rows = await session.execute(
        select(TaskCard.epic_id, func.count(), func.count().filter(TaskCard.is_archived.is_(True)))
        .where(TaskCard.epic_id.in_(ids), TaskCard.type != CardType.EPIC)
        .group_by(TaskCard.epic_id)
    )
    return {epic_id: (total, done) for epic_id, total, done in rows.all() if epic_id is not None}


async def summaries(session: AsyncSession, epics: list[Epic]) -> list[EpicSummary]:
    counts = await card_counts(session, (e.id for e in epics))
    prs = await epic_repositories.feature_prs(session, (e.id for e in epics))
    return [
        EpicSummary.model_validate(e).model_copy(
            update={
                "cards_total": counts.get(e.id, (0, 0))[0],
                "cards_done": counts.get(e.id, (0, 0))[1],
                "product_in_review": e.product_review_at is not None,
                "feature_prs": prs.get(e.id, []),
            }
        )
        for e in epics
    ]


async def _login(session: AsyncSession, user_id: uuid.UUID | None) -> str | None:
    if user_id is None:
        return None
    return await session.scalar(select(User.github_login).where(User.id == user_id))


async def decisions_read(session: AsyncSession, epic_id: uuid.UUID) -> list[TechDecisionRead]:
    """The epic's active decisions that were not removed, in order, with their current and previous versions."""
    project_id = await session.scalar(select(Epic.project_id).where(Epic.id == epic_id))
    repo_map = await epic_technical.repositories_by_id(session, project_id) if project_id is not None else {}
    approved_revision = await session.scalar(select(Epic.approved_revision).where(Epic.id == epic_id))
    seq_of = {
        rid: seq
        for rid, seq in (
            await session.execute(
                select(TechRound.id, TechRound.seq).where(TechRound.epic_id == epic_id, TechRound.archived_at.is_(None))
            )
        ).all()
    }
    decisions = (
        await session.scalars(
            select(TechDecision)
            .options(selectinload(TechDecision.versions))
            .where(
                TechDecision.epic_id == epic_id, TechDecision.removed_at.is_(None), TechDecision.archived_at.is_(None)
            )
            .order_by(TechDecision.position)
        )
    ).all()
    out = []
    for decision in decisions:
        by_version = {v.version: v for v in decision.versions}
        previous = by_version.get(decision.current_version - 1)
        out.append(
            TechDecisionRead(
                key=decision.key,
                position=decision.position,
                review_state=decision.review_state,
                review_comment=decision.review_comment,
                changed_in_round_seq=decision.changed_in_round_seq,
                current=epic_technical.version_read(by_version[decision.current_version], repo_map),
                previous=epic_technical.version_read(previous, repo_map) if previous is not None else None,
                versions_count=len(decision.versions),
                # Pending: only an approved epic has something to confirm; its version came after the approval.
                pending=approved_revision is not None
                and seq_of.get(by_version[decision.current_version].round_id, 0) > approved_revision,
            )
        )
    return out


async def removed_decision_keys(session: AsyncSession, epic_id: uuid.UUID) -> list[str]:
    """Keys of the epic's decisions removed in a technical round, in order (history of card links)."""
    return list(
        await session.scalars(
            select(TechDecision.key)
            .where(
                TechDecision.epic_id == epic_id,
                TechDecision.removed_at.is_not(None),
                TechDecision.archived_at.is_(None),
            )
            .order_by(TechDecision.position)
        )
    )


# Filled by to_read from other tables, not read from the Epic row.
_COMPUTED = {
    "decisions",
    "requirement_ids",
    "removed_decision_keys",
    "pending_decision_keys",
    "complement_open",
    "pending_confirmation",
    "open_round",
    "last_round",
    "source_idea_id",
    "technical_conversation_id",
    "prd_approved_by",
    "approved_by",
    "write_adrs",
    "cards",
    "job_state",
    "product_in_review",
    "feature_prs",
    "repositories",
}


async def to_read(session: AsyncSession, epic: Epic) -> EpicRead:
    """The epic with its cards (loaded by get_epic(with_cards=True)), technical epic, counts and approvers."""
    total, done = (await card_counts(session, [epic.id])).get(epic.id, (0, 0))
    open_round = await session.scalar(
        select(TechRound).where(
            TechRound.epic_id == epic.id, TechRound.closed_at.is_(None), TechRound.archived_at.is_(None)
        )
    )
    last_round = await session.scalar(
        select(TechRound)
        .where(TechRound.epic_id == epic.id, TechRound.closed_at.is_not(None), TechRound.archived_at.is_(None))
        .order_by(TechRound.seq.desc())
        .limit(1)
    )
    # Archived technical conversations keep their epic (for the usage): only the active one is linked.
    ideas = dict(
        (
            await session.execute(
                select(DiscoverIdea.kind, DiscoverIdea.id).where(
                    DiscoverIdea.epic_id == epic.id, DiscoverIdea.archived_at.is_(None)
                )
            )
        ).all()
    )
    fields = {name: getattr(epic, name) for name in EpicRead.model_fields if name not in _COMPUTED and hasattr(epic, name)}
    if epic.write_adrs is not None:
        effective_write_adrs = epic.write_adrs
    else:
        effective_write_adrs = bool(
            await session.scalar(select(Project.write_adrs).where(Project.id == epic.project_id))
        )
    return EpicRead.model_validate(
        {
            **fields,
            "write_adrs": effective_write_adrs,
            "cards_total": total,
            "cards_done": done,
            "feature_prs": (await epic_repositories.feature_prs(session, [epic.id])).get(epic.id, []),
            "prd_approved_by": await _login(session, epic.prd_approved_by_id),
            "product_in_review": epic.product_review_at is not None,
            "approved_by": await _login(session, epic.approved_by_id),
            "source_idea_id": ideas.get(IdeaKind.PRODUCT),
            "technical_conversation_id": ideas.get(IdeaKind.TECHNICAL),
            "open_round": TechRoundRead.model_validate(open_round) if open_round is not None else None,
            "last_round": TechRoundRead.model_validate(last_round) if last_round is not None else None,
            "complement_open": open_round is not None and open_round.kind == TechRoundKind.COMPLEMENT,
            "pending_confirmation": epic_execution.pending_confirmation(epic),
            "decisions": await decisions_read(session, epic.id),
            "requirement_ids": detect_requirement_ids(epic.prd),
            "removed_decision_keys": await removed_decision_keys(session, epic.id),
            "pending_decision_keys": await epic_technical.pending_decision_keys(session, epic),
            "cards": [TaskCardRead.model_validate(card) for card in epic.cards],
            # A failed job keeps its action (for "Tentar de novo") but is neither queued nor running.
            "job_state": epic_execution.job_state(epic),
            "repositories": await epic_repositories.read(session, epic),
        }
    )


async def progress(session: AsyncSession, epic: Epic) -> EpicProgress:
    """Total and done (archived) cards, and active cards per column of each board they are on."""
    total, done = (await card_counts(session, [epic.id])).get(epic.id, (0, 0))
    rows = await session.execute(
        select(KanbanBoard.id, KanbanBoard.name, TaskCard.column, BoardColumn.name, BoardColumn.position, func.count())
        .join(KanbanBoard, KanbanBoard.id == TaskCard.board_id)
        .outerjoin(
            BoardColumn,
            (BoardColumn.board_id == TaskCard.board_id)
            & (BoardColumn.key == TaskCard.column)
            & BoardColumn.removed_at.is_(None),
        )
        .where(TaskCard.epic_id == epic.id, TaskCard.type != CardType.EPIC, TaskCard.is_archived.is_(False))
        .group_by(KanbanBoard.id, KanbanBoard.name, TaskCard.column, BoardColumn.name, BoardColumn.position)
        .order_by(KanbanBoard.name, BoardColumn.position)
    )
    by_column = [
        ColumnCount(board_id=board_id, board_name=board_name, column=column, column_name=column_name or column, count=count)
        for board_id, board_name, column, column_name, _, count in rows.all()
    ]
    # Cards per repository (D11), in the project's order of its links.
    per_repository = await epic_repositories.card_counts(session, epic.id)
    links = await project_repositories.all_repositories(session, epic.project_id)
    return EpicProgress(
        total=total,
        done=done,
        by_column=by_column,
        by_repository=[
            RepositoryCount(repository_id=link.id, label=link.label, total=counts[0], done=counts[1])
            for link in links
            if (counts := per_repository.get(link.id)) is not None
        ],
    )


async def latest_card_generation_run(session: AsyncSession, epic: Epic) -> AgentRun | None:
    """The epic's most recent card generation run, or None before the first one (RF-09, D6).

    Only that run: older generations never show in the Tarefas tab. Its usages ride along; the primary
    attempt's logs stay deferred and are read on demand by `card_generation_fallback_logs` (RNF-05)."""
    return await session.scalar(
        select(AgentRun)
        .options(selectinload(AgentRun.usages))
        .where(AgentRun.epic_id == epic.id, AgentRun.scope == PipelineScope.CARD_GENERATION)
        .order_by(AgentRun.created_at.desc(), AgentRun.id.desc())
        .limit(1)
    )


async def card_generation_fallback_logs(session: AsyncSession, epic: Epic, run_id: uuid.UUID) -> FallbackLogsRead:
    """Redacted tail of the failed primary attempt of one of the epic's card generation runs (D6)."""
    run = await session.scalar(
        select(AgentRun)
        .options(undefer(AgentRun.fallback_primary_logs))
        .where(
            AgentRun.id == run_id,
            AgentRun.epic_id == epic.id,
            AgentRun.scope == PipelineScope.CARD_GENERATION,
        )
    )
    if run is None or run.fallback_primary_logs is None:
        raise NotFoundError("Fallback logs not found")
    info = run.fallback_info if isinstance(run.fallback_info, dict) else {}
    return FallbackLogsRead(logs=run.fallback_primary_logs, truncated=bool(info.get("primary_logs_truncated", False)))
