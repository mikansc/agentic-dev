"""Discover ideas: turn preconditions, messages, turns and their outcome (feature 019, data-model.md).

Every operation that starts a turn follows the same steps, under the idea's row lock (R6):

    idea = await lock_idea(session, idea_id)
    step = await check_can_start_turn(session, idea)              # 409s
    message = await add_message(session, idea, author=..., kind=..., body=...)
    turn = await start_turn(session, idea, kind, message, step)
    await session.commit()
    await orchestrator().dispatch_discover_turn(session, idea, turn)   # also broadcasts

The orchestrator imports this module to finish turns, so this module reaches it through
`orchestrator()` at call time.
"""

import logging
import re
import unicodedata
import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, cast

from sqlalchemy import ColumnElement, Select, and_, case, delete, false, func, or_, select, true, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from app.models import (
    DISCOVER_TARGET,
    TECHNICAL_TARGET,
    Agent,
    DiscoverAuthor,
    DiscoverIdea,
    DiscoverIdeaFile,
    DiscoverIdeaLink,
    DiscoverMessage,
    DiscoverMessageKind,
    DiscoverMessageState,
    DiscoverRestart,
    DiscoverTurn,
    DiscoverTurnKind,
    DiscoverTurnStatus,
    Epic,
    EpicStatus,
    IdeaKind,
    IdeaStatus,
    PipelineScope,
    PipelineStep,
    TechRoundKind,
    UsageRecord,
    User,
)
from app.models.discover import IDEA_CONTEXT_CHARS_MAX, IDEA_FILES_MAX, IDEA_LINKS_MAX, IDEA_TITLE_MAX
from app.models.mixins import utcnow
from app.schemas.agents import FallbackLogsRead
from app.schemas.discover import (
    DiscoverAnswer,
    DiscoverQuestion,
    ContextLimit,
    ContextLimits,
    IdeaConfirm,
    IdeaConfirmed,
    IdeaContextRead,
    IdeaDraft,
    IdeaFileContentRead,
    IdeaFileRead,
    IdeaFileRejection,
    IdeaFilesAdded,
    IdeaLinkRead,
    IdeaMessageRead,
    IdeaPage,
    IdeaRead,
    IdeaSummary,
    IdeaTurnFallbackItem,
    IdeaTurnRead,
    RestartPreview,
)
from app.services import discover_context, discover_envelope, fallback_errors
from app.services import project_repositories as repository_service
from app.services import projects as project_service
from app.services.connection_manager import IDEA_CONTEXT_PROTOCOL_VERSION, MULTI_REPO_PROTOCOL_VERSION, manager
from app.services.discover_defaults import (
    COMPLEMENT_EMPTY_TEXT,
    DISCOVER_CLOSE_INSTRUCTION,
    TECH_CLOSE_INSTRUCTION,
    TECH_COMPLEMENT_CLOSE_INSTRUCTION,
)
from app.services.discover_envelope import (
    DecisionsEnvelope,
    PrdEnvelope,
    QuestionsEnvelope,
    TextEnvelope,
    looks_like_json_attempt,
    parse_envelope,
    render_answers,
)
from app.schemas.user import UserRef
from app.services.errors import (
    AnswersInvalidError,
    DiscoverAgentMissingError,
    DomainError,
    EpicStateError,
    IdeaAlreadyStartedError,
    IdeaChangedError,
    IdeaNotRefiningError,
    IdeaNotStartedError,
    IdeaTitleChangedError,
    IdeaTitleInvalidError,
    MessageNotRestartableError,
    NoDraftError,
    NoRunnerError,
    NotFoundError,
    NotRetryableError,
    QuestionsPendingError,
    RunnerOutdatedError,
    TechnicalConversationError,
    TurnInProgressError,
    TurnNotRunningError,
)
from app.services.text_search import contains_folded, normalize_search_text

if TYPE_CHECKING:
    from app.services.orchestrator import Orchestrator

logger = logging.getLogger(__name__)

PRD_STATUS_TEXT = {"generating": "Gerando PRD…", "ready": "PRD gerado", "failed": "Falha ao gerar o PRD"}
TECH_STATUS_TEXT = {
    "generating": "Gerando decisões técnicas…",
    "ready": "Decisões técnicas geradas",
    "failed": "Falha ao gerar as decisões técnicas",
    "empty": COMPLEMENT_EMPTY_TEXT,
}
RUNNER_LOST = "Runner desconectado"
NO_RUNNER = "Nenhum Local Runner online para este projeto"
INVALID_CLOSE_REPLY = "Resposta de fechamento inválida"
INVALID_CHAT_REPLY = "Resposta inválida do agente"
EMPTY_REPLY = "O agente terminou sem resposta"
INTERRUPTED = "Interrompido"


def orchestrator() -> "Orchestrator":
    # Deferred: the orchestrator imports this module.
    from app.services.orchestrator import orchestrator as instance

    return instance


def idea_title(text: str) -> str:
    """First non-blank line of the idea, truncated to 120 characters."""
    first = next((line.strip() for line in text.splitlines() if line.strip()), "")
    return first[:IDEA_TITLE_MAX]


# ---------- loading ----------


async def get_idea(session: AsyncSession, idea_id: uuid.UUID) -> DiscoverIdea:
    idea = await session.get(DiscoverIdea, idea_id)
    if idea is None:
        raise NotFoundError("Ideia não encontrada")
    return idea


async def lock_idea(session: AsyncSession, idea_id: uuid.UUID) -> DiscoverIdea:
    """The idea under `SELECT … FOR UPDATE` (a no-op on SQLite, where writes are serialized), freshly read."""
    idea = await session.scalar(
        select(DiscoverIdea)
        .where(DiscoverIdea.id == idea_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if idea is None:
        raise NotFoundError("Ideia não encontrada")
    return idea


def active[*Ts](query: Select[*Ts]) -> Select[*Ts]:
    """Only the messages still in the conversation: a restart archives the branch it discards (D1).

    Every read of the conversation goes through it; `next_seq` does not, so seqs never repeat.
    """
    return query.where(DiscoverMessage.archived_at.is_(None))


async def list_messages(session: AsyncSession, idea_id: uuid.UUID) -> list[DiscoverMessage]:
    return list(
        (
            await session.scalars(
                active(select(DiscoverMessage).where(DiscoverMessage.idea_id == idea_id)).order_by(DiscoverMessage.seq)
            )
        ).all()
    )


async def pending_questions(session: AsyncSession, idea_id: uuid.UUID) -> DiscoverMessage | None:
    """The most recent questions card still waiting for answers."""
    cards = (
        await session.scalars(
            active(
                select(DiscoverMessage).where(
                    DiscoverMessage.idea_id == idea_id, DiscoverMessage.kind == DiscoverMessageKind.QUESTIONS
                )
            ).order_by(DiscoverMessage.seq.desc())
        )
    ).all()
    return next((card for card in cards if not (card.payload or {}).get("answered")), None)


# The pipeline each kind of conversation runs (feature 029: the technical one has its own agent).
_PIPELINES = {
    IdeaKind.PRODUCT: (PipelineScope.DISCOVER, DISCOVER_TARGET, "Nenhum agente de Discover configurado"),
    IdeaKind.TECHNICAL: (
        PipelineScope.TECHNICAL,
        TECHNICAL_TARGET,
        "Nenhum agente de refinamento técnico configurado",
    ),
}


async def discover_step(
    session: AsyncSession, project_id: uuid.UUID, kind: IdeaKind = IdeaKind.PRODUCT
) -> PipelineStep | None:
    scope, target, _ = _PIPELINES[kind]
    steps = await project_service.get_steps(session, project_id, scope, target)
    return steps[0] if steps else None


# ---------- preconditions ----------


MULTI_REPO_OUTDATED = (
    "Atualize o Local Runner para a versão mais recente (protocolo v16) para executar planejamento multi-repositório."
)
IDEA_CONTEXT_OUTDATED = "Atualize o Local Runner para usar o contexto da ideia"


def discover_min_protocol(multi_repo: bool, with_context: bool) -> int | None:
    """The oldest runner protocol that runs a turn (D16): v18 with the idea's context, v16 with several
    repositories, the larger of them with both, and any runner otherwise (None)."""
    needed = [
        version
        for needed_by, version in (
            (with_context, IDEA_CONTEXT_PROTOCOL_VERSION),
            (multi_repo, MULTI_REPO_PROTOCOL_VERSION),
        )
        if needed_by
    ]
    return max(needed, default=None)


def outdated_runner_message(with_context: bool) -> str:
    """Why the runner is too old: the context message wins when both reasons apply (D18)."""
    return IDEA_CONTEXT_OUTDATED if with_context else MULTI_REPO_OUTDATED


async def check_discover_ready(
    session: AsyncSession,
    project_id: uuid.UUID,
    kind: IdeaKind = IdeaKind.PRODUCT,
    requested_by: uuid.UUID | None = None,
    with_context: bool = False,
) -> PipelineStep:
    """The project can run a turn of a `kind` conversation now: an agent is linked and a runner is online (R7).

    `requested_by` is the user who triggers the turn: a machine of theirs online without the project's
    clone lets the turn start and wait for the clone (`waiting_clone`, epic 3a00a718, D2) instead of
    refusing it; with no runner at all it still fails with NoRunnerError (D6).

    `with_context`: the idea has files or links, so the runner must speak protocol 18 (D17); whoever knows the
    idea computes it with `has_idea_context`.

    Checked before creating an idea too, so no idea is left without its first turn.
    """
    step = await discover_step(session, project_id, kind)
    if step is None:
        raise DiscoverAgentMissingError(_PIPELINES[kind][2])
    active_repos = await repository_service.active_repositories(session, project_id)
    min_protocol = discover_min_protocol(len(active_repos) > 1, with_context)
    if min_protocol is not None and manager.has_outdated_only(requested_by, min_protocol=min_protocol):
        raise RunnerOutdatedError(outdated_runner_message(with_context))
    if not manager.runners_for(project_id) and not manager.needs_clone(requested_by, project_id):
        raise NoRunnerError(NO_RUNNER)
    return step


def check_product(idea: DiscoverIdea) -> None:
    """Closing into a PRD, confirming and discarding only exist for product ideas (feature 029)."""
    if idea.kind != IdeaKind.PRODUCT:
        raise TechnicalConversationError("A conversa técnica é fechada pelo épico")


def check_refining(idea: DiscoverIdea) -> None:
    if idea.status == IdeaStatus.AWAITING:
        raise IdeaNotStartedError("Inicie o refinamento para conversar com o agente")
    if idea.status != IdeaStatus.REFINING:
        raise IdeaNotRefiningError("A ideia está encerrada e é somente leitura")


async def check_can_start_turn(
    session: AsyncSession,
    idea: DiscoverIdea,
    *,
    answering: bool = False,
    requested_by: uuid.UUID | None = None,
) -> PipelineStep:
    """The preconditions of data-model.md, in its order; returns the discover step to snapshot.

    `answering`: the turn sends answers, which must target the pending card (checked by the caller).
    `requested_by`: whose machines run the turn, for the clone check of `check_discover_ready` (D6).
    """
    check_refining(idea)
    if idea.kind == IdeaKind.TECHNICAL:
        from app.services import epic_technical  # deferred: it imports this module

        await epic_technical.check_round_open(session, idea)
    if idea.active_turn_id is not None:
        raise TurnInProgressError("O agente ainda está respondendo")
    if not answering and await pending_questions(session, idea.id) is not None:
        raise QuestionsPendingError("Responda às perguntas pendentes antes de continuar")
    return await check_discover_ready(
        session,
        idea.project_id,
        idea.kind,
        requested_by=requested_by,
        with_context=await has_idea_context(session, idea),
    )


# ---------- writes ----------


async def next_seq(session: AsyncSession, idea_id: uuid.UUID) -> int:
    # Archived messages count: (idea_id, seq) is unique over all of them.
    current = await session.scalar(select(func.max(DiscoverMessage.seq)).where(DiscoverMessage.idea_id == idea_id))
    return 1 if current is None else current + 1


async def add_message(
    session: AsyncSession,
    idea: DiscoverIdea,
    *,
    author: DiscoverAuthor,
    kind: DiscoverMessageKind,
    body: str | None = None,
    payload: dict[str, Any] | None = None,
    turn_id: uuid.UUID | None = None,
) -> DiscoverMessage:
    """Appends a message (flushed, so it has an id) and touches the idea's last activity."""
    message = DiscoverMessage(
        id=uuid.uuid4(),
        idea_id=idea.id,
        seq=await next_seq(session, idea.id),
        author=author,
        kind=kind,
        body=body,
        payload=payload,
        state=DiscoverMessageState.NORMAL,
        turn_id=turn_id,
        created_at=utcnow(),
    )
    session.add(message)
    idea.touch()
    await session.flush()
    return message


async def resumed_session_id(session: AsyncSession, idea: DiscoverIdea, snapshot: dict[str, Any]) -> str | None:
    """The session a new turn resumes: the idea's, unless the harness, model or provider profile changed since
    the previous turn (a session from another harness/model/provider cannot be resumed; the transcript carries
    the context, D9).

    A missing `"harness"` key in an older snapshot counts as `"claude"`; other missing keys count as None.
    """
    if idea.agent_session_id is None:
        return None
    row = (
        await session.execute(
            select(DiscoverTurn.agent_snapshot, DiscoverTurn.fallback_info)
            .where(DiscoverTurn.idea_id == idea.id)
            .order_by(DiscoverTurn.started_at.desc())
            .limit(1)
        )
    ).first()
    if row is not None:
        previous, fallback_info = row
        # Any turn that triggered fallback invalidates session resumption (epic 3d2a411e, D3/RF-05).
        if fallback_info is not None:
            return None
        if previous is not None and (
            (previous.get("harness") or "claude") != (snapshot.get("harness") or "claude")
            or any(previous.get(key) != snapshot.get(key) for key in ("model", "provider_profile_id"))
        ):
            return None
    return idea.agent_session_id


async def archive_active_errors(
    session: AsyncSession, idea_id: uuid.UUID, *, now: datetime | None = None
) -> None:
    """Archives active error messages and failed prd_status rows for an idea before starting a new turn."""
    timestamp = now or utcnow()
    rows = (
        await session.scalars(
            active(
                select(DiscoverMessage).where(
                    DiscoverMessage.idea_id == idea_id,
                    DiscoverMessage.kind.in_((DiscoverMessageKind.ERROR, DiscoverMessageKind.PRD_STATUS)),
                )
            )
        )
    ).all()
    for row in rows:
        if row.kind == DiscoverMessageKind.ERROR or (row.payload or {}).get("status") == "failed":
            row.archived_at = timestamp


async def start_turn(
    session: AsyncSession,
    idea: DiscoverIdea,
    kind: DiscoverTurnKind,
    message: DiscoverMessage,
    step: PipelineStep | None = None,
    requested_by: uuid.UUID | None = None,
) -> DiscoverTurn:
    """Creates the running turn triggered by `message` and marks it as the idea's active turn.

    `requested_by` is the user who triggered it, whose runners run the turn (D1).

    What the agent receives comes from the trigger: its body for a chat turn (the user's text or the
    rendered answers), DISCOVER_CLOSE_INSTRUCTION for a close turn (see `turn_content`).
    Without `step`, the project's discover step is loaded (DiscoverAgentMissingError when none).
    """
    if step is None:
        step = await discover_step(session, idea.project_id, idea.kind)
        if step is None:
            raise DiscoverAgentMissingError(_PIPELINES[idea.kind][2])
    await archive_active_errors(session, idea.id)
    snapshot = step.agent.snapshot()
    turn = DiscoverTurn(
        id=uuid.uuid4(),
        idea_id=idea.id,
        job_id=uuid.uuid4(),
        kind=kind,
        trigger_message_id=message.id,
        status=DiscoverTurnStatus.RUNNING,
        agent_id=step.agent_id,
        agent_snapshot=snapshot,
        resumed_session_id=await resumed_session_id(session, idea, snapshot),
        session_reset=False,
        started_at=utcnow(),
        requested_by_id=requested_by,
    )
    session.add(turn)
    # Insert the turn before pointing at it: these foreign keys are not deferred on PostgreSQL.
    await session.flush()
    message.turn_id = turn.id
    idea.active_turn_id = turn.id
    idea.touch()
    await session.flush()
    return turn


async def active_turn_status(session: AsyncSession, idea: DiscoverIdea) -> DiscoverTurnStatus | None:
    """The status of the idea's active turn, for DISCOVER_UPDATED (epic 3a00a718, RF-05): `waiting_clone`
    tells the browser the turn waits for the project's clone."""
    if idea.active_turn_id is None:
        return None
    turn = await session.get(DiscoverTurn, idea.active_turn_id)
    return turn.status if turn is not None else None


def turn_content(
    turn: DiscoverTurn, trigger: DiscoverMessage | None, round_kind: TechRoundKind | None = None
) -> str:
    """The message a turn sends to the agent (DISCOVER_DISPATCH.message); `round_kind` is the technical round
    the turn runs in, which picks the closing instruction."""
    if turn.kind == DiscoverTurnKind.CLOSE:
        return DISCOVER_CLOSE_INSTRUCTION
    if turn.kind == DiscoverTurnKind.TECH_CLOSE:
        return TECH_COMPLEMENT_CLOSE_INSTRUCTION if round_kind == TechRoundKind.COMPLEMENT else TECH_CLOSE_INSTRUCTION
    return (trigger.body or "") if trigger is not None else ""


async def _set_prd_status(session: AsyncSession, turn: DiscoverTurn, status: str, body: str | None = None) -> None:
    trigger = await session.get(DiscoverMessage, turn.trigger_message_id) if turn.trigger_message_id else None
    if trigger is not None and trigger.kind == DiscoverMessageKind.PRD_STATUS:
        texts = TECH_STATUS_TEXT if turn.kind == DiscoverTurnKind.TECH_CLOSE else PRD_STATUS_TEXT
        trigger.payload = {"status": status}
        trigger.body = body or texts[status]


async def _turn_agent_model(session: AsyncSession, turn: DiscoverTurn) -> tuple[str | None, uuid.UUID | None]:
    if isinstance(turn.fallback_info, dict) and turn.fallback_info.get("status") == "success":
        fb_ident = turn.fallback_info.get("model")
        if isinstance(fb_ident, str) and fb_ident.strip():
            return fb_ident.strip(), None
    raw_ident = turn.agent_snapshot.get("model") if turn.agent_snapshot else None
    ident = raw_ident.strip() if isinstance(raw_ident, str) and raw_ident.strip() else None
    if ident is not None:
        return ident, None
    if turn.agent_id is not None:
        agent = await session.get(Agent, turn.agent_id)
        if agent is not None and agent.model_id is not None:
            return None, agent.model_id
    return None, None


async def finish_turn(
    session: AsyncSession,
    idea: DiscoverIdea,
    turn: DiscoverTurn,
    status: DiscoverTurnStatus,
    *,
    output: str | None = None,
    error: str | None = None,
    session_id: str | None = None,
    session_reset: bool = False,
) -> None:
    """Applies the turn transitions of data-model.md; the caller checked `turn` is running, and commits.

    - succeeded chat: the envelope becomes an agent text or questions message (raw text as fallback);
    - succeeded close: a valid `prd` envelope fills the draft, anything else fails the close;
    - succeeded technical close: a valid `decisions` envelope is applied to the epic (epic_technical),
      anything else fails the close and leaves the round open;
    - failed: the trigger message fails and a system error explains why;
    - cancelled: the trigger message is interrupted.
    """
    turn.output = output
    turn.session_reset = turn.session_reset or session_reset
    fallback_succeeded_runner = (
        isinstance(turn.fallback_info, dict) and turn.fallback_info.get("status") == "success"
    )
    if status == DiscoverTurnStatus.SUCCEEDED:
        if not (output or "").strip():
            status, error = DiscoverTurnStatus.FAILED, EMPTY_REPLY
        elif turn.kind == DiscoverTurnKind.CLOSE:
            envelope = parse_envelope(output or "", turn.kind)
            if not isinstance(envelope, PrdEnvelope):
                ident, model_id = await _turn_agent_model(session, turn)
                envelope = await discover_envelope.normalize_discover_envelope(
                    session,
                    output or "",
                    DiscoverTurnKind.CLOSE,
                    project_id=idea.project_id,
                    epic_id=idea.epic_id,
                    agent_model_identifier=ident,
                    agent_model_id=model_id,
                )
                if isinstance(envelope, PrdEnvelope):
                    turn.envelope_normalized = True
            if isinstance(envelope, PrdEnvelope):
                idea.draft_title = envelope.title.strip()[:200]
                idea.draft_objective = envelope.objective.strip()
                idea.draft_prd = envelope.prd
                idea.drafted_at = utcnow()
                await _set_prd_status(session, turn, "ready")
            else:
                status, error = DiscoverTurnStatus.FAILED, INVALID_CLOSE_REPLY
        elif turn.kind == DiscoverTurnKind.TECH_CLOSE:
            from app.services import epic_technical  # deferred: it imports this module

            envelope = parse_envelope(output or "", turn.kind)
            normalized = False
            if not isinstance(envelope, DecisionsEnvelope):
                ident, model_id = await _turn_agent_model(session, turn)
                envelope = await discover_envelope.normalize_discover_envelope(
                    session,
                    output or "",
                    DiscoverTurnKind.TECH_CLOSE,
                    project_id=idea.project_id,
                    epic_id=idea.epic_id,
                    agent_model_identifier=ident,
                    agent_model_id=model_id,
                )
                normalized = isinstance(envelope, DecisionsEnvelope)
            close = (
                await epic_technical.apply_decisions(session, idea, envelope)
                if isinstance(envelope, DecisionsEnvelope)
                else epic_technical.CloseResult(INVALID_CLOSE_REPLY)
            )
            error = close.error
            if error is None:
                if normalized:
                    turn.envelope_normalized = True
                # An empty complement keeps its round open: the closing message says so instead of "ready".
                await _set_prd_status(session, turn, "empty" if close.outcome == "empty" else "ready")
            else:
                status = DiscoverTurnStatus.FAILED
        else:
            reply_error = await _add_agent_reply(
                session, idea, turn, output or "", fail_on_invalid_json=fallback_succeeded_runner
            )
            if reply_error is not None:
                status, error = DiscoverTurnStatus.FAILED, reply_error

    trigger = await session.get(DiscoverMessage, turn.trigger_message_id) if turn.trigger_message_id else None
    user_trigger = trigger if trigger is not None and trigger.author == DiscoverAuthor.USER else None
    if status == DiscoverTurnStatus.FAILED:
        raw_error = error or "O agente falhou"
        if fallback_succeeded_runner and isinstance(turn.fallback_info, dict):
            # Fallback ran in the runner with status=success, then failed validation/normalization here (D3, RF-10).
            turn.fallback_info = {**turn.fallback_info, "status": "failed", "error": raw_error}
            error = fallback_errors.compose_failure(
                turn.fallback_info.get("primary_error"),
                fallback_errors.fallback_label(turn.fallback_info),
                raw_error,
            )
        else:
            error = raw_error
        if user_trigger is not None:
            user_trigger.state = DiscoverMessageState.FAILED
        await _set_prd_status(session, turn, "failed")
        await add_message(
            session, idea, author=DiscoverAuthor.SYSTEM, kind=DiscoverMessageKind.ERROR, body=error, turn_id=turn.id
        )
    elif status == DiscoverTurnStatus.CANCELLED:
        if user_trigger is not None:
            user_trigger.state = DiscoverMessageState.INTERRUPTED
        await _set_prd_status(session, turn, "failed", INTERRUPTED)

    turn.status = status
    turn.error = error
    turn.finished_at = utcnow()
    if idea.active_turn_id == turn.id:
        idea.active_turn_id = None
    if turn.fallback_info is not None:
        # Never persist a fallback session id nor reuse the stale primary session (epic 3d2a411e, D3/RF-05).
        idea.agent_session_id = None
    elif session_id:
        idea.agent_session_id = session_id
    idea.touch()
    await session.flush()


async def _add_agent_reply(
    session: AsyncSession,
    idea: DiscoverIdea,
    turn: DiscoverTurn,
    output: str,
    *,
    fail_on_invalid_json: bool = False,
) -> str | None:
    envelope = parse_envelope(output, DiscoverTurnKind.CHAT)
    if envelope is None and looks_like_json_attempt(output):
        ident, model_id = await _turn_agent_model(session, turn)
        envelope = await discover_envelope.normalize_discover_envelope(
            session,
            output,
            DiscoverTurnKind.CHAT,
            project_id=idea.project_id,
            epic_id=idea.epic_id,
            agent_model_identifier=ident,
            agent_model_id=model_id,
        )
        if envelope is not None:
            turn.envelope_normalized = True
        elif fail_on_invalid_json:
            return INVALID_CHAT_REPLY
    if isinstance(envelope, QuestionsEnvelope):
        await add_message(
            session,
            idea,
            author=DiscoverAuthor.AGENT,
            kind=DiscoverMessageKind.QUESTIONS,
            body=envelope.text.strip() if envelope.text and envelope.text.strip() else None,
            payload={"questions": [q.model_dump(mode="json") for q in envelope.questions], "answered": False},
            turn_id=turn.id,
        )
        return None
    text = envelope.text if isinstance(envelope, TextEnvelope) else output
    await add_message(
        session, idea, author=DiscoverAuthor.AGENT, kind=DiscoverMessageKind.TEXT, body=text, turn_id=turn.id
    )
    return None


# ---------- reads ----------


def turn_read(turn: DiscoverTurn) -> IdeaTurnRead:
    snapshot = turn.agent_snapshot or {}
    return IdeaTurnRead(
        id=turn.id,
        kind=turn.kind,
        status=turn.status,
        agent_name=snapshot.get("name"),
        # The effort persisted with the turn (D11): never read from the agent, which may have changed since.
        effort=snapshot.get("effort"),
        started_at=turn.started_at,
        finished_at=turn.finished_at,
    )


def idea_summary(idea: DiscoverIdea) -> IdeaSummary:
    return IdeaSummary(
        id=idea.id,
        project_id=idea.project_id,
        title=idea.title,
        status=idea.status,
        created_at=idea.created_at,
        updated_at=idea.updated_at,
        epic_id=idea.epic_id,
        has_active_turn=idea.active_turn_id is not None,
    )


def idea_draft(idea: DiscoverIdea) -> IdeaDraft | None:
    if idea.draft_prd is None or idea.drafted_at is None:
        return None
    return IdeaDraft(
        title=idea.draft_title or "",
        objective=idea.draft_objective or "",
        prd=idea.draft_prd,
        drafted_at=idea.drafted_at,
    )


async def _can_expose_retry(
    session: AsyncSession, idea: DiscoverIdea, active: DiscoverTurn | None, latest: DiscoverTurn | None
) -> bool:
    """Whether `latest` can be retried from the UI given the conversation's current editability."""
    if active is not None or idea.status != IdeaStatus.REFINING or not is_retryable_turn(latest):
        return False
    if await pending_questions(session, idea.id) is not None:
        return False
    if idea.kind == IdeaKind.TECHNICAL:
        from app.services import epic_technical  # deferred: it imports this module

        return await epic_technical.is_conversation_editable(session, idea)
    return True


async def context_read(session: AsyncSession, idea_id: uuid.UUID) -> IdeaContextRead:
    """The files and links of the idea's context, in the order they were attached, and how much of each limit they use.

    Metadata only: `DiscoverIdeaFile.content` is deferred and raising, so it can never be loaded by accident (D2)."""
    rows = (
        await session.execute(
            select(DiscoverIdeaFile, User)
            .outerjoin(User, User.id == DiscoverIdeaFile.created_by_id)
            .where(DiscoverIdeaFile.idea_id == idea_id)
            .order_by(DiscoverIdeaFile.created_at, DiscoverIdeaFile.id)
        )
    ).all()
    files = [
        IdeaFileRead(
            id=file.id,
            name=file.name,
            char_count=file.char_count,
            byte_size=file.byte_size,
            created_by=UserRef.model_validate(author) if author is not None else None,
            created_at=file.created_at,
        )
        for file, author in rows
    ]
    link_rows = (
        await session.execute(
            select(DiscoverIdeaLink, User)
            .outerjoin(User, User.id == DiscoverIdeaLink.created_by_id)
            .where(DiscoverIdeaLink.idea_id == idea_id)
            .order_by(DiscoverIdeaLink.created_at, DiscoverIdeaLink.id)
        )
    ).all()
    links = [
        IdeaLinkRead(
            id=link.id,
            url=link.url,
            title=link.title,
            description=link.description,
            created_by=UserRef.model_validate(author) if author is not None else None,
            created_at=link.created_at,
        )
        for link, author in link_rows
    ]
    return IdeaContextRead(
        files=files,
        links=links,
        limits=ContextLimits(
            files=ContextLimit(used=len(files), max=IDEA_FILES_MAX),
            chars=ContextLimit(used=sum(f.char_count for f in files), max=IDEA_CONTEXT_CHARS_MAX),
            links=ContextLimit(used=len(links), max=IDEA_LINKS_MAX),
        ),
    )


async def get_idea_read(session: AsyncSession, idea_id: uuid.UUID) -> IdeaRead:
    """The idea with its ordered messages, active turn and draft (GET /ideas/{id})."""
    idea = await get_idea(session, idea_id)
    messages: Sequence[DiscoverMessage] = await list_messages(session, idea.id)
    active = await session.get(DiscoverTurn, idea.active_turn_id) if idea.active_turn_id else None
    latest = await latest_turn(session, idea.id) if active is None and idea.status == IdeaStatus.REFINING else None
    can_retry = await _can_expose_retry(session, idea, active, latest)
    return IdeaRead(
        **idea_summary(idea).model_dump(),
        initial_text=idea.initial_text,
        messages=[IdeaMessageRead.model_validate(m) for m in messages],
        active_turn=turn_read(active) if active is not None else None,
        draft=idea_draft(idea),
        closed_at=idea.closed_at,
        discarded_at=idea.discarded_at,
        started_at=idea.started_at,
        context_revision=idea.context_revision,
        context=await context_read(session, idea.id),
        retry_turn_id=latest.id if can_retry and latest is not None else None,
    )


async def list_ideas(
    session: AsyncSession,
    project_id: uuid.UUID,
    status: Sequence[IdeaStatus] | None = None,
    limit: int = 50,
    offset: int = 0,
    q: str | None = None,
) -> IdeaPage:
    """The project's ideas, most recent activity first (GET /projects/{pid}/ideas).

    `total` counts the ideas that meet the filters and `project_total` the project's product ideas without
    them, both from one count (D2). Technical conversations belong to their epic, not to the Discover list
    (feature 029), so they are in neither."""
    scope = (DiscoverIdea.project_id == project_id, DiscoverIdea.kind == IdeaKind.PRODUCT)
    filters: list[ColumnElement[bool]] = []
    # No status or all four is the same as no filter.
    if status and set(status) != set(IdeaStatus):
        filters.append(DiscoverIdea.status.in_(set(status)))
    term = normalize_search_text(q.strip()) if q else ""
    if len(term) > IDEA_TITLE_MAX:
        # No title is longer than the column: no need to hand the database a huge pattern (D16).
        filters.append(false())
    elif term:
        filters.append(contains_folded(DiscoverIdea.title, term))
    rows = (
        await session.scalars(
            select(DiscoverIdea)
            .where(*scope, *filters)
            .order_by(DiscoverIdea.updated_at.desc(), DiscoverIdea.id)
            .offset(offset)
            .limit(limit + 1)
        )
    ).all()
    counts = (
        await session.execute(
            select(
                func.count(),
                func.coalesce(func.sum(case((and_(true(), *filters), 1), else_=0)), 0),
            ).where(*scope)
        )
    ).one()
    project_total, total = int(counts[0]), int(counts[1])
    return IdeaPage(
        items=[idea_summary(idea) for idea in rows[:limit]],
        next_offset=offset + limit if len(rows) > limit else None,
        total=total,
        project_total=project_total,
    )


# ---------- restart (recomeçar conversas, D2/D5) ----------

RESTARTABLE_KINDS = (DiscoverMessageKind.TEXT, DiscoverMessageKind.QUESTIONS)


async def _reopenable_epic(session: AsyncSession, idea: DiscoverIdea) -> Epic:
    """The epic a closed product idea was confirmed into, locked, when its product conversation can be
    reopened (recomeçar conversas, D7): an active epic in planning, its product not in review yet and no
    technical turn running. Anything else is a conflict."""
    # Deferred: epic_archive and epic_technical import the orchestrator, which imports this module.
    from app.services import epic_technical
    from app.services.epic_archive import ensure_active, ensure_product_not_in_review

    epic = await session.scalar(
        select(Epic).where(Epic.id == idea.epic_id).with_for_update().execution_options(populate_existing=True)
    )
    if epic is None:
        raise NotFoundError("Epic not found")
    ensure_active(epic)
    if epic.status != EpicStatus.PLANNING:
        raise EpicStateError("Só é possível reabrir o produto de um épico em planejamento")
    ensure_product_not_in_review(epic)
    technical = await epic_technical.conversation(session, epic.id)
    if technical is not None and technical.active_turn_id is not None:
        raise TurnInProgressError("O agente do refinamento técnico ainda está respondendo")
    return epic


async def _check_restartable_idea(session: AsyncSession, idea: DiscoverIdea) -> Epic | None:
    """A product idea in refinement can restart; one confirmed into an epic reopens it (returned). A reopened
    idea (refining, with its epic's product in review) restarts like any other. A technical conversation
    restarts while its epic is in planning, with the product not in review (RF-13); its epic is returned."""
    # Deferred: epic_archive and epic_technical import the orchestrator, which imports this module.
    from app.services import epic_technical
    from app.services.epic_archive import ensure_active

    if idea.kind == IdeaKind.TECHNICAL:
        check_refining(idea)
        return await epic_technical.restartable_epic(session, idea)
    if idea.kind == IdeaKind.PRODUCT and idea.status == IdeaStatus.CLOSED and idea.epic_id is not None:
        return await _reopenable_epic(session, idea)
    check_refining(idea)
    if idea.kind != IdeaKind.PRODUCT:
        raise MessageNotRestartableError("Só ideias de produto em refinamento podem ser recomeçadas por aqui")
    if idea.epic_id is not None:
        epic = await session.get(Epic, idea.epic_id)
        if epic is None or epic.product_review_at is None:
            raise MessageNotRestartableError("Só ideias de produto em refinamento podem ser recomeçadas por aqui")
        ensure_active(epic)
    return None


async def restartable_message(
    session: AsyncSession, idea: DiscoverIdea, message_id: uuid.UUID
) -> tuple[DiscoverMessage, Epic | None]:
    """The agent reply an idea can restart from, and the epic the restart reopens (product) or reverts
    (technical), if any; shared by the preview and the restart.

    A discarded idea, or the epic of a closed one that cannot be reopened, is a conflict; anything else that
    cannot be restarted is a validation error.
    """
    epic = await _check_restartable_idea(session, idea)
    message = await session.get(DiscoverMessage, message_id)
    if message is None:
        raise NotFoundError("Mensagem não encontrada")
    if message.idea_id != idea.id:
        raise MessageNotRestartableError("A mensagem não pertence a esta ideia")
    if message.author != DiscoverAuthor.AGENT or message.kind not in RESTARTABLE_KINDS:
        raise MessageNotRestartableError("Só é possível recomeçar a partir de uma resposta do agente")
    if message.archived_at is not None:
        raise MessageNotRestartableError("A mensagem já foi descartada por outro recomeço")
    return message, epic


async def _draft_source_seq(session: AsyncSession, idea: DiscoverIdea) -> int | None:
    """The seq of the prd_status message of the close turn that produced the current draft."""
    return await session.scalar(
        select(DiscoverMessage.seq)
        .join(DiscoverTurn, DiscoverTurn.trigger_message_id == DiscoverMessage.id)
        .where(
            DiscoverTurn.idea_id == idea.id,
            DiscoverTurn.kind == DiscoverTurnKind.CLOSE,
            DiscoverTurn.status == DiscoverTurnStatus.SUCCEEDED,
        )
        .order_by(DiscoverTurn.finished_at.desc())
        .limit(1)
    )


async def restart_impact(
    session: AsyncSession, idea: DiscoverIdea, message: DiscoverMessage, epic: Epic | None = None
) -> RestartPreview:
    """What restarting from `message` discards: it and every active message after it, and the draft when
    it was generated after the cut (a draft whose close turn cannot be found is discarded too). With `epic`,
    a product restart also reopens the product, and a technical one reverts the rounds closed since the
    message's round began and the decisions they changed (D9)."""
    messages_count = await session.scalar(
        active(select(func.count()).select_from(DiscoverMessage)).where(
            DiscoverMessage.idea_id == idea.id, DiscoverMessage.seq >= message.seq
        )
    )
    draft_discarded = False
    if idea.draft_prd is not None:
        source = await _draft_source_seq(session, idea)
        draft_discarded = source is None or source > message.seq
    rounds_reverted: list[int] = []
    decisions_reverted: list[str] = []
    if idea.kind == IdeaKind.TECHNICAL and epic is not None:
        from app.services import epic_technical  # deferred: it imports this module

        round_ = await epic_technical.round_of(session, epic, message.created_at)
        rounds_reverted, decisions_reverted = await epic_technical.revert_impact(session, epic, round_)
    return RestartPreview(
        message_id=message.id,
        messages_count=messages_count or 0,
        draft_discarded=draft_discarded,
        reopens_product=idea.kind == IdeaKind.PRODUCT and epic is not None,
        rounds_reverted=rounds_reverted,
        decisions_reverted=decisions_reverted,
    )


async def restart_preview(session: AsyncSession, idea_id: uuid.UUID, message_id: uuid.UUID) -> RestartPreview:
    idea = await get_idea(session, idea_id)
    message, epic = await restartable_message(session, idea, message_id)
    return await restart_impact(session, idea, message, epic)


# ---------- operations (contracts/discover-api.md) ----------
#
# Each one commits, then dispatches the new turn (which also broadcasts DISCOVER_UPDATED) or broadcasts,
# and returns the idea as GET /ideas/{id} does.


async def _dispatch(session: AsyncSession, idea: DiscoverIdea, turn: DiscoverTurn) -> IdeaRead:
    await session.commit()
    await orchestrator().dispatch_discover_turn(session, idea, turn)
    return await get_idea_read(session, idea.id)


async def _broadcast(session: AsyncSession, idea: DiscoverIdea) -> IdeaRead:
    await session.commit()
    await orchestrator().broadcast_idea(idea.project_id, idea.id, await active_turn_status(session, idea))
    return await get_idea_read(session, idea.id)


async def create_idea(
    session: AsyncSession, project_id: uuid.UUID, text: str, user_id: uuid.UUID | None = None
) -> IdeaRead:
    """Registers an idea `awaiting` its refinement: no message, turn, agent or runner involved (D1)."""
    await project_service.get_project(session, project_id)
    idea = DiscoverIdea(
        project_id=project_id,
        title=idea_title(text),
        initial_text=text,
        status=IdeaStatus.AWAITING,
        created_by_id=user_id,
    )
    session.add(idea)
    await session.flush()
    return await _broadcast(session, idea)


def bump_revision(idea: DiscoverIdea) -> None:
    """Every change to what the idea says before it starts (text, context) bumps this revision (D6).

    A concurrent edit or start carries the revision it read and is refused when it is stale. Does not touch
    `updated_at` nor commit: the caller does, under the idea's lock."""
    idea.context_revision += 1


def check_revision(idea: DiscoverIdea, expected_revision: int) -> None:
    """Refuses (`idea_changed`) a write that read the idea before its text or context changed (D6, D13)."""
    if idea.context_revision != expected_revision:
        logger.info(
            "discover.idea_changed idea=%s expected_revision=%s current_revision=%s",
            idea.id,
            expected_revision,
            idea.context_revision,
        )
        raise IdeaChangedError("A ideia foi alterada por outra pessoa: confira o texto atual")


async def update_idea_text(
    session: AsyncSession, idea_id: uuid.UUID, text: str, expected_revision: int
) -> IdeaRead:
    """Rewrites the text of an `awaiting` idea unless someone changed it first (D6).

    The title is set once, at registration: editing the text never touches it (D1).
    Any user may edit: the idea belongs to the project, not to who registered it."""
    idea = await lock_idea(session, idea_id)
    check_product(idea)
    if idea.status == IdeaStatus.REFINING:
        raise IdeaAlreadyStartedError("O refinamento já começou: o texto da ideia não pode mais ser editado")
    if idea.status != IdeaStatus.AWAITING:
        raise IdeaNotRefiningError("A ideia está encerrada e é somente leitura")
    check_revision(idea, expected_revision)
    if text == idea.initial_text:
        return await get_idea_read(session, idea.id)
    idea.initial_text = text
    bump_revision(idea)
    idea.touch()
    return await _broadcast(session, idea)


IDEA_TITLE_EMPTY_MESSAGE = "O título não pode ficar vazio"
IDEA_TITLE_LONG_MESSAGE = f"O título pode ter no máximo {IDEA_TITLE_MAX} caracteres"
IDEA_TITLE_CONTROL_MESSAGE = "O título não pode ter caracteres de controle"
_TITLE_LINE_BREAKS = re.compile(r"[\r\n\t]+")


def normalize_idea_title(value: str) -> str:
    """The title as it is stored (D4): each run of line breaks and tabs becomes one space, the ends are trimmed.

    Other control characters (category Cc), an empty result and more than `IDEA_TITLE_MAX` code points are
    refused with `IdeaTitleInvalidError`; nothing is cut and inner spaces are kept."""
    spaced = _TITLE_LINE_BREAKS.sub(" ", value)
    # Before trimming: `str.strip` would swallow control characters such as U+001F or U+0085 at the ends.
    if any(unicodedata.category(char) == "Cc" for char in spaced):
        raise IdeaTitleInvalidError(IDEA_TITLE_CONTROL_MESSAGE, "control")
    title = spaced.strip()
    if not title:
        raise IdeaTitleInvalidError(IDEA_TITLE_EMPTY_MESSAGE, "empty")
    if len(title) > IDEA_TITLE_MAX:
        raise IdeaTitleInvalidError(IDEA_TITLE_LONG_MESSAGE, "too_long")
    return title


IDEA_TITLE_CHANGED_MESSAGE = "O título da ideia foi alterado por outra pessoa: confira o título atual"


async def update_idea_title(
    session: AsyncSession,
    idea_id: uuid.UUID,
    title: str,
    expected_title: str,
    user_id: uuid.UUID | None = None,
    channel: str = "web",
) -> IdeaRead:
    """Adjusts the title of an `awaiting` or `refining` idea (D2, D3, D4).

    Checked under the lock, in order: technical conversation, status, the new title, no change (200 without
    effect) and `expected_title` against the stored one. Only the title and `updated_at` change: no revision
    bump, message or turn, and nothing is dispatched. Any user may adjust it.

    The logs carry the idea, the user and the channel (`web` or `assistant`), never the title, the text or
    `expected_title` (D9)."""
    idea = await lock_idea(session, idea_id)
    if idea.kind != IdeaKind.PRODUCT:
        _log_title_rejected(idea, user_id, channel, TechnicalConversationError.code, "technical_conversation")
        raise TechnicalConversationError("A conversa técnica não tem o título ajustado: ele vem do épico")
    if idea.status not in (IdeaStatus.AWAITING, IdeaStatus.REFINING):
        _log_title_rejected(idea, user_id, channel, IdeaNotRefiningError.code, idea.status.value)
        raise IdeaNotRefiningError("A ideia está encerrada e é somente leitura")
    try:
        new_title = normalize_idea_title(title)
    except IdeaTitleInvalidError as error:
        _log_title_rejected(idea, user_id, channel, error.code, error.reason)
        raise
    if new_title == idea.title:
        logger.info("discover.title_unchanged idea=%s user=%s channel=%s", idea.id, user_id, channel)
        return await get_idea_read(session, idea.id)
    if expected_title != idea.title:
        logger.info("discover.title_conflict idea=%s user=%s channel=%s", idea.id, user_id, channel)
        raise IdeaTitleChangedError(IDEA_TITLE_CHANGED_MESSAGE, current_title=idea.title)
    idea.title = new_title
    idea.touch()
    logger.info("discover.title_updated idea=%s user=%s channel=%s", idea.id, user_id, channel)
    return await _broadcast(session, idea)


def _log_title_rejected(idea: DiscoverIdea, user_id: uuid.UUID | None, channel: str, code: str, reason: str) -> None:
    logger.info(
        "discover.title_rejected idea=%s user=%s channel=%s code=%s reason=%s", idea.id, user_id, channel, code, reason
    )


def check_context_editable(idea: DiscoverIdea) -> None:
    """The context only changes while the idea is `awaiting` (D1): afterwards it is what the agent was given."""
    check_product(idea)
    if idea.status in (IdeaStatus.REFINING, IdeaStatus.CLOSED):
        raise IdeaAlreadyStartedError("O refinamento já começou: o contexto da ideia não pode mais ser alterado")
    if idea.status != IdeaStatus.AWAITING:
        raise IdeaNotRefiningError("A ideia está encerrada e é somente leitura")


async def has_idea_context(session: AsyncSession, idea: DiscoverIdea) -> bool:
    """A product idea with at least one file or link: the agent gets `idea_context` in every turn (D14)."""
    if idea.kind != IdeaKind.PRODUCT:
        return False
    files = select(DiscoverIdeaFile.id).where(DiscoverIdeaFile.idea_id == idea.id)
    links = select(DiscoverIdeaLink.id).where(DiscoverIdeaLink.idea_id == idea.id)
    return bool(await session.scalar(select(files.exists() | links.exists())))


async def add_context_message(session: AsyncSession, idea: DiscoverIdea) -> DiscoverMessage | None:
    """The discreet system line saying what was read of the idea's context (D9), or None without files and links.

    Metadata only, by explicit columns: `DiscoverIdeaFile.content` is never loaded here nor stored in the
    message. Files and links come in `(created_at, id)`, the order the confirmation showed (D13)."""
    if idea.kind != IdeaKind.PRODUCT:
        return None
    files = (
        await session.execute(
            select(DiscoverIdeaFile.id, DiscoverIdeaFile.name, DiscoverIdeaFile.char_count)
            .where(DiscoverIdeaFile.idea_id == idea.id)
            .order_by(DiscoverIdeaFile.created_at, DiscoverIdeaFile.id)
        )
    ).all()
    links = (
        await session.execute(
            select(DiscoverIdeaLink.id, DiscoverIdeaLink.url, DiscoverIdeaLink.title)
            .where(DiscoverIdeaLink.idea_id == idea.id)
            .order_by(DiscoverIdeaLink.created_at, DiscoverIdeaLink.id)
        )
    ).all()
    if not files and not links:
        return None
    return await add_message(
        session,
        idea,
        author=DiscoverAuthor.SYSTEM,
        kind=DiscoverMessageKind.CONTEXT,
        body=discover_context.context_read_summary(len(files), len(links)),
        payload={
            "files": [{"id": str(f.id), "name": f.name, "char_count": f.char_count} for f in files],
            "links": [{"id": str(link.id), "url": link.url, "title": link.title} for link in links],
        },
    )


async def idea_context_text(session: AsyncSession, idea: DiscoverIdea) -> str | None:
    """DISCOVER_DISPATCH.idea_context: the rendered files and links, or None for a technical conversation and
    for an idea without context. The only reader of `DiscoverIdeaFile.content` besides the file endpoint; files
    and links come in `(created_at, id)`, the order the confirmation showed (D13)."""
    if not await has_idea_context(session, idea):
        return None
    files = (
        await session.scalars(
            select(DiscoverIdeaFile)
            .options(undefer(DiscoverIdeaFile.content))
            .where(DiscoverIdeaFile.idea_id == idea.id)
            .order_by(DiscoverIdeaFile.created_at, DiscoverIdeaFile.id)
        )
    ).all()
    links = (
        await session.scalars(
            select(DiscoverIdeaLink)
            .where(DiscoverIdeaLink.idea_id == idea.id)
            .order_by(DiscoverIdeaLink.created_at, DiscoverIdeaLink.id)
        )
    ).all()
    return discover_context.render_idea_context(files, links)


async def context_usage(session: AsyncSession, idea_id: uuid.UUID) -> discover_context.ContextUsage:
    rows = (
        await session.execute(
            select(DiscoverIdeaFile.name_key, DiscoverIdeaFile.char_count).where(DiscoverIdeaFile.idea_id == idea_id)
        )
    ).all()
    return discover_context.ContextUsage({key for key, _ in rows}, len(rows), sum(chars for _, chars in rows))


async def add_idea_files(
    session: AsyncSession, idea_id: uuid.UUID, files: list[tuple[str, str]], user_id: uuid.UUID | None = None
) -> IdeaFilesAdded:
    """Attaches the valid files of the batch to an `awaiting` idea and reports the others (D4, D5).

    Each file is checked on its own, against the context as the files accepted before it left it; the idea
    changes (one revision bump, one broadcast) only when at least one file was taken. Neither the name nor
    the content of a file reaches the log."""
    idea = await lock_idea(session, idea_id)
    check_context_editable(idea)
    accepted, rejected = discover_context.validate_files(files, await context_usage(session, idea.id))
    for refusal in rejected:
        logger.info("discover.context_rejected idea=%s kind=file code=%s", idea.id, refusal.code)
    rejections = [IdeaFileRejection(name=r.name, code=r.code, message=r.message) for r in rejected]
    if not accepted:
        return IdeaFilesAdded(idea=await get_idea_read(session, idea.id), rejected=rejections)
    created = utcnow()
    for file in accepted:
        session.add(
            DiscoverIdeaFile(
                id=uuid.uuid4(),
                idea_id=idea.id,
                name=file.name,
                name_key=file.name_key,
                content=file.content,
                char_count=file.char_count,
                byte_size=file.byte_size,
                created_by_id=user_id,
                created_at=created,
            )
        )
        # Strictly increasing, so the files keep the order of the batch.
        created += timedelta(microseconds=1)
    bump_revision(idea)
    idea.touch()
    return IdeaFilesAdded(idea=await _broadcast(session, idea), rejected=rejections)


async def add_idea_link(
    session: AsyncSession,
    idea_id: uuid.UUID,
    url: str,
    title: str | None,
    description: str | None,
    user_id: uuid.UUID | None = None,
) -> IdeaRead:
    """Attaches a reference link to an `awaiting` idea (D5): one revision bump and one broadcast.

    The address is only stored, never opened (no DNS lookup, no request). A refusal is logged with its code,
    never with the address, title or description."""
    idea = await lock_idea(session, idea_id)
    check_context_editable(idea)
    rows = (
        await session.execute(select(DiscoverIdeaLink.url_key).where(DiscoverIdeaLink.idea_id == idea.id))
    ).scalars().all()
    try:
        link = discover_context.validate_link(url, title, description, set(rows), len(rows))
    except DomainError as refusal:
        logger.info("discover.context_rejected idea=%s kind=link code=%s", idea.id, refusal.code)
        raise
    session.add(
        DiscoverIdeaLink(
            id=uuid.uuid4(),
            idea_id=idea.id,
            url=link.url,
            url_key=link.url_key,
            title=link.title,
            description=link.description,
            created_by_id=user_id,
            created_at=utcnow(),
        )
    )
    bump_revision(idea)
    idea.touch()
    return await _broadcast(session, idea)


async def remove_idea_link(session: AsyncSession, idea_id: uuid.UUID, link_id: uuid.UUID) -> IdeaRead:
    """Removes a link of an `awaiting` idea (D5), whoever attached it: the context belongs to the project."""
    idea = await lock_idea(session, idea_id)
    check_context_editable(idea)
    link = await session.scalar(
        select(DiscoverIdeaLink).where(DiscoverIdeaLink.id == link_id, DiscoverIdeaLink.idea_id == idea.id)
    )
    if link is None:
        raise NotFoundError("Link não encontrado")
    await session.delete(link)
    bump_revision(idea)
    idea.touch()
    return await _broadcast(session, idea)


async def list_turn_fallbacks(session: AsyncSession, idea_id: uuid.UUID) -> list[IdeaTurnFallbackItem]:
    """Fallback metadata of the idea's turns that triggered fallback, omitting usage, cost and logs (D6)."""
    idea = await get_idea(session, idea_id)
    turns = (
        await session.scalars(
            select(DiscoverTurn)
            .where(DiscoverTurn.idea_id == idea.id, DiscoverTurn.fallback_info.is_not(None))
            .order_by(DiscoverTurn.started_at, DiscoverTurn.id)
        )
    ).all()
    items: list[IdeaTurnFallbackItem] = []
    for turn in turns:
        if isinstance(turn.fallback_info, dict):
            items.append(IdeaTurnFallbackItem.model_validate({"turn_id": turn.id, **turn.fallback_info}))
    return items


async def get_turn_fallback_logs(
    session: AsyncSession, idea_id: uuid.UUID, turn_id: uuid.UUID
) -> FallbackLogsRead:
    """Redacted tail logs (up to 256 KB) of a turn's failed primary attempt, loaded on demand (D6)."""
    idea = await get_idea(session, idea_id)
    turn = await session.scalar(
        select(DiscoverTurn)
        .options(undefer(DiscoverTurn.fallback_primary_logs))
        .where(DiscoverTurn.id == turn_id, DiscoverTurn.idea_id == idea.id)
    )
    if turn is None or turn.fallback_primary_logs is None:
        raise NotFoundError("Fallback logs not found")
    info = turn.fallback_info if isinstance(turn.fallback_info, dict) else {}
    return FallbackLogsRead(
        logs=turn.fallback_primary_logs,
        truncated=bool(info.get("primary_logs_truncated", False)),
    )


async def get_idea_file(session: AsyncSession, idea_id: uuid.UUID, file_id: uuid.UUID) -> IdeaFileContentRead:
    """A file of the idea's context with its content, at any stage of the idea (D3).

    The content is the one deferred column, asked for here and only here; a file of another idea is a 404.
    Nothing about the file reaches the log."""
    idea = await get_idea(session, idea_id)
    row = (
        await session.execute(
            select(DiscoverIdeaFile, User)
            .options(undefer(DiscoverIdeaFile.content))
            .outerjoin(User, User.id == DiscoverIdeaFile.created_by_id)
            .where(DiscoverIdeaFile.id == file_id, DiscoverIdeaFile.idea_id == idea.id)
        )
    ).first()
    if row is None:
        raise NotFoundError("Arquivo não encontrado")
    file, author = row
    return IdeaFileContentRead(
        id=file.id,
        name=file.name,
        char_count=file.char_count,
        byte_size=file.byte_size,
        created_by=UserRef.model_validate(author) if author is not None else None,
        created_at=file.created_at,
        content=file.content,
    )


async def delete_idea_file(session: AsyncSession, idea_id: uuid.UUID, file_id: uuid.UUID) -> IdeaRead:
    """Takes a file out of the context of an `awaiting` idea, which frees its room in the limits (D3).

    Under the idea's lock, so it serializes with an upload and with the start. A file already deleted (or of
    another idea) is a 404. Only the ids reach the log, never the name or the content."""
    idea = await lock_idea(session, idea_id)
    check_context_editable(idea)
    deleted = await session.execute(
        delete(DiscoverIdeaFile).where(DiscoverIdeaFile.id == file_id, DiscoverIdeaFile.idea_id == idea.id)
    )
    if cast(CursorResult[Any], deleted).rowcount == 0:
        raise NotFoundError("Arquivo não encontrado")
    bump_revision(idea)
    idea.touch()
    logger.info("discover.context_file_deleted idea=%s file=%s", idea.id, file_id)
    return await _broadcast(session, idea)


async def start_refinement(
    session: AsyncSession, idea_id: uuid.UUID, expected_revision: int, user_id: uuid.UUID | None = None
) -> IdeaRead:
    """Starts the refinement of an `awaiting` idea: the only way the agent is triggered (D7).

    Under the idea's lock the guards run before any write, so a refusal leaves the idea `awaiting` and intact:
    the stage, the revision the confirmation summarized, then the agent, the runner and the protocol. Afterwards
    the idea is `refining`, its text is the user's first message, followed by a discreet system line with what
    was read of the context (D9; none without context), and a chat turn runs on the runners of who started it.
    The context itself is not touched: it stays what the confirmation showed. A failure after the commit
    follows the failed-turn path (**Tentar novamente**), as any turn does."""
    idea = await lock_idea(session, idea_id)
    check_product(idea)
    if idea.status in (IdeaStatus.REFINING, IdeaStatus.CLOSED):
        raise IdeaAlreadyStartedError("O refinamento já começou: outra pessoa iniciou antes")
    if idea.status != IdeaStatus.AWAITING:
        raise IdeaNotRefiningError("A ideia está encerrada e é somente leitura")
    check_revision(idea, expected_revision)
    step = await check_discover_ready(
        session,
        idea.project_id,
        idea.kind,
        requested_by=user_id,
        with_context=await has_idea_context(session, idea),
    )
    idea.status = IdeaStatus.REFINING
    idea.started_at = utcnow()
    idea.started_by_id = user_id
    message = await add_message(
        session, idea, author=DiscoverAuthor.USER, kind=DiscoverMessageKind.TEXT, body=idea.initial_text
    )
    await add_context_message(session, idea)
    turn = await start_turn(session, idea, DiscoverTurnKind.CHAT, message, step, user_id)
    logger.info("discover.refinement_started idea=%s user=%s", idea.id, user_id)
    return await _dispatch(session, idea, turn)


async def send_message(
    session: AsyncSession, idea_id: uuid.UUID, text: str, user_id: uuid.UUID | None = None
) -> IdeaRead:
    idea = await lock_idea(session, idea_id)
    step = await check_can_start_turn(session, idea, requested_by=user_id)
    message = await add_message(session, idea, author=DiscoverAuthor.USER, kind=DiscoverMessageKind.TEXT, body=text)
    turn = await start_turn(session, idea, DiscoverTurnKind.CHAT, message, step, user_id)
    return await _dispatch(session, idea, turn)


def _validate_answers(questions: list[DiscoverQuestion], answers: list[DiscoverAnswer]) -> list[DiscoverAnswer]:
    """One answer per question, with known labels, a single label on single-select questions and
    something chosen or written ("Outro"). Returns them ordered by index, `other` stripped."""
    errors: list[dict[str, Any]] = []
    by_index: dict[int, DiscoverAnswer] = {}
    for i, answer in enumerate(answers):
        loc = ["body", "answers", i]
        if answer.index >= len(questions) or answer.index in by_index:
            errors.append({"loc": [*loc, "index"], "msg": "unknown or repeated question index"})
            continue
        by_index[answer.index] = answer
        question = questions[answer.index]
        labels = {option.label for option in question.options}
        other = (answer.other or "").strip()
        if not answer.selected and not other:
            errors.append({"loc": loc, "msg": "choose an option or write an answer"})
        if any(label not in labels for label in answer.selected):
            errors.append({"loc": [*loc, "selected"], "msg": "unknown option"})
        if not question.multiSelect and len(answer.selected) > 1:
            errors.append({"loc": [*loc, "selected"], "msg": "this question accepts a single option"})
    missing = [i for i in range(len(questions)) if i not in by_index]
    if missing:
        errors.append({"loc": ["body", "answers"], "msg": f"unanswered questions: {missing}"})
    if errors:
        raise AnswersInvalidError("Respostas inválidas para as perguntas pendentes", errors=errors)
    return [
        by_index[i].model_copy(update={"other": (by_index[i].other or "").strip() or None})
        for i in range(len(questions))
    ]


async def answer_questions(
    session: AsyncSession,
    idea_id: uuid.UUID,
    question_message_id: uuid.UUID,
    answers: list[DiscoverAnswer],
    user_id: uuid.UUID | None = None,
) -> IdeaRead:
    """Answers the pending questions card: the card becomes answered and the rendered answers start a turn (R8)."""
    idea = await lock_idea(session, idea_id)
    step = await check_can_start_turn(session, idea, answering=True, requested_by=user_id)
    card = await pending_questions(session, idea.id)
    if card is None or card.id != question_message_id:
        raise AnswersInvalidError(
            "As respostas devem ser para as perguntas pendentes mais recentes",
            errors=[{"loc": ["body", "question_message_id"], "msg": "not the pending questions card"}],
        )
    questions = [DiscoverQuestion.model_validate(q) for q in (card.payload or {}).get("questions", [])]
    ordered = _validate_answers(questions, answers)
    card.payload = {**(card.payload or {}), "answered": True}
    message = await add_message(
        session,
        idea,
        author=DiscoverAuthor.USER,
        kind=DiscoverMessageKind.ANSWERS,
        body=render_answers(questions, ordered),
        payload={
            "question_message_id": str(card.id),
            "answers": [a.model_dump(mode="json") for a in ordered],
        },
    )
    turn = await start_turn(session, idea, DiscoverTurnKind.CHAT, message, step, user_id)
    return await _dispatch(session, idea, turn)


async def retry_message(
    session: AsyncSession, idea_id: uuid.UUID, message_id: uuid.UUID, user_id: uuid.UUID | None = None
) -> IdeaRead:
    """Sends the last user message again when its turn failed: a new turn, the same message."""
    idea = await lock_idea(session, idea_id)
    message = await session.get(DiscoverMessage, message_id)
    if message is None or message.idea_id != idea.id:
        raise NotFoundError("Mensagem não encontrada")
    check_refining(idea)
    # An archived message is never the last active one, so it cannot be retried.
    last_user = await session.scalar(
        active(select(DiscoverMessage))
        .where(DiscoverMessage.idea_id == idea.id, DiscoverMessage.author == DiscoverAuthor.USER)
        .order_by(DiscoverMessage.seq.desc())
        .limit(1)
    )
    if message.state != DiscoverMessageState.FAILED or last_user is None or last_user.id != message.id:
        raise NotRetryableError("Só a última mensagem que falhou pode ser reenviada")
    step = await check_can_start_turn(session, idea, requested_by=user_id)
    message.state = DiscoverMessageState.NORMAL
    turn = await start_turn(session, idea, DiscoverTurnKind.CHAT, message, step, user_id)
    return await _dispatch(session, idea, turn)


async def latest_turn(session: AsyncSession, idea_id: uuid.UUID) -> DiscoverTurn | None:
    return await session.scalar(
        select(DiscoverTurn)
        .where(DiscoverTurn.idea_id == idea_id)
        .order_by(DiscoverTurn.started_at.desc())
        .limit(1)
    )


RETRYABLE_TURN_KINDS = (DiscoverTurnKind.CHAT, DiscoverTurnKind.CLOSE, DiscoverTurnKind.TECH_CLOSE)


def is_retryable_turn(turn: DiscoverTurn | None) -> bool:
    """A failed latest turn of chat, close or tech_close can run again; cancelled turns stay out."""
    return turn is not None and turn.status == DiscoverTurnStatus.FAILED and turn.kind in RETRYABLE_TURN_KINDS


async def retry_turn(session: AsyncSession, idea_id: uuid.UUID, turn_id: uuid.UUID) -> IdeaRead:
    """Runs the idea's latest failed turn again, preserving its kind (CHAT, CLOSE or TECH_CLOSE).

    For CHAT, reuses the same trigger message (restoring state to NORMAL). For CLOSE and TECH_CLOSE,
    creates a new `prd_status` (`generating`) trigger so `start_turn` archives the failed error and
    previous failed status row without duplicating them.
    """
    idea = await lock_idea(session, idea_id)
    turn = await session.get(DiscoverTurn, turn_id)
    if turn is None or turn.idea_id != idea.id:
        raise NotFoundError("Turno não encontrado")
    await session.refresh(turn)
    check_refining(idea)
    latest = await latest_turn(session, idea.id)
    trigger = await session.get(DiscoverMessage, turn.trigger_message_id) if turn.trigger_message_id else None
    needs_active_trigger = turn.kind == DiscoverTurnKind.CHAT
    if (
        latest is None
        or latest.id != turn.id
        or not is_retryable_turn(turn)
        or (needs_active_trigger and (trigger is None or trigger.archived_at is not None))
    ):
        raise NotRetryableError("Só o último turno de conversa que falhou pode ser tentado novamente")
    if turn.kind == DiscoverTurnKind.CLOSE:
        check_product(idea)
    # The retried turn runs on the machines of whoever triggered it, or of the idea's author on legacy rows
    # (D09): without that, a turn created with no requester would fail with NO_RUNNER.
    requester = turn.requested_by_id or idea.created_by_id
    step = await check_can_start_turn(session, idea, requested_by=requester)

    if turn.kind == DiscoverTurnKind.CHAT:
        assert trigger is not None
        trigger.state = DiscoverMessageState.NORMAL
        next_trigger = trigger
    else:
        texts = TECH_STATUS_TEXT if turn.kind == DiscoverTurnKind.TECH_CLOSE else PRD_STATUS_TEXT
        next_trigger = await add_message(
            session,
            idea,
            author=DiscoverAuthor.SYSTEM,
            kind=DiscoverMessageKind.PRD_STATUS,
            body=texts["generating"],
            payload={"status": "generating"},
        )
    retried = await start_turn(session, idea, turn.kind, next_trigger, step, requester)
    return await _dispatch(session, idea, retried)


# A technical turn can also answer the system message that starts the conversation or a review round.
TECHNICAL_TRIGGER_KINDS = (DiscoverMessageKind.TEXT, DiscoverMessageKind.REVIEW_SCOPE)


def _can_trigger(idea: DiscoverIdea) -> ColumnElement[bool]:
    """The messages a restart can ask the agent to answer again."""
    user = DiscoverMessage.author == DiscoverAuthor.USER
    if idea.kind != IdeaKind.TECHNICAL:
        return user
    system = and_(DiscoverMessage.author == DiscoverAuthor.SYSTEM, DiscoverMessage.kind.in_(TECHNICAL_TRIGGER_KINDS))
    return or_(user, system)


async def _restart_trigger(session: AsyncSession, idea: DiscoverIdea, cut: DiscoverMessage) -> DiscoverMessage:
    """The message the discarded reply answered: its turn's trigger, or else the last active message before
    the cut that can trigger a turn. An agent reply always follows one, since every chat turn starts from a
    user message or, in the technical chat, from the conversation's opening or a review round's scope (D9)."""
    turn = await session.get(DiscoverTurn, cut.turn_id) if cut.turn_id else None
    trigger = None
    if turn is not None and turn.trigger_message_id is not None:
        trigger = await session.scalar(
            active(select(DiscoverMessage)).where(
                DiscoverMessage.id == turn.trigger_message_id, DiscoverMessage.seq < cut.seq, _can_trigger(idea)
            )
        )
    if trigger is None:
        trigger = await session.scalar(
            active(select(DiscoverMessage))
            .where(DiscoverMessage.idea_id == idea.id, _can_trigger(idea), DiscoverMessage.seq < cut.seq)
            .order_by(DiscoverMessage.seq.desc())
            .limit(1)
        )
    if trigger is None:
        raise MessageNotRestartableError("Nenhuma mensagem anterior para gerar uma nova resposta")
    return trigger


async def restart_from(
    session: AsyncSession, idea_id: uuid.UUID, message_id: uuid.UUID, actor_id: uuid.UUID | None
) -> IdeaRead:
    """Discards an agent reply and everything after it, then asks the agent again (recomeçar conversas, D2).

    One transaction under the idea's lock: every check runs before anything changes, so a refused restart
    archives nothing. The messages are archived (never deleted), the session is dropped (the next turn sends
    the active transcript instead), a draft generated after the cut is cleared, and a new chat turn answers
    the message the discarded reply answered. Turns and their usage are kept.

    Restarting a product idea already confirmed into an epic in planning reopens it (D7): the idea is back
    in refinement and the epic's product in review until the new PRD is confirmed; the approved PRD stays
    in the epic meanwhile.

    Restarting the technical conversation reverts its epic to the reply's round and reopens it (D9); the
    new turn answers the same trigger, the round's review scope when the reply was its first answer.
    """
    from app.services import epic_technical  # deferred: it imports this module

    idea = await lock_idea(session, idea_id)
    cut, epic = await restartable_message(session, idea, message_id)
    if idea.active_turn_id is not None:
        raise TurnInProgressError("O agente ainda está respondendo")
    # The new turn runs on the machines of whoever restarted, or of the idea's author without an actor:
    # a turn with no requester would fail with NO_RUNNER.
    requester = actor_id or idea.created_by_id
    step = await check_discover_ready(
        session,
        idea.project_id,
        idea.kind,
        requested_by=requester,
        with_context=await has_idea_context(session, idea),
    )
    impact = await restart_impact(session, idea, cut, epic)
    trigger = await _restart_trigger(session, idea, cut)
    round_ = None
    if idea.kind == IdeaKind.TECHNICAL and epic is not None:
        round_ = await epic_technical.round_of(session, epic, cut.created_at)

    now = utcnow()
    restart = DiscoverRestart(
        id=uuid.uuid4(),
        idea_id=idea.id,
        message_id=cut.id,
        actor_id=actor_id,
        impact=impact.model_dump(mode="json", exclude={"message_id"}),
        created_at=now,
    )
    session.add(restart)
    await session.flush()
    await session.execute(
        update(DiscoverMessage)
        .where(
            DiscoverMessage.idea_id == idea.id, DiscoverMessage.seq >= cut.seq, DiscoverMessage.archived_at.is_(None)
        )
        .values(archived_at=now, restart_id=restart.id)
    )
    idea.agent_session_id = None
    if impact.draft_discarded:
        idea.draft_title = idea.draft_objective = idea.draft_prd = None
        idea.drafted_at = None
    if epic is not None and round_ is not None:
        await epic_technical.revert_to_round(session, epic, round_, restart.id)
    elif epic is not None:
        idea.status = IdeaStatus.REFINING
        idea.closed_at = None
        idea.touch()
        epic.product_review_at = now
        epic.updated_at = now
    trigger.state = DiscoverMessageState.NORMAL
    turn = await start_turn(session, idea, DiscoverTurnKind.CHAT, trigger, step, requester)
    read = await _dispatch(session, idea, turn)
    if epic is not None:
        from app.services.epic_archive import broadcast_epic  # deferred: it imports the orchestrator

        await broadcast_epic(epic)
    return read


async def interrupt_turn(session: AsyncSession, idea: DiscoverIdea, turn: DiscoverTurn) -> uuid.UUID | None:
    """Interrupts a turn of the locked `idea` that is still running or waiting for the clone. Does not commit.

    Returns the job id the caller must send to `cancel_discover_job` after committing, or None when the turn
    was waiting for the clone: no runner has it yet (D10). Raises TurnNotRunningError for any other state."""
    await session.refresh(turn)
    if turn.status not in (DiscoverTurnStatus.RUNNING, DiscoverTurnStatus.WAITING_CLONE):
        raise TurnNotRunningError("O turno não está em andamento")
    running = turn.status == DiscoverTurnStatus.RUNNING
    await finish_turn(session, idea, turn, DiscoverTurnStatus.CANCELLED)
    return turn.job_id if running else None


async def cancel_turn(session: AsyncSession, idea_id: uuid.UUID, turn_id: uuid.UUID) -> IdeaRead:
    """Interrupts the running turn at once and asks the runner to stop it; a late finish is ignored (R14).

    A turn waiting for the clone is interrupted too, without a JOB_CANCEL: no runner has it yet (D10)."""
    idea = await lock_idea(session, idea_id)
    turn = await session.get(DiscoverTurn, turn_id)
    if turn is None or turn.idea_id != idea.id:
        raise NotFoundError("Turno não encontrado")
    job_id = await interrupt_turn(session, idea, turn)
    await session.commit()
    if job_id is not None:
        await orchestrator().cancel_discover_job(idea.project_id, job_id)
    return await _broadcast(session, idea)


async def close_idea(session: AsyncSession, idea_id: uuid.UUID, user_id: uuid.UUID | None = None) -> IdeaRead:
    """Asks the agent for the PRD (a close turn); the draft lands on the idea when it finishes (R9)."""
    idea = await lock_idea(session, idea_id)
    check_product(idea)
    step = await check_can_start_turn(session, idea, requested_by=user_id)
    status = await add_message(
        session,
        idea,
        author=DiscoverAuthor.SYSTEM,
        kind=DiscoverMessageKind.PRD_STATUS,
        body=PRD_STATUS_TEXT["generating"],
        payload={"status": "generating"},
    )
    turn = await start_turn(session, idea, DiscoverTurnKind.CLOSE, status, step, user_id)
    return await _dispatch(session, idea, turn)


async def _reconfirm(
    session: AsyncSession, epic_id: uuid.UUID, data: IdeaConfirm, approved_by: uuid.UUID | None
) -> Epic:
    """The new PRD of a reopened product replaces the old one in the same epic (recomeçar conversas, D7).

    The technical epic is archived (D8) and the epic goes back to planning, without its technical approval
    nor target board, so it starts the technical refinement again. Does not commit.
    """
    # Deferred: epics imports the orchestrator, and epic_technical this module.
    from app.services import boards as board_service
    from app.services import epic_technical
    from app.services import epics as epic_service
    from app.services.epic_archive import ensure_active

    epic = await epic_service.get_epic(session, epic_id)
    ensure_active(epic)
    if epic.product_review_at is None:
        raise EpicStateError("O produto do épico não está em revisão")
    await epic_technical.archive_technical(session, epic)
    now = utcnow()
    epic.title = data.title
    epic.objective = data.objective
    epic.prd = data.prd
    epic.prd_approved_at = now
    epic.prd_approved_by_id = approved_by
    epic.product_review_at = None
    epic.approved_at = None
    epic.approved_by_id = None
    epic.approved_revision = None
    if data.board_id is not None:
        board = await board_service.resolve_board(session, epic.project_id, data.board_id)
        epic.target_board_id = board.id
    epic.status = EpicStatus.PLANNING
    epic.updated_at = now
    return epic


async def confirm_idea(
    session: AsyncSession, idea_id: uuid.UUID, data: IdeaConfirm, approved_by: uuid.UUID | None
) -> IdeaConfirmed:
    """Creates the epic from the reviewed PRD and closes the idea, in one transaction (FR-034).

    Confirming is the PRD's approval: the epic records who confirmed it (feature 029). An idea already
    linked to an epic is a reopened product: its PRD replaces the epic's (`_reconfirm`)."""
    # Deferred: epics imports the orchestrator, which imports this module.
    from app.schemas.epic import EpicCreate
    from app.services import epics as epic_service
    from app.services.epic_archive import broadcast_epic

    idea = await lock_idea(session, idea_id)
    check_product(idea)
    check_refining(idea)
    if idea.active_turn_id is not None:
        raise TurnInProgressError("O agente ainda está respondendo")
    if idea.draft_prd is None:
        raise NoDraftError("Feche a ideia para gerar o PRD antes de confirmar")
    if idea.epic_id is not None:
        epic = await _reconfirm(session, idea.epic_id, data, approved_by)
        controller_card = None
    else:
        epic, controller_card = await epic_service.build_epic_with_card(
            session,
            idea.project_id,
            EpicCreate(title=data.title, objective=data.objective, prd=data.prd, board_id=data.board_id),
            approved_by,
        )
        # No relationship links the idea to the epic, so the unit of work would not insert the epic first.
        await session.flush()
    idea.status = IdeaStatus.CLOSED
    idea.epic_id = epic.id
    idea.closed_at = utcnow()
    idea.touch()
    # The turns' usage was recorded before the epic existed: link it now, in the same transaction.
    await session.execute(
        update(UsageRecord)
        .where(UsageRecord.discover_turn_id.in_(select(DiscoverTurn.id).where(DiscoverTurn.idea_id == idea.id)))
        .values(epic_id=epic.id)
    )
    await session.commit()
    await broadcast_epic(epic)
    if controller_card is not None:
        await orchestrator().broadcast_card(controller_card)
    read = await _broadcast(session, idea)
    return IdeaConfirmed(idea=read, epic_id=epic.id)


async def discard_idea(session: AsyncSession, idea_id: uuid.UUID) -> IdeaRead:
    idea = await lock_idea(session, idea_id)
    check_product(idea)
    if idea.status != IdeaStatus.AWAITING:
        check_refining(idea)
    if idea.epic_id is not None:
        # A reopened product: discarding it would leave the epic's product in review for good (D6).
        raise EpicStateError("A ideia reaberta de um épico não pode ser descartada: confirme o PRD novo")
    if idea.active_turn_id is not None:
        raise TurnInProgressError("O agente ainda está respondendo")
    idea.status = IdeaStatus.DISCARDED
    idea.discarded_at = utcnow()
    idea.touch()
    return await _broadcast(session, idea)
