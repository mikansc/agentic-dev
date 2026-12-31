"""The technical epic: a technical conversation with rounds that produce versioned decisions (feature 029, R3, R4).

The conversation is a `technical` discover idea, so messages, answers, cancelling and the runner side are the
Discover's. This module adds what is specific: starting it with its first round, closing a round with a
`tech_close` turn and applying the agent's `decisions` envelope to the epic.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import (
    TECHNICAL_TARGET,
    DecisionReviewState,
    DiscoverAuthor,
    DiscoverIdea,
    DiscoverMessageKind,
    DiscoverTurn,
    DiscoverTurnKind,
    Epic,
    EpicStatus,
    IdeaKind,
    IdeaStatus,
    PipelineScope,
    PipelineStep,
    ProjectRepository,
    TechDecision,
    TechDecisionVersion,
    TechRound,
    TechRoundKind,
)
from app.models.discover import IDEA_TITLE_MAX
from app.models.mixins import utcnow
from app.schemas.tech_decision import (
    COMPLEMENT_OBJECTIVE_MAX,
    DecisionRepositoryRead,
    ReviewItem,
    TechDecisionVersionRead,
)
from app.services import default_agents
from app.services import discover as discover_service
from app.services import project_repositories
from app.services import projects as project_service
from app.services.discover_defaults import complement_start_message, tech_start_message
from app.services.discover_envelope import DecisionsEnvelope, EnvelopeDecision
from app.services.epic_archive import ensure_active, ensure_product_not_in_review
from app.services.epic_execution import COMMENT_ADRS, ensure_no_job_in_flight
from app.services.errors import (
    DiscoverAgentMissingError,
    EpicStateError,
    MessageNotRestartableError,
    NotFoundError,
    RoundNotOpenError,
    RoundOpenError,
    TechnicalChangedError,
    TechnicalStartedError,
    TurnInProgressError,
    ValidationFailed,
)

logger = logging.getLogger(__name__)

MISSING_SUMMARY = "Resposta de fechamento sem o resumo arquitetural"
NO_DECISIONS = "Resposta de fechamento sem decisões"


# ---------- loading ----------


# Archived rows (a reconfirmed PRD or a restart, recomeçar conversas D8) are history: every read of the
# technical epic below only sees the active ones.


async def open_round(session: AsyncSession, epic_id: uuid.UUID) -> TechRound | None:
    return await session.scalar(
        select(TechRound).where(
            TechRound.epic_id == epic_id, TechRound.closed_at.is_(None), TechRound.archived_at.is_(None)
        )
    )


async def conversation(session: AsyncSession, epic_id: uuid.UUID) -> DiscoverIdea | None:
    """The active technical conversation; none means the technical epic has not started."""
    return await session.scalar(
        select(DiscoverIdea).where(
            DiscoverIdea.epic_id == epic_id,
            DiscoverIdea.kind == IdeaKind.TECHNICAL,
            DiscoverIdea.archived_at.is_(None),
        )
    )


async def _epic_of(session: AsyncSession, idea: DiscoverIdea) -> Epic:
    epic = await session.get(Epic, idea.epic_id) if idea.epic_id is not None else None
    if epic is None:
        raise NotFoundError("Epic not found")
    return epic


async def check_round_open(session: AsyncSession, idea: DiscoverIdea) -> None:
    """A technical conversation takes messages only while its active epic has a round open.

    An archived conversation is read-only history, aligned with `is_conversation_editable`: archiving keeps
    `status == REFINING`, so without this guard a retry or a new message would start a turn on it.
    """
    if idea.archived_at is not None:
        raise RoundNotOpenError("A conversa do refinamento técnico foi arquivada")
    epic = await _epic_of(session, idea)
    ensure_active(epic)
    ensure_product_not_in_review(epic)
    if await open_round(session, epic.id) is None:
        raise RoundNotOpenError("Nenhuma rodada do refinamento técnico está aberta")


async def is_conversation_editable(session: AsyncSession, idea: DiscoverIdea) -> bool:
    """Read-only check of whether a technical conversation can accept turns without raising HTTP errors."""
    if idea.archived_at is not None or idea.epic_id is None:
        return False
    epic = await session.get(Epic, idea.epic_id)
    if epic is None or epic.archived_at is not None or epic.product_review_at is not None:
        return False
    return await open_round(session, epic.id) is not None


async def ensure_technical_step(session: AsyncSession, project_id: uuid.UUID) -> PipelineStep:
    """The project's technical step; without one, the stage default is linked (feature 030, FR-003).

    Commits when it links the default.
    """
    steps = await project_service.get_steps(session, project_id, PipelineScope.TECHNICAL, TECHNICAL_TARGET)
    if steps:
        return steps[0]
    if await default_agents.ensure_stage_default(session, project_id, PipelineScope.TECHNICAL) is None:
        raise DiscoverAgentMissingError(
            'Nenhum agente compatível para o refinamento técnico: renomeie ou ajuste o agente "Arquiteto técnico"'
        )
    await session.commit()
    steps = await project_service.get_steps(session, project_id, PipelineScope.TECHNICAL, TECHNICAL_TARGET)
    return steps[0]


async def repositories_by_id(session: AsyncSession, project_id: uuid.UUID) -> dict[uuid.UUID, DecisionRepositoryRead]:
    """Every repository link of the project (active or unlinked) mapped by ID for version hydration."""
    links = await project_repositories.all_repositories(session, project_id)
    return {
        link.id: DecisionRepositoryRead(id=link.id, label=link.label, unlinked=link.unlinked_at is not None)
        for link in links
    }


def version_read(
    version: TechDecisionVersion, repo_map: dict[uuid.UUID, DecisionRepositoryRead]
) -> TechDecisionVersionRead:
    """Hydrates a TechDecisionVersionRead with the resolved repository badges for the version's repository_ids."""
    repos: list[DecisionRepositoryRead] = []
    for raw_id in version.repository_ids or []:
        try:
            repo_uuid = uuid.UUID(str(raw_id))
        except ValueError:
            continue
        info = repo_map.get(repo_uuid)
        if info is not None:
            repos.append(info)
    return TechDecisionVersionRead.model_validate(version).model_copy(update={"repositories": repos})


def _resolve_decision_repositories(
    refs: list[str] | None,
    active: list[ProjectRepository],
    folders: dict[uuid.UUID, str],
) -> tuple[list[str], str | None]:
    """Resolves `decisions[].repositories` against active links (D11, D12).

    Omitted (`None`) in a single-repo project selects the sole active link; in a multi-repo project, omitted or
    empty `[]` means a project-level conceptual decision. Precedence: alias -> repo_slug -> folder (case-insensitive).
    """
    if refs is None:
        return ([str(active[0].id)], None) if len(active) == 1 else ([], None)
    if not refs:
        return [], None
    resolved: list[str] = []
    seen: set[uuid.UUID] = set()
    for raw in refs:
        token = raw.strip()
        if not token:
            continue
        link = project_repositories.resolve_repository_ref(token, active, folders)
        if link is None:
            return [], f"Resposta de fechamento cita repositório desconhecido: {token}"
        if link.id not in seen:
            seen.add(link.id)
            resolved.append(str(link.id))
    return resolved, None


async def _resolve_all_repositories(
    session: AsyncSession, project_id: uuid.UUID, decisions: list[EnvelopeDecision]
) -> tuple[list[list[str]], str | None]:
    active = await project_repositories.active_repositories(session, project_id)
    folders = project_repositories.workspace_folders(active)
    resolved_all: list[list[str]] = []
    for data in decisions:
        repo_ids, error = _resolve_decision_repositories(data.repositories, active, folders)
        if error is not None:
            return [], error
        resolved_all.append(repo_ids)
    return resolved_all, None


async def turn_context(session: AsyncSession, idea: DiscoverIdea) -> dict[str, object]:
    """DISCOVER_DISPATCH.context of a technical turn: the epic's PRD, summary, repositories, current decisions and
    the open round's review scope (contracts/runner-protocol.md)."""
    epic = await _epic_of(session, idea)
    active = await project_repositories.active_repositories(session, epic.project_id)
    folders = project_repositories.workspace_folders(active)
    repo_map = await repositories_by_id(session, epic.project_id)
    round_ = await open_round(session, epic.id)
    seq_of = await _round_seqs(session, epic.id)
    decisions = [
        {
            "key": d.key,
            # Approved: the epic was approved at a revision that already held this version of the decision.
            "approved": _is_approved(epic, d, seq_of),
            **version_read(_current_version(d), repo_map).model_dump(
                mode="json", exclude={"round_id", "created_at"}
            ),
        }
        for d in await _current_decisions(session, epic.id)
    ]
    repositories = [
        {
            "label": link.label,
            "slug": link.repo_slug,
            "folder": folders[link.id],
            "base_branch": link.default_branch,
        }
        for link in active
    ]
    context: dict[str, object] = {
        "prd": epic.prd,
        "technical_summary": epic.technical_summary,
        "repositories": repositories,
        "decisions": decisions,
    }
    if round_ is not None and round_.scope:
        context["review_scope"] = list(round_.scope)
    if round_ is not None:
        context["round_kind"] = round_.kind.value
        context["objective"] = round_.objective
    return context


async def _round_seqs(session: AsyncSession, epic_id: uuid.UUID) -> dict[uuid.UUID, int]:
    """round id -> seq of the epic's active rounds."""
    return {
        rid: seq
        for rid, seq in (
            await session.execute(
                select(TechRound.id, TechRound.seq).where(TechRound.epic_id == epic_id, TechRound.archived_at.is_(None))
            )
        ).all()
    }


async def pending_decision_keys(session: AsyncSession, epic: Epic) -> list[str]:
    """Keys of the active decisions whose current version came after the approval (AD-509): approved in the
    list but not by the epic's approval, in order. Empty while the epic has no approval."""
    if epic.approved_revision is None:
        return []
    seq_of = await _round_seqs(session, epic.id)
    return [
        d.key
        for d in await _current_decisions(session, epic.id)
        if d.review_state == DecisionReviewState.APPROVED and not _is_approved(epic, d, seq_of)
    ]


def _is_approved(epic: Epic, decision: TechDecision, seq_of: dict[uuid.UUID, int]) -> bool:
    if epic.approved_revision is None or decision.review_state != DecisionReviewState.APPROVED:
        return False
    return seq_of.get(_current_version(decision).round_id, epic.approved_revision + 1) <= epic.approved_revision


async def _current_decisions(session: AsyncSession, epic_id: uuid.UUID) -> list[TechDecision]:
    return list(
        (
            await session.scalars(
                select(TechDecision)
                .options(selectinload(TechDecision.versions))
                .where(
                    TechDecision.epic_id == epic_id,
                    TechDecision.removed_at.is_(None),
                    TechDecision.archived_at.is_(None),
                )
                .order_by(TechDecision.position)
            )
        ).all()
    )


def _current_version(decision: TechDecision) -> TechDecisionVersion:
    return next(v for v in decision.versions if v.version == decision.current_version)


async def versions(session: AsyncSession, epic: Epic, key: str) -> list[TechDecisionVersion]:
    """Every version of one decision of the epic, oldest first (removed decisions included)."""
    decision = await session.scalar(
        select(TechDecision)
        .options(selectinload(TechDecision.versions))
        .where(TechDecision.epic_id == epic.id, TechDecision.key == key.upper(), TechDecision.archived_at.is_(None))
    )
    if decision is None:
        raise NotFoundError("Decisão não encontrada")
    return list(decision.versions)


# ---------- operations (contracts/rest-api.md) ----------


async def start_technical(session: AsyncSession, epic: Epic, user_id: uuid.UUID | None) -> None:
    """Creates the technical conversation and its initial round, and dispatches the first turn.

    Like a new idea, the turn preconditions (agent, runner) are checked first, so nothing is left
    without its first turn.
    """
    ensure_active(epic)
    if epic.status != EpicStatus.PLANNING:
        raise EpicStateError("O refinamento técnico começa enquanto o épico está em planejamento")
    ensure_product_not_in_review(epic)
    if await conversation(session, epic.id) is not None:
        raise TechnicalStartedError("O épico já tem um refinamento técnico")
    await ensure_technical_step(session, epic.project_id)
    step = await discover_service.check_discover_ready(
        session, epic.project_id, IdeaKind.TECHNICAL, requested_by=user_id
    )
    text = tech_start_message(epic.title, epic.objective)
    idea = DiscoverIdea(
        project_id=epic.project_id,
        kind=IdeaKind.TECHNICAL,
        epic_id=epic.id,
        title=epic.title[:IDEA_TITLE_MAX],
        initial_text=text,
        status=IdeaStatus.REFINING,
        created_by_id=user_id,
    )
    session.add(idea)
    # Round seq n closes as revision n (epic_execution._changed_since); after an archived technical epic
    # the revision keeps growing, so the new initial round follows it instead of starting at 1.
    session.add(
        TechRound(
            epic_id=epic.id,
            kind=TechRoundKind.INITIAL,
            seq=epic.technical_revision + 1,
            scope=[],
            started_by_id=user_id,
        )
    )
    await session.flush()
    message = await discover_service.add_message(
        session, idea, author=DiscoverAuthor.SYSTEM, kind=DiscoverMessageKind.TEXT, body=text
    )
    turn = await discover_service.start_turn(session, idea, DiscoverTurnKind.CHAT, message, step, user_id)
    await session.commit()
    await discover_service.orchestrator().dispatch_discover_turn(session, idea, turn)


async def close_round(session: AsyncSession, epic: Epic, user_id: uuid.UUID | None = None) -> None:
    """Asks the technical agent for the summary and decisions of the open round (a `tech_close` turn)."""
    ensure_active(epic)
    ensure_product_not_in_review(epic)
    idea = await conversation(session, epic.id)
    if idea is None:
        raise RoundNotOpenError("O refinamento técnico ainda não começou")
    idea = await discover_service.lock_idea(session, idea.id)
    step = await discover_service.check_can_start_turn(session, idea, requested_by=user_id)
    status = await discover_service.add_message(
        session,
        idea,
        author=DiscoverAuthor.SYSTEM,
        kind=DiscoverMessageKind.PRD_STATUS,
        body=discover_service.TECH_STATUS_TEXT["generating"],
        payload={"status": "generating"},
    )
    turn = await discover_service.start_turn(session, idea, DiscoverTurnKind.TECH_CLOSE, status, step, user_id)
    await session.commit()
    await discover_service.orchestrator().dispatch_discover_turn(session, idea, turn)


async def archive_technical(session: AsyncSession, epic: Epic) -> None:
    """Archives the technical epic (a reconfirmed PRD, recomeçar conversas D7/D8): the conversation, its
    rounds, decisions and versions get `archived_at` and the epic is back to 'técnico não iniciado'.

    Nothing is deleted: the rows stay for the history, and the conversation keeps its epic, so its turns'
    usage still counts for it (D10). An open round is closed too, since at most one round per epic is open
    (archived or not). The summary moves to the last closed round. Refused while the agent is answering;
    `technical_revision` is kept. Does not commit: the caller's transaction archives it all or nothing.
    """
    idea = await conversation(session, epic.id)
    if idea is not None and idea.active_turn_id is not None:
        raise TurnInProgressError("O agente do refinamento técnico ainda está respondendo")
    now = utcnow()
    last_round = await session.scalar(
        select(TechRound)
        .where(TechRound.epic_id == epic.id, TechRound.closed_at.is_not(None), TechRound.archived_at.is_(None))
        .order_by(TechRound.seq.desc())
        .limit(1)
    )
    if last_round is not None and last_round.summary_snapshot is None:
        last_round.summary_snapshot = epic.technical_summary
    epic.technical_summary = None
    if idea is not None:
        idea.archived_at = now
        idea.touch()
    active_decisions = select(TechDecision.id).where(TechDecision.epic_id == epic.id, TechDecision.archived_at.is_(None))
    await session.execute(
        update(TechDecisionVersion)
        .where(TechDecisionVersion.decision_id.in_(active_decisions), TechDecisionVersion.archived_at.is_(None))
        .values(archived_at=now)
        .execution_options(synchronize_session=False)
    )
    await session.execute(
        update(TechDecision)
        .where(TechDecision.epic_id == epic.id, TechDecision.archived_at.is_(None))
        .values(archived_at=now)
        .execution_options(synchronize_session=False)
    )
    await session.execute(
        update(TechRound)
        .where(TechRound.epic_id == epic.id, TechRound.archived_at.is_(None), TechRound.closed_at.is_(None))
        .values(closed_at=now)
        .execution_options(synchronize_session=False)
    )
    await session.execute(
        update(TechRound)
        .where(TechRound.epic_id == epic.id, TechRound.archived_at.is_(None))
        .values(archived_at=now)
        .execution_options(synchronize_session=False)
    )
    await session.flush()


# Statuses an epic can be sent back to review from: a technical change after approval undoes it (FR-020).
REVIEWABLE = (EpicStatus.PLANNING, EpicStatus.EXECUTING, EpicStatus.PREPARE_FAILED)


def review_scope_text(items: list[dict[str, Any]], *, focused: bool = False) -> str:
    """The REVIEW_SCOPE message: what the agent receives as the review round's first message. A focused one
    (AD-509) adjusts decisions proposed after the approval, which stays in place."""
    title = "Ajuste focado" if focused else "Rodada de revisão"
    lines = [f"{title}: {', '.join(item['key'] for item in items)}", ""]
    for item in items:
        comment = (item.get("comment") or "").strip()
        lines.append(f"- {item['key']}: {comment}" if comment else f"- {item['key']}")
    if focused:
        lines += [
            "",
            "Essas decisões foram propostas depois da aprovação e ainda aguardam confirmação. Ajuste só elas com "
            "o usuário; as decisões já aprovadas não são revisadas nesta rodada. Ao fechar, devolva apenas as "
            "decisões que mudarem.",
        ]
        return "\n".join(lines)
    lines += [
        "",
        "Revise só essas decisões com o usuário. Ao fechar a rodada, devolva apenas as decisões que mudarem; "
        "altere outras só se forem impactadas.",
    ]
    return "\n".join(lines)


async def _next_seq(session: AsyncSession, epic_id: uuid.UUID) -> int:
    """max(active seq) + 1: the seq of the next round."""
    return (
        await session.scalar(
            select(func.max(TechRound.seq)).where(TechRound.epic_id == epic_id, TechRound.archived_at.is_(None))
        )
        or 0
    ) + 1


async def start_complement(
    session: AsyncSession, epic: Epic, objective: str, user_id: uuid.UUID | None
) -> TechRound:
    """Opens a complement round with a mandatory objective and dispatches its first turn (AD-506).

    Additive: approved decisions and the epic's approval and status are left untouched.
    """
    objective = objective.strip()
    if not objective or len(objective) > COMPLEMENT_OBJECTIVE_MAX:
        raise ValidationFailed(
            "Informe o objetivo da rodada (até 2000 caracteres)",
            errors=[{"loc": ["body", "objective"], "msg": "objective must have 1 to 2000 characters"}],
        )
    ensure_active(epic)
    if epic.status not in REVIEWABLE:
        raise EpicStateError("O épico não aceita rodada complementar neste estado")
    ensure_product_not_in_review(epic)
    ensure_no_job_in_flight(epic)
    idea = await conversation(session, epic.id)
    if idea is None:
        raise RoundNotOpenError("O refinamento técnico ainda não começou")
    if await open_round(session, epic.id) is not None:
        raise RoundOpenError("Uma rodada do refinamento técnico já está aberta")
    idea = await discover_service.lock_idea(session, idea.id)
    if idea.active_turn_id is not None:
        raise TurnInProgressError("O agente ainda está respondendo")
    if not await _current_decisions(session, epic.id):
        raise EpicStateError("O épico não tem decisões ativas para complementar")
    step = await discover_service.check_discover_ready(
        session, epic.project_id, IdeaKind.TECHNICAL, requested_by=user_id
    )
    seq = await _next_seq(session, epic.id)
    round_ = TechRound(
        epic_id=epic.id,
        kind=TechRoundKind.COMPLEMENT,
        seq=seq,
        scope=[],
        objective=objective,
        started_by_id=user_id,
    )
    session.add(round_)
    await session.flush()
    message = await discover_service.add_message(
        session,
        idea,
        author=DiscoverAuthor.SYSTEM,
        kind=DiscoverMessageKind.TEXT,
        body=complement_start_message(objective),
        payload={"round_seq": seq, "round_kind": TechRoundKind.COMPLEMENT.value},
    )
    turn = await discover_service.start_turn(session, idea, DiscoverTurnKind.CHAT, message, step, user_id)
    await session.commit()
    logger.info(
        "epic_complement_opened epic_id=%s project_id=%s round_seq=%d status=%s",
        epic.id,
        epic.project_id,
        seq,
        epic.status.value,
        extra={
            "event": "epic_complement_opened",
            "epic_id": str(epic.id),
            "project_id": str(epic.project_id),
            "round_seq": seq,
            "status": epic.status.value,
        },
    )
    await discover_service.orchestrator().dispatch_discover_turn(session, idea, turn)
    return round_


async def cancel_complement(session: AsyncSession, epic: Epic) -> None:
    """Cancels the open complement round: stops its active turn and archives the round (AD-508).

    No version is created and the approval, status and revision are left as they were. Keys the round had put
    in review go back to approved, and the next round reuses this seq (it is the active max + 1).
    """
    ensure_active(epic)
    ensure_product_not_in_review(epic)
    idea = await conversation(session, epic.id)
    if idea is None:
        raise RoundNotOpenError("O refinamento técnico ainda não começou")
    idea = await discover_service.lock_idea(session, idea.id)
    round_ = await open_round(session, epic.id)
    if round_ is None or round_.kind != TechRoundKind.COMPLEMENT:
        raise RoundNotOpenError("Nenhuma rodada complementar está aberta")
    job_id: uuid.UUID | None = None
    had_active_turn = idea.active_turn_id is not None
    if idea.active_turn_id is not None:
        turn = await session.get(DiscoverTurn, idea.active_turn_id)
        if turn is not None:
            job_id = await discover_service.interrupt_turn(session, idea, turn)
    now = utcnow()
    round_.closed_at = now
    round_.cancelled_at = now
    round_.archived_at = now
    keys = [item["key"] for item in round_.scope]
    if keys:
        for decision in await _current_decisions(session, epic.id):
            if decision.key in keys and decision.review_state == DecisionReviewState.REVIEW:
                decision.review_state = DecisionReviewState.APPROVED
                decision.review_comment = None
    await discover_service.add_message(
        session,
        idea,
        author=DiscoverAuthor.SYSTEM,
        kind=DiscoverMessageKind.TEXT,
        body="Rodada complementar cancelada",
        payload={"round_seq": round_.seq, "cancelled": True},
    )
    await session.commit()
    logger.info(
        "epic_complement_cancelled epic_id=%s project_id=%s round_seq=%d had_active_turn=%s",
        epic.id,
        epic.project_id,
        round_.seq,
        had_active_turn,
        extra={
            "event": "epic_complement_cancelled",
            "epic_id": str(epic.id),
            "project_id": str(epic.project_id),
            "round_seq": round_.seq,
            "had_active_turn": had_active_turn,
        },
    )
    orchestrator = discover_service.orchestrator()
    if job_id is not None:
        await orchestrator.cancel_discover_job(idea.project_id, job_id)
    await orchestrator.broadcast_idea(
        idea.project_id, idea.id, await discover_service.active_turn_status(session, idea)
    )


async def submit_review(
    session: AsyncSession, epic: Epic, revision: int, items: list[ReviewItem], user_id: uuid.UUID | None
) -> None:
    """Opens a review round on the decisions in `items` and dispatches its first turn (FR-016).

    An approved epic loses its approval and goes back to planning; its cards are left as they are (FR-020).
    The exception is a focused adjustment (AD-509): an executing (or prepare-failed) epic with an approval, and
    only decisions proposed after it (pending), opens a COMPLEMENT round with a scope and keeps the approval
    and status. Any approved decision in `items` keeps the traditional flow.
    """
    ensure_active(epic)
    if epic.status not in REVIEWABLE:
        raise EpicStateError("O épico não pode ser revisado neste estado")
    if epic.job_action == COMMENT_ADRS:
        raise EpicStateError("O comentário de ADRs está sendo publicado; aguarde a conclusão")
    ensure_product_not_in_review(epic)
    if revision != epic.technical_revision:
        raise TechnicalChangedError("O épico técnico mudou; recarregue")
    idea = await conversation(session, epic.id)
    if idea is None:
        raise RoundNotOpenError("O refinamento técnico ainda não começou")
    if await open_round(session, epic.id) is not None:
        raise RoundOpenError("Uma rodada do refinamento técnico já está aberta")
    idea = await discover_service.lock_idea(session, idea.id)
    if idea.active_turn_id is not None:
        raise TurnInProgressError("O agente ainda está respondendo")
    current = {d.key: d for d in await _current_decisions(session, epic.id)}
    keys = [item.key.upper() for item in items]
    unknown = [key for key in keys if key not in current]
    if unknown or len(set(keys)) != len(keys):
        raise ValidationFailed(
            "Decisões desconhecidas ou repetidas",
            errors=[{"loc": ["body", "items"], "msg": f"unknown or repeated keys: {unknown or keys}"}],
        )
    after_approval = epic.approved_revision is not None
    focused = (
        epic.status in (EpicStatus.EXECUTING, EpicStatus.PREPARE_FAILED)
        and after_approval
        and set(keys) <= set(await pending_decision_keys(session, epic))
    )
    if focused:
        ensure_no_job_in_flight(epic)
    step = await discover_service.check_discover_ready(
        session, epic.project_id, IdeaKind.TECHNICAL, requested_by=user_id
    )

    comments = [(item.comment or "").strip() or None for item in items]
    scope: list[dict[str, Any]] = [{"key": key, "comment": c} for key, c in zip(keys, comments, strict=True)]
    seq = await _next_seq(session, epic.id)
    kind = TechRoundKind.COMPLEMENT if focused else TechRoundKind.REVIEW
    session.add(TechRound(epic_id=epic.id, kind=kind, seq=seq, scope=scope, started_by_id=user_id))
    for key, comment in zip(keys, comments, strict=True):
        current[key].review_state = DecisionReviewState.REVIEW
        current[key].review_comment = comment
    if not focused:
        epic.approved_at = None
        epic.approved_by_id = None
        epic.approved_revision = None
        epic.status = EpicStatus.PLANNING
    epic.updated_at = utcnow()
    await session.flush()
    message = await discover_service.add_message(
        session,
        idea,
        author=DiscoverAuthor.SYSTEM,
        kind=DiscoverMessageKind.REVIEW_SCOPE,
        body=review_scope_text(scope, focused=focused),
        payload={"items": scope, "round_seq": seq},
    )
    turn = await discover_service.start_turn(session, idea, DiscoverTurnKind.CHAT, message, step, user_id)
    await session.commit()
    logger.info(
        "epic_review_opened epic_id=%s project_id=%s round_seq=%d after_approval=%s focused=%s",
        epic.id,
        epic.project_id,
        seq,
        after_approval,
        focused,
        extra={
            "event": "epic_review_opened",
            "epic_id": str(epic.id),
            "project_id": str(epic.project_id),
            "round_seq": seq,
            "after_approval": after_approval,
            "focused": focused,
        },
    )
    await discover_service.orchestrator().dispatch_discover_turn(session, idea, turn)


# ---------- restart (recomeçar conversas, D9) ----------


async def restartable_epic(session: AsyncSession, idea: DiscoverIdea) -> Epic:
    """The epic of a technical conversation that can restart, locked (RF-13): the conversation is the active
    one, and its epic is active, in planning and with its product not in review. Anything else is a conflict."""
    if idea.archived_at is not None:
        raise EpicStateError("A conversa técnica foi arquivada")
    epic = await session.scalar(
        select(Epic).where(Epic.id == idea.epic_id).with_for_update().execution_options(populate_existing=True)
    )
    if epic is None:
        raise NotFoundError("Epic not found")
    ensure_active(epic)
    if epic.status != EpicStatus.PLANNING:
        raise EpicStateError("Só é possível recomeçar o refinamento técnico de um épico em planejamento")
    ensure_product_not_in_review(epic)
    return epic


async def round_of(session: AsyncSession, epic: Epic, created_at: datetime) -> TechRound:
    """The round a message of the technical conversation belongs to: the last one started before it.

    Cancelled rounds are archived but still own their messages, so a restart from one of them is refused
    (AD-508); rounds archived by a restart or a reconfirmed PRD are not considered."""
    round_ = await session.scalar(
        select(TechRound)
        .where(
            TechRound.epic_id == epic.id,
            TechRound.archived_at.is_(None) | TechRound.cancelled_at.is_not(None),
            TechRound.started_at <= created_at,
        )
        .order_by(TechRound.started_at.desc(), TechRound.seq.desc())
        .limit(1)
    )
    if round_ is None:
        raise MessageNotRestartableError("A mensagem não pertence a uma rodada do refinamento técnico")
    if round_.cancelled_at is not None:
        raise MessageNotRestartableError("A mensagem pertence a uma rodada cancelada e não pode ser recomeçada")
    return round_


@dataclass
class _Reversion:
    """What reopening a closed round undoes: it and the later rounds, and the decisions they changed."""

    rounds: list[TechRound]
    versions: list[TechDecisionVersion]
    decisions: list[TechDecision]
    restored: list[TechDecision]  # removed at the reopened round's close or later: listed again


async def _reversion(session: AsyncSession, epic: Epic, round_: TechRound) -> _Reversion:
    """Nothing to undo when `round_` is still open: no round closed after it began."""
    if round_.closed_at is None:
        return _Reversion([], [], [], [])
    rounds = list(
        (
            await session.scalars(
                select(TechRound)
                .where(TechRound.epic_id == epic.id, TechRound.archived_at.is_(None), TechRound.seq >= round_.seq)
                .order_by(TechRound.seq)
            )
        ).all()
    )
    versions = list(
        (
            await session.scalars(
                select(TechDecisionVersion).where(
                    TechDecisionVersion.round_id.in_([r.id for r in rounds]), TechDecisionVersion.archived_at.is_(None)
                )
            )
        ).all()
    )
    every = (
        await session.scalars(
            select(TechDecision)
            .where(TechDecision.epic_id == epic.id, TechDecision.archived_at.is_(None))
            .order_by(TechDecision.position)
        )
    ).all()
    changed = {v.decision_id for v in versions}
    # Decisions are only removed when a round closes, and every earlier round closed before this one began.
    restored = [d for d in every if d.removed_at is not None and d.removed_at >= round_.started_at]
    decisions = [d for d in every if d.id in changed or d in restored]
    return _Reversion(rounds, versions, decisions, restored)


async def revert_impact(session: AsyncSession, epic: Epic, round_: TechRound) -> tuple[list[int], list[str]]:
    """The seqs of the rounds and the keys of the decisions a restart from `round_` reverts (the preview)."""
    reversion = await _reversion(session, epic, round_)
    return [r.seq for r in reversion.rounds], [d.key for d in reversion.decisions]


async def revert_to_round(
    session: AsyncSession, epic: Epic, round_: TechRound, restart_id: uuid.UUID | None
) -> TechRound:
    """Brings the technical epic back to how it was before `round_` closed, and reopens it (D9).

    The later rounds, the versions of `round_` and later ones, and the decisions left without any version are
    archived (with the restart), never deleted. The other decisions go back to their latest active version, a
    removal at the close of `round_` or later is undone, and the flags of those rounds are cleared. The summary
    is the one the previous round closed with: none before the initial round; kept when a round closed before
    snapshots existed (best effort). `round_` reopens with its scope in review, its original comments.

    The revision grows and the approval is withdrawn, and `round_` takes the next revision as its seq, so
    round seq n still closes as revision n. An open `round_` has nothing to revert. Does not commit.
    """
    reversion = await _reversion(session, epic, round_)
    if not reversion.rounds:
        return round_
    now = utcnow()
    # One open round per epic, archived or not: the later ones close before `round_` reopens.
    for later in reversion.rounds:
        if later.id != round_.id:
            later.closed_at = later.closed_at or now
            later.archived_at = now
            later.restart_id = restart_id
    for version in reversion.versions:
        version.archived_at = now
        version.restart_id = restart_id
    await session.flush()

    remaining = await session.execute(
        select(TechDecisionVersion.decision_id, func.max(TechDecisionVersion.version))
        .where(
            TechDecisionVersion.decision_id.in_([d.id for d in reversion.decisions]),
            TechDecisionVersion.archived_at.is_(None),
        )
        .group_by(TechDecisionVersion.decision_id)
    )
    latest = {decision_id: version for decision_id, version in remaining.all()}
    for decision in reversion.decisions:
        if decision.id not in latest:
            decision.archived_at = now
            decision.restart_id = restart_id
            continue
        decision.current_version = latest[decision.id]
        if decision in reversion.restored:
            decision.removed_at = None

    scope = {item["key"]: item.get("comment") for item in round_.scope}
    for decision in await _current_decisions(session, epic.id):
        if decision.changed_in_round_seq is not None and decision.changed_in_round_seq >= round_.seq:
            decision.changed_in_round_seq = None
        if decision.key in scope:
            decision.review_state = DecisionReviewState.REVIEW
            decision.review_comment = scope[decision.key]
        else:
            decision.review_state = DecisionReviewState.APPROVED
            decision.review_comment = None
        # The archived versions may still be in the loaded list.
        session.expire(decision, ["versions"])

    if round_.kind == TechRoundKind.INITIAL:
        epic.technical_summary = None
    else:
        previous = await session.scalar(
            select(TechRound.summary_snapshot)
            .where(TechRound.epic_id == epic.id, TechRound.archived_at.is_(None), TechRound.seq < round_.seq)
            .order_by(TechRound.seq.desc())
            .limit(1)
        )
        if previous is not None:
            epic.technical_summary = previous
    epic.technical_revision += 1
    epic.approved_at = None
    epic.approved_by_id = None
    epic.approved_revision = None
    epic.updated_at = now
    round_.closed_at = None
    round_.changed_outside_scope = []
    round_.summary_snapshot = None
    round_.seq = epic.technical_revision + 1
    await session.flush()
    return round_


# ---------- the agent's decisions ----------


def _assign_keys(proposed: list[str | None], taken: set[str]) -> list[str]:
    """Keeps the agent's keys when free; missing or repeated ones get the next `D<n>`."""
    used = set(taken)
    keys: list[str | None] = []
    for key in proposed:
        if key is not None and key not in used:
            used.add(key)
            keys.append(key)
        else:
            keys.append(None)
    numbers = [int(k[1:]) for k in used]
    following = max(numbers, default=0)
    out = []
    for key in keys:
        if key is None:
            following += 1
            key = f"D{following}"
        out.append(key)
    return out


@dataclass(frozen=True)
class CloseResult:
    """How a technical close turn ended: an error (the turn fails and the round stays open) or an outcome.

    `outcome` is "additive", "altered" or "empty" for a complement round (AD-507) and None otherwise.
    """

    error: str | None = None
    outcome: str | None = None


COMPLEMENT_ADDITIVE = "additive"
COMPLEMENT_ALTERED = "altered"
COMPLEMENT_EMPTY = "empty"


async def apply_decisions(session: AsyncSession, idea: DiscoverIdea, envelope: DecisionsEnvelope) -> CloseResult:
    """Applies a valid `decisions` envelope to the conversation's epic and closes the open round.

    Returns an error when the envelope does not fit the round (the close turn then fails and the round
    stays open); an empty complement envelope is no error: the round stays open (outcome "empty"). The caller
    commits. The round keeps the summary it closed with: a restart that reopens the next round restores it
    (recomeçar conversas, D9).
    """
    epic = await _epic_of(session, idea)
    round_ = await open_round(session, epic.id)
    if round_ is None:
        return CloseResult("Nenhuma rodada do refinamento técnico está aberta")
    outcome: str | None = None
    if round_.kind == TechRoundKind.INITIAL:
        error = await _apply_initial(session, epic, round_, envelope)
    elif round_.kind == TechRoundKind.COMPLEMENT:
        result = await _apply_complement(session, epic, round_, envelope)
        if result.outcome == COMPLEMENT_EMPTY:
            return result
        error, outcome = result.error, result.outcome
    else:
        error = await _apply_review(session, epic, round_, envelope)
    if error is not None:
        return CloseResult(error)
    now = utcnow()
    round_.closed_at = now
    round_.summary_snapshot = epic.technical_summary
    epic.technical_revision += 1
    epic.updated_at = now
    # Every list comes back for approval with Aprovado preselected (FR-013).
    for decision in await _current_decisions(session, epic.id):
        decision.review_state = DecisionReviewState.APPROVED
        decision.review_comment = None
    await session.flush()
    return CloseResult(None, outcome)


async def _approved_keys(session: AsyncSession, epic: Epic) -> set[str]:
    """Keys of the active decisions whose current version belongs to a round the approval already covered."""
    if epic.approved_revision is None:
        return set()
    seq_of = {
        rid: seq
        for rid, seq in (
            await session.execute(
                select(TechRound.id, TechRound.seq).where(TechRound.epic_id == epic.id, TechRound.archived_at.is_(None))
            )
        ).all()
    }
    return {
        d.key
        for d in await _current_decisions(session, epic.id)
        if seq_of.get(_current_version(d).round_id, epic.approved_revision + 1) <= epic.approved_revision
    }


async def _apply_complement(
    session: AsyncSession, epic: Epic, round_: TechRound, envelope: DecisionsEnvelope
) -> CloseResult:
    """Closes a complement round and classifies it against the approved decisions (AD-507, D2):

    - empty envelope: nothing changes and the round stays open;
    - it touched or removed an approved decision: the keys are flagged, the approval is dropped and the epic
      goes back to planning;
    - otherwise it is additive and the approval is kept.
    """
    removed = [key.strip().upper() for key in envelope.removed]
    if not envelope.decisions and not removed:
        _log_complement_closed(epic, round_, COMPLEMENT_EMPTY, 0, 0, 0)
        return CloseResult(None, COMPLEMENT_EMPTY)
    approved = await _approved_keys(session, epic)
    existing = {d.key for d in await _current_decisions(session, epic.id)}
    new_count = sum(1 for d in envelope.decisions if d.key not in existing)
    changed = [d.key for d in envelope.decisions if d.key in approved and d.key is not None]
    removed_approved = [key for key in removed if key in approved]
    error = await _apply_review(session, epic, round_, envelope)
    if error is not None:
        return CloseResult(error)
    touched = [*changed, *removed_approved]
    if not touched:
        _log_complement_closed(epic, round_, COMPLEMENT_ADDITIVE, new_count, len(envelope.decisions) - new_count, len(removed))
        return CloseResult(None, COMPLEMENT_ADDITIVE)
    keys = {d.key: d for d in await _all_decisions(session, epic.id)}
    for key in touched:
        keys[key].changed_in_round_seq = round_.seq
    round_.changed_outside_scope = touched
    epic.approved_at = None
    epic.approved_by_id = None
    epic.approved_revision = None
    epic.status = EpicStatus.PLANNING
    _log_complement_closed(
        epic, round_, COMPLEMENT_ALTERED, new_count, len(envelope.decisions) - new_count, len(removed)
    )
    return CloseResult(None, COMPLEMENT_ALTERED)


async def _all_decisions(session: AsyncSession, epic_id: uuid.UUID) -> list[TechDecision]:
    return list(
        (
            await session.scalars(
                select(TechDecision).where(TechDecision.epic_id == epic_id, TechDecision.archived_at.is_(None))
            )
        ).all()
    )


def _log_complement_closed(
    epic: Epic, round_: TechRound, outcome: str, new_count: int, altered_count: int, removed_count: int
) -> None:
    logger.info(
        "epic_complement_closed epic_id=%s project_id=%s round_seq=%d outcome=%s new_count=%d altered_count=%d "
        "removed_count=%d",
        epic.id,
        epic.project_id,
        round_.seq,
        outcome,
        new_count,
        altered_count,
        removed_count,
        extra={
            "event": "epic_complement_closed",
            "epic_id": str(epic.id),
            "project_id": str(epic.project_id),
            "round_seq": round_.seq,
            "outcome": outcome,
            "new_count": new_count,
            "altered_count": altered_count,
            "removed_count": removed_count,
        },
    )


async def _apply_initial(
    session: AsyncSession, epic: Epic, round_: TechRound, envelope: DecisionsEnvelope
) -> str | None:
    """The initial round brings the whole list: every decision is new, at version 1."""
    if not (envelope.summary or "").strip():
        return MISSING_SUMMARY
    if not envelope.decisions:
        return NO_DECISIONS
    existing = await session.scalar(
        select(func.count()).where(TechDecision.epic_id == epic.id, TechDecision.archived_at.is_(None))
    )
    if existing:
        return "O épico já tem decisões técnicas"
    resolved_repos, repo_error = await _resolve_all_repositories(session, epic.project_id, envelope.decisions)
    if repo_error is not None:
        return repo_error
    keys = _assign_keys([d.key for d in envelope.decisions], set())
    for position, (key, data, repo_ids) in enumerate(zip(keys, envelope.decisions, resolved_repos, strict=True)):
        decision = TechDecision(id=uuid.uuid4(), epic_id=epic.id, key=key, position=position, current_version=1)
        session.add(decision)
        await session.flush()
        session.add(_version(decision.id, 1, round_.id, data, repo_ids))
    epic.technical_summary = envelope.summary
    return None


async def _apply_review(
    session: AsyncSession, epic: Epic, round_: TechRound, envelope: DecisionsEnvelope
) -> str | None:
    """A review round brings only what changed (contracts/agent-envelope.md):

    - an existing key gets a new version; outside the round's scope it is also flagged (FR-018);
    - a missing or unknown key is a new decision, appended to the list;
    - `removed` keys leave the list but keep their history.
    """
    every = list(
        (
            await session.scalars(
                select(TechDecision)
                .where(TechDecision.epic_id == epic.id, TechDecision.archived_at.is_(None))
                .order_by(TechDecision.position)
            )
        ).all()
    )
    current = {d.key: d for d in every if d.removed_at is None}
    removed = [key.strip().upper() for key in envelope.removed]
    if any(key not in current for key in removed):
        return "Resposta de fechamento remove decisões que não existem"
    scope = {item["key"] for item in round_.scope}
    changed_keys = [d.key for d in envelope.decisions if d.key in current]
    if len(set(changed_keys)) != len(changed_keys):
        return "Resposta de fechamento repete decisões"
    if set(changed_keys) & set(removed):
        return "Resposta de fechamento altera e remove a mesma decisão"
    resolved_repos, repo_error = await _resolve_all_repositories(session, epic.project_id, envelope.decisions)
    if repo_error is not None:
        return repo_error

    new = [d for d in envelope.decisions if d.key not in current]
    new_keys = _assign_keys([None] * len(new), {d.key for d in every})
    position = max((d.position for d in every), default=-1)
    outside: list[str] = []
    for data, repo_ids in zip(envelope.decisions, resolved_repos, strict=True):
        decision = current.get(data.key or "")
        if decision is None:
            position += 1
            decision = TechDecision(
                id=uuid.uuid4(), epic_id=epic.id, key=new_keys.pop(0), position=position, current_version=1
            )
            session.add(decision)
            await session.flush()
            session.add(_version(decision.id, 1, round_.id, data, repo_ids))
            continue
        decision.current_version += 1
        session.add(_version(decision.id, decision.current_version, round_.id, data, repo_ids))
        # A plain complement round has no scope: nothing in it is "outside" (the closing's own classification is
        # separate). A focused adjustment (AD-509) is a complement round with a scope, so it is checked like a review.
        if (round_.kind != TechRoundKind.COMPLEMENT or scope) and decision.key not in scope:
            decision.changed_in_round_seq = round_.seq
            outside.append(decision.key)
    now = utcnow()
    for key in removed:
        current[key].removed_at = now
    round_.changed_outside_scope = outside
    if envelope.summary and envelope.summary.strip():
        epic.technical_summary = envelope.summary
    return None


def _version(
    decision_id: uuid.UUID, version: int, round_id: uuid.UUID, data: EnvelopeDecision, repository_ids: list[str]
) -> TechDecisionVersion:
    return TechDecisionVersion(
        decision_id=decision_id,
        version=version,
        round_id=round_id,
        title=data.title.strip(),
        description=data.description,
        requirement_refs=list(data.requirement_refs),
        repository_ids=list(repository_ids),
        cross_cutting=data.cross_cutting,
        tradeoffs=data.tradeoffs,
        impacts=data.impacts,
        adr=data.adr if data.adr and data.adr.strip() else None,
    )
