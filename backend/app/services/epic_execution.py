"""An approved epic's way to main: feature branch, ADRs, draft PR and cards (feature 029, US4), then the cards
merged into the feature branch (US5, R7–R11).

An approval queues an epic job; the orchestrator dispatches it like a card job (it takes a slot and
waits in the project's queue) and calls `on_epic_finished` with the outcome:

    prepare (first approval) ─ok─▶ generate_cards (scope all) ─ok─▶ executing
    update_adrs (re-approval, branch exists) ─ok─▶ executing
    generate_cards (scope changed, "Gerar cards para as mudanças") ─ok─▶ executing
    any failure ─▶ prepare_failed (the failed action is kept for "Tentar de novo")

The ADRs are written by the runner, not by an agent: their content comes from the approved versions.
"""

import logging
import re
import unicodedata
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import (
    CARD_GENERATION_TARGET,
    INITIAL_KEY,
    Agent,
    AgentRun,
    CardType,
    Epic,
    EpicStatus,
    FeaturePrState,
    KanbanBoard,
    PipelineScope,
    PipelineStep,
    PrepareStatus,
    Project,
    TaskCard,
    TechDecision,
    TechDecisionVersion,
    TechRound,
)
from app.models.mixins import utcnow
from app.schemas.ws_messages import EpicAdrFile, EpicDispatch, EpicFinished, EpicPullRequest
from app.services import default_agents
from app.services import boards as board_service
from app.services import discover_envelope, epic_repositories
from app.services import project_repositories as repository_service
from app.services import projects as project_service
from app.services.discover_envelope import parse_cards_envelope
from app.services.errors import (
    DiscoverAgentMissingError,
    EpicArchivedError,
    EpicCompletionBlockedError,
    EpicStateError,
    RepositoryRequiredError,
)

logger = logging.getLogger(__name__)

PREPARE = "prepare"
UPDATE_ADRS = "update_adrs"
GENERATE_CARDS = "generate_cards"
# Actions that take a slot and wait in the project's queue.
SLOT_ACTIONS = (PREPARE, UPDATE_ADRS, GENERATE_CARDS)
INVALID_CARDS = "Resposta do gerador de cards inválida"
CANCELLED = "Job cancelado"
ENVELOPE_NORMALIZED_WARNING: dict[str, str] = {
    "code": "envelope_normalized",
    "detail": "Envelope de cards normalizado automaticamente pela plataforma.",
}


def ensure_active(epic: Epic) -> None:
    # Same rule as epic_archive.ensure_active, which this module cannot import (it imports the orchestrator).
    if epic.archived_at is not None:
        raise EpicArchivedError("Epic is archived and read-only")


def _slug(text: str, limit: int = 40) -> str:
    """ASCII slug: accents are dropped from their letters ("Sessões" -> "sessoes")."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")[:limit].strip("-") or "epic"


def feature_branch_name(epic: Epic) -> str:
    """`epic/<id8>-<slug>`: stable for the epic, so a retry reuses the branch."""
    return f"epic/{str(epic.id)[:8]}-{_slug(epic.title)}"


async def _decisions(session: AsyncSession, epic_id: uuid.UUID) -> list[TechDecision]:
    """The epic's active decisions that were not removed, in order, with their versions."""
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


def _current(decision: TechDecision) -> Any:
    return next(v for v in decision.versions if v.version == decision.current_version)


async def adr_files(session: AsyncSession, epic: Epic, project: Project) -> list[EpicAdrFile]:
    """One file per approved decision that has an ADR: `<adr_dir>/<id8>-<key>-<slug>.md` (FR-021, FR-022)."""
    files = []
    repository = await repository_service.first_active(session, project.id)
    for decision in await _decisions(session, epic.id):
        version = _current(decision)
        if version.adr:
            name = f"{str(epic.id)[:8]}-{decision.key}-{_slug(version.title)}.md"
            files.append(EpicAdrFile(path=f"{repository.adr_dir.rstrip('/')}/{name}", content=version.adr))
    return files


async def _epic_issue_numbers(session: AsyncSession, epic_id: uuid.UUID) -> list[int]:
    """Distinct GitHub issue numbers linked to any card of this epic, sorted ascending."""
    rows = await session.scalars(
        select(TaskCard.github_issue_number).where(
            TaskCard.epic_id == epic_id,
            TaskCard.github_issue_number.is_not(None),
        )
    )
    return sorted({n for n in rows.all() if n is not None})


def pull_request(
    epic: Epic, decisions: list[TechDecision], issue_numbers: list[int] | None = None
) -> EpicPullRequest:
    lines = [epic.objective.strip() or epic.title, "", "## Decisões técnicas", ""]
    lines += [f"- **{d.key}** {_current(d).title}" for d in decisions]
    lines += ["", "PR de feature do épico, gerado pelo Agentic Dev. Os cards do épico são mergeados nesta branch."]
    if issue_numbers:
        lines += ["", *(f"Closes #{number}" for number in issue_numbers)]
    return EpicPullRequest(title=epic.title, body="\n".join(lines))


async def feature_pr_body(session: AsyncSession, epic: Epic) -> str:
    """Builds the epic's feature PR body, including `Closes #<N>` for all linked card issues."""
    decisions = await _decisions(session, epic.id)
    issue_numbers = await _epic_issue_numbers(session, epic.id)
    return pull_request(epic, decisions, issue_numbers).body


async def card_generation_step(session: AsyncSession, project_id: uuid.UUID) -> PipelineStep:
    """The project's card generation step; without one, the stage default is linked (feature 030, FR-003).

    Commits when it links the default.
    """
    steps = await project_service.get_steps(session, project_id, PipelineScope.CARD_GENERATION, CARD_GENERATION_TARGET)
    if steps:
        return steps[0]
    if await default_agents.ensure_stage_default(session, project_id, PipelineScope.CARD_GENERATION) is None:
        raise DiscoverAgentMissingError(
            'Nenhum agente compatível para gerar os cards: renomeie ou ajuste o agente "Gerador de cards"'
        )
    await session.commit()
    steps = await project_service.get_steps(session, project_id, PipelineScope.CARD_GENERATION, CARD_GENERATION_TARGET)
    return steps[0]


async def _changed_since(session: AsyncSession, epic: Epic, revision: int) -> set[uuid.UUID]:
    """Decisions with a version from a round closed after `revision` (round seq n closes as revision n)."""
    rows = await session.execute(
        select(TechDecision.id)
        .join(TechDecisionVersion, TechDecisionVersion.decision_id == TechDecision.id)
        .join(TechRound, TechRound.id == TechDecisionVersion.round_id)
        .where(TechDecision.epic_id == epic.id, TechDecision.archived_at.is_(None), TechRound.seq > revision)
    )
    return {row[0] for row in rows.all()}


async def generation_context(session: AsyncSession, epic: Epic, scope: str) -> dict[str, Any]:
    """What the card generator reads: the PRD, the approved decisions (only the changed ones for
    `scope=changed`) and, then, the existing cards so it does not repeat them (R11)."""
    decisions = await _decisions(session, epic.id)
    if scope == "changed":
        changed = await _changed_since(session, epic, epic.cards_generated_revision or 0)
        decisions = [d for d in decisions if d.id in changed]
    context: dict[str, Any] = {
        "prd": epic.prd,
        "scope": scope,
        "decisions": [
            {
                "key": d.key,
                "title": (v := _current(d)).title,
                "description": v.description,
                "requirement_refs": list(v.requirement_refs),
                "cross_cutting": v.cross_cutting,
                "tradeoffs": v.tradeoffs,
                "impacts": v.impacts,
            }
            for d in decisions
        ],
        "existing_cards": [],
    }
    if scope == "changed":
        cards = await session.scalars(
            select(TaskCard)
            .where(TaskCard.epic_id == epic.id, TaskCard.type != CardType.EPIC)
            .order_by(TaskCard.created_at)
        )
        context["existing_cards"] = [
            {"title": c.title, "requirement_refs": list(c.requirement_refs), "decision_keys": list(c.decision_keys)}
            for c in cards.all()
        ]
    return context


async def build_dispatch(
    session: AsyncSession, epic: Epic, project: Project, job_id: uuid.UUID, steps: list[Any]
) -> EpicDispatch:
    """The EPIC_DISPATCH of the epic's pending job (contracts/runner-protocol.md)."""
    action = epic.job_action or PREPARE
    repository = await repository_service.first_active(session, project.id)
    message = EpicDispatch(
        project_id=project.id,
        repository_id=repository.id,
        repo_url=repository.repo_url,
        epic_id=epic.id,
        job_id=job_id,
        action=action,
        base_branch=repository.default_branch,
        feature_branch=epic.feature_branch or feature_branch_name(epic),
        setup_command=repository.worktree_setup_command,
        repositories=await repository_service.dispatch_repositories(session, project.id),
    )
    if action in (PREPARE, UPDATE_ADRS):
        message.adrs = await adr_files(session, epic, project)
        message.commit_message = f"docs(adr): decisões técnicas de {epic.title}"
        message.pr = EpicPullRequest(title=epic.title, body=await feature_pr_body(session, epic))
    else:
        message.steps = steps
        message.context = await generation_context(session, epic, epic.job_scope or "all")
    return message


# ---------- transitions ----------


async def queue(
    session: AsyncSession,
    epic: Epic,
    action: str,
    scope: str | None = None,
    *,
    requested_by: uuid.UUID | None = None,
) -> None:
    """Queues `action` for the epic (status preparing) and lets the orchestrator dispatch it to the runners
    of `requested_by` (D1); without one, the epic keeps the requester of its previous step."""
    from app.services.orchestrator import orchestrator  # deferred: the orchestrator imports this module

    if requested_by is not None:
        epic.requested_by_id = requested_by
    epic.status = EpicStatus.PREPARING
    epic.prepare_error = None
    epic.job_action = action
    epic.job_scope = scope
    epic.job_id = None
    epic.job_queued_at = utcnow()
    # A new dispatch decides again whether the job waits for the clone.
    epic.waiting_clone_at = None
    await session.commit()
    await orchestrator.dispatch_epic_job(session, epic)


async def start_preparation(session: AsyncSession, epic: Epic, requested_by: uuid.UUID | None = None) -> None:
    """After an approval: the first one creates the feature branch (then the cards); a re-approval
    only updates the ADRs on the existing branch, leaving the cards as they are (FR-022)."""
    await queue(session, epic, UPDATE_ADRS if epic.feature_branch else PREPARE, requested_by=requested_by)


async def retry_preparation(session: AsyncSession, epic: Epic, requested_by: uuid.UUID | None = None) -> None:
    """"Tentar de novo": the action that failed, or the next one the epic needs."""
    ensure_active(epic)
    if epic.status != EpicStatus.PREPARE_FAILED:
        raise EpicStateError("Só uma preparação que falhou pode ser repetida")
    action = epic.job_action
    if action is None:
        action = PREPARE if not epic.feature_branch else GENERATE_CARDS if epic.cards_generated_revision is None else UPDATE_ADRS
    await queue(
        session,
        epic,
        action,
        epic.job_scope or ("all" if action == GENERATE_CARDS else None),
        requested_by=requested_by,
    )


async def generate_for_changes(session: AsyncSession, epic: Epic, requested_by: uuid.UUID | None = None) -> None:
    """"Gerar cards para as mudanças": cards for the decisions changed since the last generation (FR-024)."""
    ensure_active(epic)
    if (
        epic.status != EpicStatus.EXECUTING
        or epic.cards_generated_revision is None
        or epic.approved_revision is None
        or epic.cards_generated_revision >= epic.approved_revision
    ):
        raise EpicStateError("Não há decisões alteradas desde a última geração de cards")
    await queue(session, epic, GENERATE_CARDS, "changed", requested_by=requested_by)


async def _card_generator_model(
    session: AsyncSession,
    project_id: uuid.UUID,
    last_run: AgentRun | None,
) -> tuple[str | None, uuid.UUID | None]:
    raw_ident = last_run.agent_snapshot.get("model") if last_run is not None and last_run.agent_snapshot else None
    ident = raw_ident.strip() if isinstance(raw_ident, str) and raw_ident.strip() else None
    if ident is not None:
        return ident, None
    if last_run is not None and last_run.agent_id is not None:
        agent = await session.get(Agent, last_run.agent_id)
        if agent is not None and agent.model_id is not None:
            return None, agent.model_id
    steps = await project_service.get_steps(session, project_id, PipelineScope.CARD_GENERATION, CARD_GENERATION_TARGET)
    if steps and steps[0].agent.model_id is not None:
        return None, steps[0].agent.model_id
    return None, None


async def on_epic_finished(session: AsyncSession, epic: Epic, msg: EpicFinished) -> list[TaskCard]:
    """Applies a finished epic job; returns the cards it created (the caller triggers their column).

    The caller checked the message is the epic's running job, and commits.
    """
    action = epic.job_action
    epic.job_id = None
    epic.job_queued_at = None
    if msg.status != "success":
        _fail(epic, msg.error or (CANCELLED if msg.status == "cancelled" else "O job do épico falhou"))
        return []
    if action == PREPARE:
        epic.feature_branch = feature_branch_name(epic)
        link = await repository_service.first_active(session, epic.project_id)
        row = await epic_repositories.row_of(session, epic.id, link.id)
        if row is None:
            row = epic_repositories.new_row(epic.id, link)
            session.add(row)
        row.prepare_status = PrepareStatus.DONE
        row.prepared_revision = epic.approved_revision
        row.feature_pr_url = msg.pr_url
        row.feature_pr_state = FeaturePrState.OPEN
        # The cards come next, in a job of their own.
        epic.job_action, epic.job_scope, epic.job_queued_at = GENERATE_CARDS, "all", utcnow()
        return []
    if action == UPDATE_ADRS:
        _done(epic)
        return []
    envelope = parse_cards_envelope(msg.output or "")
    if envelope is None:
        last_run = await session.scalar(
            select(AgentRun)
            .options(selectinload(AgentRun.usage))
            .where(AgentRun.job_id == msg.job_id)
            .order_by(AgentRun.step_index.desc())
            .limit(1)
        )
        ident, model_id = await _card_generator_model(session, epic.project_id, last_run)
        envelope = await discover_envelope.normalize_cards_envelope(
            session,
            msg.output or "",
            project_id=epic.project_id,
            epic_id=epic.id,
            agent_model_identifier=ident,
            agent_model_id=model_id,
        )
        if envelope is None:
            _fail(epic, INVALID_CARDS)
            return []
        if last_run is not None:
            last_run.warnings = [*(last_run.warnings or []), dict(ENVELOPE_NORMALIZED_WARNING)]
            await session.flush()
            from app.services.orchestrator import orchestrator

            await orchestrator._broadcast_runs(epic.project_id, [last_run])
    cards = await _create_cards(session, epic, envelope.cards)
    epic.cards_generated_revision = epic.approved_revision
    _done(epic)
    return cards


def _fail(epic: Epic, error: str) -> None:
    """The action stays recorded, so "Tentar de novo" repeats it."""
    epic.status = EpicStatus.PREPARE_FAILED
    epic.prepare_error = error


def fail_queued_job(epic: Epic, error: str) -> None:
    """A queued job that cannot be dispatched (no compatible card generator, a refused clone): it leaves
    the queue and the preparation fails, so "Tentar de novo" queues it again once the pipeline is fixed."""
    epic.job_queued_at = None
    epic.waiting_clone_at = None
    _fail(epic, error)


def job_state(epic: Epic) -> str | None:
    """What the API and the events report about the epic's job (US4): waiting for the clone (D2), running,
    queued for a runner or a slot; None when no job is queued or running."""
    if epic.waiting_clone_at is not None:
        return "waiting_clone"
    return "running" if epic.job_id else "queued" if epic.job_queued_at else None


def _done(epic: Epic) -> None:
    epic.status = EpicStatus.EXECUTING
    epic.prepare_error = None
    epic.job_action = None
    epic.job_scope = None
    epic.waiting_clone_at = None


async def _create_cards(session: AsyncSession, epic: Epic, generated: list[Any]) -> list[TaskCard]:
    """The generated cards at the end of the target board's Backlog, numbered by the board. Decision
    keys that are not decisions of the epic are dropped (contracts/agent-envelope.md)."""
    from app.services.orchestrator import orchestrator

    board = await session.get(KanbanBoard, epic.target_board_id) if epic.target_board_id else None
    if board is None:
        board = await board_service.get_default_board(session, epic.project_id)
    known = {d.key for d in await _decisions(session, epic.id)}
    try:
        repository = await repository_service.resolve_card_repository(session, epic.project_id, board)
    except RepositoryRequiredError:
        # Several links and no board default: generating per repository is the multi-repository generation
        # work; until then the cards target the project's first active link, as their dispatch did.
        repository = await repository_service.first_active(session, epic.project_id)
    first = await board_service.allocate_card_numbers(session, board, len(generated))
    position = await orchestrator._next_position(session, board.id, INITIAL_KEY)
    cards = []
    for i, data in enumerate(generated):
        unknown = [k for k in data.decision_keys if k not in known]
        if unknown:
            logger.warning("Epic %s: dropping unknown decision keys %s from a generated card", epic.id, unknown)
        card = TaskCard(
            project_id=epic.project_id,
            board_id=board.id,
            number=first + i,
            epic_id=epic.id,
            # Cards generated by the epic preparation and by the change generation are Tarefa (D5).
            type=CardType.TASK,
            repository_id=repository.id,
            repository_link=repository,
            title=data.title.strip(),
            description=data.description,
            column=INITIAL_KEY,
            position=position + i,
            requirement_refs=list(data.requirement_refs),
            decision_keys=[k for k in data.decision_keys if k in known],
            # The cards inherit who asked for the epic's work, like an automatic step (D1).
            requested_by_id=epic.requested_by_id,
        )
        session.add(card)
        cards.append(card)
    await session.flush()
    return cards


async def fail_running_job(session: AsyncSession, job_id: uuid.UUID, error: str) -> Epic | None:
    """The runner running the epic's job was lost: the preparation fails and can be retried; a PR
    job is just tried again by the poller."""
    epic = await session.scalar(select(Epic).where(Epic.job_id == job_id))
    if epic is None:
        return None
    epic.job_id = None
    epic.job_queued_at = None
    _fail(epic, error)
    return epic


# ---------- conclusion (US5) ----------


async def validate_epic_completion(session: AsyncSession, card: TaskCard) -> Epic | None:
    """Checks whether an epic controller card (type='epic' with epic_id) can conclude its epic (D5, D10).

    Returns the Epic when `card` is a linked controller card and all preconditions pass; returns None
    for regular task cards or standalone epic cards (`epic_id is None`).
    """
    if card.type != CardType.EPIC or card.epic_id is None:
        return None
    epic = await session.get(Epic, card.epic_id)
    if epic is None:
        return None
    ensure_active(epic)
    if epic.status != EpicStatus.EXECUTING:
        raise EpicCompletionBlockedError(
            f'Não é possível concluir o épico "{epic.title}" enquanto seu status for "{epic.status.value}".'
        )
    active_children = await session.scalar(
        select(func.count())
        .select_from(TaskCard)
        .where(
            TaskCard.epic_id == epic.id,
            TaskCard.type != CardType.EPIC,
            TaskCard.is_archived.is_(False),
        )
    )
    if active_children:
        raise EpicCompletionBlockedError(
            f'Não é possível concluir o épico "{epic.title}": ainda existem {active_children} card(s) filho(s) ativo(s).'
        )
    return epic


async def merge_conflict_column(session: AsyncSession, card: TaskCard) -> str | None:
    """The last column with agents before the final one on the card's board, where a conflict is solved."""
    from app.models import FINAL_KEY

    columns = await board_service.active_columns(session, card.board_id)
    candidates = [c for c in columns if c.key != FINAL_KEY]
    for column in reversed(candidates):
        if await board_service.get_column_steps(session, card.board_id, column.key):
            return column.key
    return None


def conflict_handoff(branch: str) -> Any:
    from app.schemas.handoff import HandoffContent

    return HandoffContent(
        summary=f"O merge do PR deste card na feature branch `{branch}` teve conflito.",
        decisions=[],
        pending=[f"resolver conflito com a feature branch `{branch}`: atualize o branch do card a partir dela"],
        risks=[],
    )
