"""The technical epic: a technical conversation with rounds that produce versioned decisions (feature 029, R3, R4).

The conversation is a `technical` discover idea, so messages, answers, cancelling and the runner side are the
Discover's. This module adds what is specific: starting it with its first round, closing a round with a
`tech_close` turn and applying the agent's `decisions` envelope to the epic.
"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import (
    TECHNICAL_TARGET,
    DecisionReviewState,
    DiscoverAuthor,
    DiscoverIdea,
    DiscoverMessageKind,
    DiscoverTurnKind,
    Epic,
    EpicStatus,
    IdeaKind,
    IdeaStatus,
    PipelineScope,
    PipelineStep,
    TechDecision,
    TechDecisionVersion,
    TechRound,
    TechRoundKind,
)
from app.models.discover import IDEA_TITLE_MAX
from app.models.mixins import utcnow
from app.schemas.tech_decision import TechDecisionVersionRead
from app.services import agent_presets
from app.services import discover as discover_service
from app.services import projects as project_service
from app.services.discover_defaults import is_discover_compatible, tech_start_message
from app.services.discover_envelope import DecisionsEnvelope, EnvelopeDecision
from app.services.epic_archive import ensure_active
from app.services.errors import (
    DiscoverAgentMissingError,
    EpicStateError,
    NotFoundError,
    RoundNotOpenError,
    TechnicalStartedError,
)

MISSING_SUMMARY = "Resposta de fechamento sem o resumo arquitetural"
NO_DECISIONS = "Resposta de fechamento sem decisões"


# ---------- loading ----------


async def open_round(session: AsyncSession, epic_id: uuid.UUID) -> TechRound | None:
    return await session.scalar(select(TechRound).where(TechRound.epic_id == epic_id, TechRound.closed_at.is_(None)))


async def conversation(session: AsyncSession, epic_id: uuid.UUID) -> DiscoverIdea | None:
    return await session.scalar(
        select(DiscoverIdea).where(DiscoverIdea.epic_id == epic_id, DiscoverIdea.kind == IdeaKind.TECHNICAL)
    )


async def _epic_of(session: AsyncSession, idea: DiscoverIdea) -> Epic:
    epic = await session.get(Epic, idea.epic_id) if idea.epic_id is not None else None
    if epic is None:
        raise NotFoundError("Epic not found")
    return epic


async def check_round_open(session: AsyncSession, idea: DiscoverIdea) -> None:
    """A technical conversation takes messages only while its active epic has a round open."""
    epic = await _epic_of(session, idea)
    ensure_active(epic)
    if await open_round(session, epic.id) is None:
        raise RoundNotOpenError("Nenhuma rodada do refinamento técnico está aberta")


async def ensure_technical_step(session: AsyncSession, project_id: uuid.UUID) -> PipelineStep:
    """The project's technical step; without one, the "Arquiteto técnico" preset is created and linked.

    Commits when it links the preset.
    """
    steps = await project_service.get_steps(session, project_id, PipelineScope.TECHNICAL, TECHNICAL_TARGET)
    if steps:
        return steps[0]
    agent = await agent_presets.ensure_preset(session, project_id, agent_presets.TECHNICAL_ARCHITECT)
    if not is_discover_compatible(agent.can_write, agent.command):
        raise DiscoverAgentMissingError("Nenhum agente de refinamento técnico configurado")
    session.add(
        PipelineStep(
            project_id=project_id, scope=PipelineScope.TECHNICAL, target=TECHNICAL_TARGET, position=0, agent_id=agent.id
        )
    )
    await session.commit()
    steps = await project_service.get_steps(session, project_id, PipelineScope.TECHNICAL, TECHNICAL_TARGET)
    return steps[0]


async def turn_context(session: AsyncSession, idea: DiscoverIdea) -> dict[str, object]:
    """DISCOVER_DISPATCH.context of a technical turn: the epic's PRD, summary, current decisions and
    the open round's review scope (contracts/runner-protocol.md)."""
    epic = await _epic_of(session, idea)
    decisions = [
        {
            "key": d.key,
            **TechDecisionVersionRead.model_validate(_current_version(d)).model_dump(
                mode="json", exclude={"round_id", "created_at"}
            ),
        }
        for d in await _current_decisions(session, epic.id)
    ]
    context: dict[str, object] = {"prd": epic.prd, "technical_summary": epic.technical_summary, "decisions": decisions}
    round_ = await open_round(session, epic.id)
    if round_ is not None and round_.scope:
        context["review_scope"] = list(round_.scope)
    return context


async def _current_decisions(session: AsyncSession, epic_id: uuid.UUID) -> list[TechDecision]:
    return list(
        (
            await session.scalars(
                select(TechDecision)
                .options(selectinload(TechDecision.versions))
                .where(TechDecision.epic_id == epic_id, TechDecision.removed_at.is_(None))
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
        .where(TechDecision.epic_id == epic.id, TechDecision.key == key.upper())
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
    if await conversation(session, epic.id) is not None:
        raise TechnicalStartedError("O épico já tem um refinamento técnico")
    await ensure_technical_step(session, epic.project_id)
    step = await discover_service.check_discover_ready(session, epic.project_id, IdeaKind.TECHNICAL)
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
    session.add(
        TechRound(epic_id=epic.id, kind=TechRoundKind.INITIAL, seq=1, scope=[], started_by_id=user_id)
    )
    await session.flush()
    message = await discover_service.add_message(
        session, idea, author=DiscoverAuthor.SYSTEM, kind=DiscoverMessageKind.TEXT, body=text
    )
    turn = await discover_service.start_turn(session, idea, DiscoverTurnKind.CHAT, message, step)
    await session.commit()
    await discover_service.orchestrator().dispatch_discover_turn(session, idea, turn)


async def close_round(session: AsyncSession, epic: Epic) -> None:
    """Asks the technical agent for the summary and decisions of the open round (a `tech_close` turn)."""
    ensure_active(epic)
    idea = await conversation(session, epic.id)
    if idea is None:
        raise RoundNotOpenError("O refinamento técnico ainda não começou")
    idea = await discover_service.lock_idea(session, idea.id)
    step = await discover_service.check_can_start_turn(session, idea)
    status = await discover_service.add_message(
        session,
        idea,
        author=DiscoverAuthor.SYSTEM,
        kind=DiscoverMessageKind.PRD_STATUS,
        body=discover_service.TECH_STATUS_TEXT["generating"],
        payload={"status": "generating"},
    )
    turn = await discover_service.start_turn(session, idea, DiscoverTurnKind.TECH_CLOSE, status, step)
    await session.commit()
    await discover_service.orchestrator().dispatch_discover_turn(session, idea, turn)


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


async def apply_decisions(session: AsyncSession, idea: DiscoverIdea, envelope: DecisionsEnvelope) -> str | None:
    """Applies a valid `decisions` envelope to the conversation's epic and closes the open round.

    Returns an error when the envelope does not fit the round (the close turn then fails and the round
    stays open); the caller commits.
    """
    epic = await _epic_of(session, idea)
    round_ = await open_round(session, epic.id)
    if round_ is None:
        return "Nenhuma rodada do refinamento técnico está aberta"
    if round_.kind == TechRoundKind.INITIAL:
        error = await _apply_initial(session, epic, round_, envelope)
    else:
        error = "Rodadas de revisão ainda não são suportadas"
    if error is not None:
        return error
    now = utcnow()
    round_.closed_at = now
    epic.technical_revision += 1
    epic.updated_at = now
    for decision in await _current_decisions(session, epic.id):
        decision.review_state = DecisionReviewState.APPROVED
    await session.flush()
    return None


async def _apply_initial(
    session: AsyncSession, epic: Epic, round_: TechRound, envelope: DecisionsEnvelope
) -> str | None:
    """The initial round brings the whole list: every decision is new, at version 1."""
    if not (envelope.summary or "").strip():
        return MISSING_SUMMARY
    if not envelope.decisions:
        return NO_DECISIONS
    existing = await session.scalar(select(func.count()).where(TechDecision.epic_id == epic.id))
    if existing:
        return "O épico já tem decisões técnicas"
    keys = _assign_keys([d.key for d in envelope.decisions], set())
    for position, (key, data) in enumerate(zip(keys, envelope.decisions, strict=True)):
        decision = TechDecision(id=uuid.uuid4(), epic_id=epic.id, key=key, position=position, current_version=1)
        session.add(decision)
        await session.flush()
        session.add(_version(decision.id, 1, round_.id, data))
    epic.technical_summary = envelope.summary
    return None


def _version(decision_id: uuid.UUID, version: int, round_id: uuid.UUID, data: EnvelopeDecision) -> TechDecisionVersion:
    return TechDecisionVersion(
        decision_id=decision_id,
        version=version,
        round_id=round_id,
        title=data.title.strip(),
        description=data.description,
        requirement_refs=list(data.requirement_refs),
        cross_cutting=data.cross_cutting,
        tradeoffs=data.tradeoffs,
        impacts=data.impacts,
        adr=data.adr if data.adr and data.adr.strip() else None,
    )
