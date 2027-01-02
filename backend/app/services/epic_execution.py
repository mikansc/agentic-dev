"""An approved epic's way to main: feature branch, ADRs, draft PR and cards (feature 029, US4), then the cards
merged into the feature branch (US5, R7–R11).

An approval marks the affected repositories pending (`epic_repositories`, epic 1e9a218d, D11) and queues the
first one's job; the orchestrator dispatches it like a card job (it takes a slot and waits in the project's
queue) and calls `on_epic_finished` with the outcome. The repositories are prepared one at a time, in their
order (D12): each success dispatches the next, inheriting the slot.

    prepare (repository without the branch) | update_adrs (repository with it) ─ok─▶ next repository
    last repository ─ok─▶ generate_cards (first approval: scope all; a new repository: scope changed) ─ok─▶ executing
                     ─ok─▶ executing (re-approval without a new repository)
    generate_cards (scope changed, "Gerar cards para as mudanças") ─ok─▶ executing
    any failure ─▶ prepare_failed, the repository named; the following ones are not tried
    "Tentar de novo" ─▶ the first repository not done (failed, then pending); all done ─▶ generate_cards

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
    AgentRunStatus,
    Agent,
    AdrCommentStatus,
    AgentRun,
    CardType,
    Epic,
    EpicRepository,
    EpicStatus,
    FeaturePrState,
    KanbanBoard,
    PipelineScope,
    PipelineStep,
    PrepareAction,
    PrepareStatus,
    Project,
    ProjectRepository,
    TaskCard,
    TechDecision,
    TechDecisionVersion,
    TechRound,
    TechRoundKind,
    UsageRecord,
)
from app.models.enums import AgentRunOutcome, ColumnRole
from app.models.mixins import utcnow
from app.schemas.ws_messages import (
    DispatchRepository,
    EpicAdrFile,
    EpicDispatch,
    EpicFinished,
    EpicPullRequest,
    valid_github_pr_url,
)
from app.services import default_agents, fallback_errors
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
    NotFoundError,
)

logger = logging.getLogger(__name__)

# GitHub rejects an issue/PR comment above this many characters; the comment is published whole or not at all.
MAX_GITHUB_COMMENT_CHARS = 65_536
ADR_COMMENT_MARKER = "<!-- agentic-dev:epic-adrs epic_id={epic_id} -->"
ADR_COMMENT_NOTICE = (
    "> ℹ️ Este comentário é gerado e atualizado automaticamente pelo Agentic Dev com as decisões técnicas (ADRs) "
    "do épico. Edições manuais serão sobrescritas na próxima atualização."
)
RUNNER_OUTDATED_ADR_COMMENT_ERROR = (
    "O comentário de ADRs não foi publicado: o agentic-runner está desatualizado. Atualize o agentic-runner "
    "(protocolo 21) e publique de novo."
)
COMMENT_TOO_LARGE_ADR_COMMENT_ERROR = (
    "O comentário de ADRs excede o limite de {limit} caracteres do GitHub e não foi publicado. "
    "Reduza o texto das ADRs do épico e publique de novo."
)

PREPARE = "prepare"
UPDATE_ADRS = "update_adrs"
GENERATE_CARDS = "generate_cards"
# "Publicar de novo": republishes the single ADR comment of one repository's feature PR (epic 3d2480e6, D5).
COMMENT_ADRS = "comment_adrs"
# Actions that take a slot and wait in the project's queue.
SLOT_ACTIONS = (PREPARE, UPDATE_ADRS, GENERATE_CARDS, COMMENT_ADRS)
# Actions that prepare one affected repository (D12).
PREPARE_ACTIONS = (PREPARE, UPDATE_ADRS)
# Actions that run on one repository, which the epic's `job_repository_id` records.
REPOSITORY_ACTIONS = (*PREPARE_ACTIONS, COMMENT_ADRS)
INVALID_CARDS = "Resposta do gerador de cards inválida"
CANCELLED = "Job cancelado"
ENVELOPE_NORMALIZED_WARNING: dict[str, str] = {
    "code": "envelope_normalized",
    "detail": "Envelope de cards normalizado automaticamente pela plataforma.",
}


def job_in_flight(epic: Epic) -> bool:
    """The epic has a job queued, waiting for a clone or running. `job_action` alone is not enough: it stays
    recorded after a failed preparation so that "Tentar de novo" repeats it (D12)."""
    return (
        epic.job_action == COMMENT_ADRS
        or epic.job_id is not None
        or epic.job_queued_at is not None
        or epic.waiting_clone_at is not None
    )


def ensure_no_job_in_flight(epic: Epic) -> None:
    if job_in_flight(epic):
        raise EpicStateError("Já existe um job do épico em andamento; aguarde a conclusão")


def pending_confirmation(epic: Epic) -> bool:
    """An approved epic whose technical revision moved past the approval: a complement added decisions that
    nobody confirmed yet (AD-507, D3)."""
    return epic.approved_revision is not None and epic.technical_revision > epic.approved_revision


async def complement_open(session: AsyncSession, epic: Epic) -> bool:
    """The epic has a complement round open (AD-507)."""
    return (
        await session.scalar(
            select(TechRound.id).where(
                TechRound.epic_id == epic.id,
                TechRound.kind == TechRoundKind.COMPLEMENT,
                TechRound.closed_at.is_(None),
                TechRound.archived_at.is_(None),
            )
        )
        is not None
    )


COMPLEMENT_BLOCKED = (
    "Há uma rodada técnica complementar aberta; feche ou cancele a rodada antes de continuar"
)
PENDING_BLOCKED = "Há decisões novas aguardando confirmação; confirme as novidades antes de continuar"


async def ensure_no_complement_pending(session: AsyncSession, epic: Epic) -> None:
    """Epic jobs wait for an open complement round and for the confirmation of what it added (AD-507, RF-11)."""
    if await complement_open(session, epic):
        raise EpicStateError(COMPLEMENT_BLOCKED)
    if pending_confirmation(epic):
        raise EpicStateError(PENDING_BLOCKED)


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


_decisions = epic_repositories.active_decisions
_current = epic_repositories.current_version


def _split(decisions: list[TechDecision], repository_id: uuid.UUID) -> tuple[list[TechDecision], list[TechDecision]]:
    """The decisions that cite the repository, and the project-level ones (no repository, D10)."""
    own = [d for d in decisions if repository_id in epic_repositories.repository_ids_of(_current(d))]
    project_level = [d for d in decisions if epic_repositories.is_project_level(d)]
    return own, project_level


async def adr_files(session: AsyncSession, epic: Epic, repository: ProjectRepository) -> list[EpicAdrFile]:
    """One file per approved decision of the repository, or of the project (D10), that has an ADR, in the
    repository's `adr_dir`: `<adr_dir>/<id8>-<key>-<slug>.md`, the same name in every repository (FR-021, D13)."""
    own, project_level = _split(await _decisions(session, epic.id), repository.id)
    files = []
    for decision in sorted([*own, *project_level], key=lambda d: d.position):
        version = _current(decision)
        if version.adr:
            name = f"{str(epic.id)[:8]}-{decision.key}-{_slug(version.title)}.md"
            files.append(EpicAdrFile(path=f"{repository.adr_dir.rstrip('/')}/{name}", content=version.adr))
    return files


def writes_adrs(epic: Epic) -> bool:
    """The epic writes ADR files (the default, and while its mode is not frozen); False only for the frozen off
    mode, where the ADRs go in a single comment of the feature PR (epic 3d2480e6, D1)."""
    return epic.write_adrs is not False


async def adr_comment(session: AsyncSession, epic: Epic, repository: ProjectRepository) -> str | None:
    """The single ADR comment of the repository's feature PR: the repository's and the project-level decisions
    that have an ADR, by `position`, behind the hidden marker and an automatic-update notice. None when no ADR
    applies (epic 3d2480e6, D4)."""
    own, project_level = _split(await _decisions(session, epic.id), repository.id)
    sections = []
    for decision in sorted([*own, *project_level], key=lambda d: d.position):
        version = _current(decision)
        if version.adr:
            sections.append(f"## {decision.key} — {version.title}\n\n{version.adr.strip()}")
    if not sections:
        return None
    header = f"{ADR_COMMENT_MARKER.format(epic_id=epic.id)}\n{ADR_COMMENT_NOTICE}"
    return header + "\n\n" + "\n\n---\n\n".join(sections) + "\n"


async def _epic_issue_numbers(session: AsyncSession, epic_id: uuid.UUID, repository_id: uuid.UUID) -> list[int]:
    """Distinct GitHub issue numbers linked to the epic's cards of the repository, sorted ascending (D13)."""
    rows = await session.scalars(
        select(TaskCard.github_issue_number).where(
            TaskCard.epic_id == epic_id,
            TaskCard.repository_id == repository_id,
            TaskCard.github_issue_number.is_not(None),
        )
    )
    return sorted({n for n in rows.all() if n is not None})


def pull_request(
    epic: Epic,
    decisions: list[TechDecision],
    issue_numbers: list[int] | None = None,
    project_decisions: list[TechDecision] | None = None,
) -> EpicPullRequest:
    """The feature PR of one repository: the objective, its decisions, the project-level ones and `Closes #N` of
    its cards' issues (D13)."""
    lines = [epic.objective.strip() or epic.title]
    if decisions:
        lines += ["", "## Decisões técnicas", ""]
        lines += [f"- **{d.key}** {_current(d).title}" for d in decisions]
    if project_decisions:
        lines += ["", "## Decisões do projeto", ""]
        lines += [f"- **{d.key}** {_current(d).title}" for d in project_decisions]
    lines += ["", "PR de feature do épico, gerado pelo Agentic Dev. Os cards do épico são mergeados nesta branch."]
    if issue_numbers:
        lines += ["", *(f"Closes #{number}" for number in issue_numbers)]
    return EpicPullRequest(title=epic.title, body="\n".join(lines))


async def feature_pr_body(session: AsyncSession, epic: Epic, repository: ProjectRepository) -> str:
    """The repository's feature PR body, with `Closes #<N>` for the issues of its cards (D13)."""
    own, project_level = _split(await _decisions(session, epic.id), repository.id)
    issue_numbers = await _epic_issue_numbers(session, epic.id, repository.id)
    return pull_request(epic, own, issue_numbers, project_level).body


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
    """What the card generator reads: the PRD, the affected repositories (label, slug, folder and feature
    branch), the approved decisions with their repositories (only the changed ones for `scope=changed`) and,
    then, the existing cards with their repository so it does not repeat them (R11, D14)."""
    decisions = await _decisions(session, epic.id)
    if scope == "changed":
        changed = await _changed_since(session, epic, epic.cards_generated_revision or 0)
        decisions = [d for d in decisions if d.id in changed]
    links = await generation_repositories(session, epic)
    folders = repository_service.workspace_folders(
        await repository_service.active_repositories(session, epic.project_id)
    )
    feature_branch = epic.feature_branch or feature_branch_name(epic)
    # Every link, unlinked ones too, in the project's order: a decision or a card may cite one that left.
    labels = {link.id: link.label for link in await repository_service.all_repositories(session, epic.project_id)}
    context: dict[str, Any] = {
        "prd": epic.prd,
        "scope": scope,
        "repositories": [
            {
                "label": link.label,
                "slug": link.repo_slug,
                "folder": folders[link.id],
                "feature_branch": feature_branch,
            }
            for link in links
        ],
        "decisions": [
            {
                "key": d.key,
                "title": (v := _current(d)).title,
                "description": v.description,
                "requirement_refs": list(v.requirement_refs),
                "cross_cutting": v.cross_cutting,
                "tradeoffs": v.tradeoffs,
                "impacts": v.impacts,
                # Empty for a project-level decision (D10).
                "repositories": [
                    label for repository_id, label in labels.items() if repository_id in epic_repositories.repository_ids_of(v)
                ],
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
            {
                "title": c.title,
                "requirement_refs": list(c.requirement_refs),
                "decision_keys": list(c.decision_keys),
                "repository": labels.get(c.repository_id) if c.repository_id is not None else None,
            }
            for c in cards.all()
        ]
    return context


async def generation_repositories(session: AsyncSession, epic: Epic) -> list[ProjectRepository]:
    """The repositories the card generation sees and assigns cards to (D8, D14): the affected ones, in the
    project's order; an epic without any (approved before the affected repositories existed) uses the
    repository its job runs in."""
    links = await epic_repositories.affected_links(session, epic)
    return links or [await _fallback_job_repository(session, epic)]


async def job_repository(session: AsyncSession, epic: Epic) -> ProjectRepository:
    """The repository the epic's job runs in: the one being prepared (D12); for the card generation, the first
    affected repository (D8), else the first repository with the feature branch, else the project's first
    active link."""
    if epic.job_action in REPOSITORY_ACTIONS and epic.job_repository_id is not None:
        link = await session.get(ProjectRepository, epic.job_repository_id)
        if link is not None:
            return link
    affected = await epic_repositories.affected_links(session, epic)
    if affected:
        return affected[0]
    return await _fallback_job_repository(session, epic)


async def _fallback_job_repository(session: AsyncSession, epic: Epic) -> ProjectRepository:
    for row in await epic_repositories.rows_of(session, epic.id):
        if row.has_branch and row.repository.unlinked_at is None:
            return row.repository
    return await repository_service.first_active(session, epic.project_id)


async def build_dispatch(
    session: AsyncSession, epic: Epic, project: Project, job_id: uuid.UUID, steps: list[Any]
) -> EpicDispatch:
    """The EPIC_DISPATCH of the epic's pending job (contracts/runner-protocol.md): a prepare/update_adrs job
    carries its repository, base branch, `adr_dir`, setup command, ADRs and PR (D12, D13)."""
    action = epic.job_action or PREPARE
    repository = await job_repository(session, epic)
    message = EpicDispatch(
        project_id=project.id,
        repository_id=repository.id,
        repo_url=repository.repo_url,
        epic_id=epic.id,
        job_id=job_id,
        action=action,
        repository_label=repository.label,
        base_branch=repository.default_branch,
        feature_branch=epic.feature_branch or feature_branch_name(epic),
        setup_command=repository.worktree_setup_command,
    )
    if action == COMMENT_ADRS:
        row = await epic_repositories.row_of(session, epic.id, repository.id)
        message.write_adrs = False
        message.adr_comment = await adr_comment(session, epic, repository)
        message.adr_comment_id = row.adr_comment_id if row is not None else None
        message.pr_url = row.feature_pr_url if row is not None else None
    elif action in PREPARE_ACTIONS:
        if writes_adrs(epic):
            message.adr_dir = repository.adr_dir
            message.adrs = await adr_files(session, epic, repository)
            message.commit_message = f"docs(adr): decisões técnicas de {epic.title}"
        else:
            # No ADR file: the ADRs go in the PR's single comment, published by a runner at v21 (D3).
            message.write_adrs = False
            message.adr_dir = None
            message.adrs = []
            message.commit_message = f"chore(epic): inicia branch de {epic.title}"
            message.adr_comment = await adr_comment(session, epic, repository)
            row = await epic_repositories.row_of(session, epic.id, repository.id)
            message.adr_comment_id = row.adr_comment_id if row is not None else None
        message.pr = EpicPullRequest(title=epic.title, body=await feature_pr_body(session, epic, repository))
        message.repositories = await repository_service.dispatch_repositories(session, project.id)
    else:
        message.steps = steps
        message.context = await generation_context(session, epic, epic.job_scope or "all")
        message.repositories = await generation_dispatch_repositories(session, epic, message.feature_branch)
    return message


async def generation_dispatch_repositories(
    session: AsyncSession, epic: Epic, feature_branch: str
) -> list[DispatchRepository]:
    """EPIC_DISPATCH `repositories` of a card generation (D14): only the affected repositories, each checked out
    at `origin/<feature_branch>` (carried as `base_branch`) in its folder of the planning workspace."""
    folders = repository_service.workspace_folders(
        await repository_service.active_repositories(session, epic.project_id)
    )
    return [
        DispatchRepository(
            repository_id=link.id,
            repo_url=link.repo_url,
            base_branch=feature_branch,
            label=link.label,
            folder=folders[link.id],
        )
        for link in await generation_repositories(session, epic)
    ]


# ---------- transitions ----------


def _set_job(epic: Epic, action: str, scope: str | None, repository_id: uuid.UUID | None) -> None:
    epic.job_action = action
    epic.job_scope = scope
    epic.job_repository_id = repository_id if action in REPOSITORY_ACTIONS else None
    epic.job_id = None
    epic.job_queued_at = utcnow()
    # A new dispatch decides again whether the job waits for the clone.
    epic.waiting_clone_at = None


async def queue(
    session: AsyncSession,
    epic: Epic,
    action: str,
    scope: str | None = None,
    *,
    requested_by: uuid.UUID | None = None,
    repository_id: uuid.UUID | None = None,
) -> None:
    """Queues `action` for the epic (status preparing), on `repository_id` for a prepare/update_adrs job (D12),
    and lets the orchestrator dispatch it to the runners of `requested_by` (D1); without one, the epic keeps
    the requester of its previous step."""
    from app.services.orchestrator import orchestrator  # deferred: the orchestrator imports this module

    if requested_by is not None:
        epic.requested_by_id = requested_by
    epic.status = EpicStatus.PREPARING
    epic.prepare_error = None
    _set_job(epic, action, scope, repository_id)
    await session.commit()
    await orchestrator.dispatch_epic_job(session, epic)


async def _next_repository(session: AsyncSession, epic: Epic) -> EpicRepository | None:
    """The first repository of the current approval not done: the failed ones first, then the pending ones, in
    their order (D12). Rows of repositories that left the affected set are never prepared (D11)."""
    rows = [
        row for row in await epic_repositories.affected_rows(session, epic) if row.prepare_status != PrepareStatus.DONE
    ]
    failed = [row for row in rows if row.prepare_status == PrepareStatus.FAILED]
    return next(iter(failed or rows), None)


async def _after_repositories(session: AsyncSession, epic: Epic) -> str | None:
    """With every repository prepared: the card generation's scope, or None when the cards are up to date. The
    first approval generates them all; a re-approval that prepared a new repository generates the changes."""
    if epic.cards_generated_revision is None:
        return "all"
    prepared_now = any(
        row.prepare_action == PrepareAction.PREPARE and row.prepared_revision == epic.approved_revision
        for row in await epic_repositories.rows_of(session, epic.id)
    )
    if prepared_now and (epic.approved_revision or 0) > epic.cards_generated_revision:
        return "changed"
    return None


async def start_preparation(session: AsyncSession, epic: Epic, requested_by: uuid.UUID | None = None) -> None:
    """After an approval: the first affected repository's job (a new branch, or the ADRs of an existing one);
    the others follow one at a time (FR-022, D12)."""
    row = await _next_repository(session, epic)
    if row is not None:
        await queue(session, epic, row.prepare_action, requested_by=requested_by, repository_id=row.repository_id)
        return
    scope = await _after_repositories(session, epic)
    if scope is None:
        _done(epic)
        await session.commit()
        return
    await queue(session, epic, GENERATE_CARDS, scope, requested_by=requested_by)


async def retry_preparation(session: AsyncSession, epic: Epic, requested_by: uuid.UUID | None = None) -> None:
    """"Tentar de novo": the first repository not done (failed, then pending), without repeating the done ones;
    with every repository done, the card generation again (D12)."""
    ensure_active(epic)
    if epic.status != EpicStatus.PREPARE_FAILED:
        raise EpicStateError("Só uma preparação que falhou pode ser repetida")
    ensure_no_job_in_flight(epic)
    await ensure_no_complement_pending(session, epic)
    row = await _next_repository(session, epic)
    if row is not None:
        await queue(session, epic, row.prepare_action, requested_by=requested_by, repository_id=row.repository_id)
        return
    if epic.job_action == GENERATE_CARDS and epic.job_scope:
        scope = epic.job_scope
    else:
        scope = await _after_repositories(session, epic) or "changed"
    await queue(session, epic, GENERATE_CARDS, scope, requested_by=requested_by)


async def generate_for_changes(session: AsyncSession, epic: Epic, requested_by: uuid.UUID | None = None) -> None:
    """"Gerar cards para as mudanças": cards for the decisions changed since the last generation (FR-024)."""
    ensure_active(epic)
    ensure_no_job_in_flight(epic)
    await ensure_no_complement_pending(session, epic)
    if (
        epic.status != EpicStatus.EXECUTING
        or epic.cards_generated_revision is None
        or epic.approved_revision is None
        or epic.cards_generated_revision >= epic.approved_revision
    ):
        raise EpicStateError("Não há decisões alteradas desde a última geração de cards")
    await queue(session, epic, GENERATE_CARDS, "changed", requested_by=requested_by)


def _succeeded_fallback(run: AgentRun | None) -> dict[str, Any] | None:
    """`fallback_info` of a run whose output came from its fallback model, else None."""
    info = run.fallback_info if run is not None else None
    return info if isinstance(info, dict) and info.get("status") == "success" else None


async def _last_card_generation_run(session: AsyncSession, job_id: uuid.UUID) -> AgentRun | None:
    return await session.scalar(
        select(AgentRun)
        .options(selectinload(AgentRun.usages))
        .where(AgentRun.job_id == job_id)
        .order_by(AgentRun.step_index.desc())
        .limit(1)
    )


async def _fail_invalid_output(session: AsyncSession, epic: Epic, last_run: AgentRun | None, reason: str) -> None:
    """The validated output is unusable (`INVALID_CARDS` or an invalid repository, D4). When it came from the
    fallback the attempt failed after all: the run, its `fallback_info` and attempt 2's usage say so, and the
    epic's error carries both reasons, the primary's first (RF-15). No third attempt is dispatched and the
    repositories already `DONE` stay so, so "Tentar de novo" goes straight to the card generation (RF-10)."""
    fallback = _succeeded_fallback(last_run)
    if last_run is None or fallback is None:
        _fail(epic, reason)
        return
    composed = fallback_errors.compose_failure(
        fallback.get("primary_error"), fallback_errors.fallback_label(fallback), reason
    )
    last_run.status = AgentRunStatus.FAILED
    last_run.outcome = AgentRunOutcome.ERROR
    last_run.outcome_reason = reason[:500]
    last_run.error = composed
    last_run.fallback_info = {**fallback, "status": "failed", "error": reason}
    for usage in last_run.usages:
        if usage.attempt_index == 2:
            usage.run_status = AgentRunStatus.FAILED.value
    await session.flush()
    _fail(epic, composed)
    from app.services.orchestrator import orchestrator

    await orchestrator._broadcast_runs(epic.project_id, [last_run])


async def publish_adr_comment(
    session: AsyncSession, epic: Epic, repository_id: uuid.UUID, requested_by: uuid.UUID | None = None
) -> None:
    """"Publicar de novo": queues the `comment_adrs` job that republishes the repository's ADR comment (epic
    3d2480e6, D5). The epic keeps its status: only the comment's state changes, and a failure of the job never
    regresses the epic or the repository's preparation (RF-21, RNF-05)."""
    from app.services.orchestrator import orchestrator  # deferred: the orchestrator imports this module

    ensure_active(epic)
    if epic.write_adrs is not False:
        raise EpicStateError("O épico grava as ADRs em arquivos; não há comentário a publicar")
    if epic.status not in (EpicStatus.EXECUTING, EpicStatus.PREPARE_FAILED):
        raise EpicStateError("O comentário de ADRs só pode ser publicado com o épico aprovado")
    ensure_no_job_in_flight(epic)
    await ensure_no_complement_pending(session, epic)
    row = await epic_repositories.row_of(session, epic.id, repository_id)
    if row is None:
        raise NotFoundError("Repository not found in the epic")
    if row.repository.unlinked_at is not None:
        raise EpicStateError("O repositório foi desvinculado do projeto")
    if not row.has_branch or not row.feature_pr_url:
        raise EpicStateError("O repositório ainda não tem branch e PR de feature para receber o comentário")
    if await adr_comment(session, epic, row.repository) is None:
        raise EpicStateError("Nenhuma ADR se aplica a este repositório; não há comentário a publicar")
    row.adr_comment_status = AdrCommentStatus.PENDING
    row.adr_comment_error = None
    if requested_by is not None:
        epic.requested_by_id = requested_by
    # Not `queue()`: the epic's status stays as it is (D18).
    _set_job(epic, COMMENT_ADRS, None, repository_id)
    await session.commit()
    await orchestrator.dispatch_epic_job(session, epic)


async def _card_generator_model(
    session: AsyncSession,
    project_id: uuid.UUID,
    last_run: AgentRun | None,
) -> tuple[str | None, uuid.UUID | None]:
    # The model that answered: the fallback's when it produced the output (D4), else the step's own.
    fallback = _succeeded_fallback(last_run)
    if fallback is not None and isinstance(fallback.get("model"), str) and fallback["model"].strip():
        return fallback["model"].strip(), None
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
    if action == COMMENT_ADRS:
        await _finish_comment_job(session, epic, msg)
        return []
    row = await _job_row(session, epic)
    epic.job_id = None
    epic.job_queued_at = None
    if msg.status != "success":
        await _fail_job(session, epic, msg.error or (CANCELLED if msg.status == "cancelled" else "O job do épico falhou"))
        return []
    if action in PREPARE_ACTIONS:
        if row is None:
            # A job queued before the repositories had rows: it ran in the project's first active link.
            link = await repository_service.first_active(session, epic.project_id)
            row = await epic_repositories.row_of(session, epic.id, link.id)
            if row is None:
                row = epic_repositories.new_row(epic.id, link)
                session.add(row)
        row.prepare_status = PrepareStatus.DONE
        row.prepare_error = None
        row.prepared_revision = epic.approved_revision
        row.finished_at = utcnow()
        if row.failures > 0:
            logger.info(
                "epic_prepare_recovered epic_id=%s project_id=%s repository_id=%s label=%r failures=%d",
                epic.id,
                epic.project_id,
                row.repository_id,
                row.repository.label,
                row.failures,
                extra={
                    "event": "epic_prepare_recovered",
                    "epic_id": str(epic.id),
                    "project_id": str(epic.project_id),
                    "repository_id": str(row.repository_id),
                    "failures": row.failures,
                },
            )
        if not writes_adrs(epic):
            await _apply_adr_comment_result(session, epic, row, msg)
        if action == PREPARE:
            epic.feature_branch = feature_branch_name(epic)
            if msg.pr_url:
                clean_pr_url = valid_github_pr_url(msg.pr_url)
                if clean_pr_url is not None:
                    row.feature_pr_url = clean_pr_url
                else:
                    logger.warning(
                        "Ignoring invalid pr_url in EPIC_FINISHED for epic %s: %r",
                        epic.id,
                        msg.pr_url[:200],
                    )
            row.feature_pr_state = FeaturePrState.OPEN
        await session.flush()
        await _advance(session, epic)
        return []
    envelope = parse_cards_envelope(msg.output or "")
    last_run = await _last_card_generation_run(session, msg.job_id)
    if envelope is None:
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
            await _fail_invalid_output(session, epic, last_run, INVALID_CARDS)
            return []
        if last_run is not None:
            last_run.warnings = [*(last_run.warnings or []), dict(ENVELOPE_NORMALIZED_WARNING)]
            await session.flush()
            from app.services.orchestrator import orchestrator

            await orchestrator._broadcast_runs(epic.project_id, [last_run])
    links = await generation_repositories(session, epic)
    folders = repository_service.workspace_folders(
        await repository_service.active_repositories(session, epic.project_id)
    )
    repositories, error = resolve_card_repositories(envelope.cards, links, folders)
    if error is not None:
        await _fail_invalid_output(session, epic, last_run, error)
        return []
    cards = await _create_cards(session, epic, envelope.cards, repositories)
    epic.cards_generated_revision = epic.approved_revision
    _done(epic)
    return cards


def _log_adr_comment(event: str, epic: Epic, row: EpicRepository, **fields: Any) -> None:
    """`epic_adr_comment_published` / `epic_adr_comment_failed` (D8)."""
    details = {
        "event": event,
        "epic_id": str(epic.id),
        "project_id": str(epic.project_id),
        "repository_id": str(row.repository_id),
        **fields,
    }
    text = " ".join(f"{key}={value!r}" if isinstance(value, str) else f"{key}={value}" for key, value in details.items())
    log = logger.warning if event == "epic_adr_comment_failed" else logger.info
    log("%s", text, extra=details)


def _log_adr_comment_recovered(epic: Epic, row: EpicRepository) -> None:
    """`epic_adr_comment_recovered`: the comment was published after a failure (epic 3d2480e6, D8)."""
    _log_adr_comment("epic_adr_comment_recovered", epic, row, comment_id=row.adr_comment_id)


async def _apply_adr_comment_result(
    session: AsyncSession, epic: Epic, row: EpicRepository, msg: EpicFinished, *, after_failure: bool = False
) -> None:
    """Records how the single ADR comment went (epic 3d2480e6, D3). It never fails the repository: a missing
    status with a comment to publish means a runner below v21, which ignored the comment (`runner_outdated`).
    `after_failure`: the comment had failed before this attempt (a "Publicar de novo" clears the error first)."""
    status = msg.adr_comment_status
    was_failed = after_failure or row.adr_comment_error is not None or row.adr_comment_status == AdrCommentStatus.FAILED
    comment = await adr_comment(session, epic, row.repository)
    if status == "published":
        row.adr_comment_status = AdrCommentStatus.PUBLISHED
        row.adr_comment_error = None
        row.adr_comment_id = msg.adr_comment_id if msg.adr_comment_id is not None else row.adr_comment_id
        row.adr_comment_url = msg.adr_comment_url or row.adr_comment_url
        _log_adr_comment("epic_adr_comment_published", epic, row, comment_id=row.adr_comment_id)
        if was_failed:
            _log_adr_comment_recovered(epic, row)
    elif status in ("deleted", "skipped"):
        row.adr_comment_status = None
        row.adr_comment_error = None
        row.adr_comment_id = None
        row.adr_comment_url = None
    elif status == "failed" or comment is not None or row.adr_comment_id is not None:
        if status is None:
            reason, error = "runner_outdated", RUNNER_OUTDATED_ADR_COMMENT_ERROR
        else:
            too_large = comment is not None and len(comment) > MAX_GITHUB_COMMENT_CHARS
            reason = "comment_too_large" if too_large else "github_error"
            error = (
                COMMENT_TOO_LARGE_ADR_COMMENT_ERROR.format(limit=f"{MAX_GITHUB_COMMENT_CHARS:,}".replace(",", "."))
                if too_large
                else msg.adr_comment_error or "Não foi possível publicar o comentário de ADRs no PR."
            )
        row.adr_comment_status = AdrCommentStatus.FAILED
        row.adr_comment_error = error
        _log_adr_comment("epic_adr_comment_failed", epic, row, reason=reason)
    else:
        # Nothing to publish and nothing published before: no comment and no notice.
        row.adr_comment_status = None
        row.adr_comment_error = None


async def _advance(session: AsyncSession, epic: Epic) -> None:
    """After a repository was prepared: the next pending one, inheriting the slot; with all of them done, the
    card generation, or the execution when the cards are up to date (D12)."""
    row = await _next_repository(session, epic)
    if row is not None and row.prepare_status == PrepareStatus.PENDING:
        _set_job(epic, row.prepare_action, None, row.repository_id)
        return
    scope = await _after_repositories(session, epic)
    if scope is not None:
        # The cards come next, in a job of their own.
        _set_job(epic, GENERATE_CARDS, scope, None)
        return
    _done(epic)


async def _job_row(session: AsyncSession, epic: Epic) -> EpicRepository | None:
    if epic.job_action not in PREPARE_ACTIONS:
        return None
    return await epic_repositories.row_of(session, epic.id, epic.job_repository_id)


def _clear_job(epic: Epic) -> None:
    epic.job_action = None
    epic.job_scope = None
    epic.job_repository_id = None
    epic.job_id = None
    epic.job_queued_at = None
    epic.waiting_clone_at = None


async def _finish_comment_job(session: AsyncSession, epic: Epic, msg: EpicFinished) -> None:
    """A `comment_adrs` job ended: only the comment's state changes, never the epic's status nor the
    repository's preparation (RF-21, RNF-05)."""
    row = await epic_repositories.row_of(session, epic.id, epic.job_repository_id)
    _clear_job(epic)
    if row is None:
        return
    if msg.status != "success":
        error = msg.error or (CANCELLED if msg.status == "cancelled" else "A publicação do comentário de ADRs falhou")
        _mark_comment_failed(epic, row, error, reason="job_failed")
        return
    await _apply_adr_comment_result(session, epic, row, msg, after_failure=True)


def _mark_comment_failed(epic: Epic, row: EpicRepository, error: str, *, reason: str) -> None:
    row.adr_comment_status = AdrCommentStatus.FAILED
    row.adr_comment_error = error
    _log_adr_comment("epic_adr_comment_failed", epic, row, reason=reason)


async def _fail_comment_job(session: AsyncSession, epic: Epic, error: str, *, reason: str) -> None:
    """A `comment_adrs` job that cannot run or was lost: it leaves the queue and the comment is marked failed;
    `epic.status` and the repository's `prepare_status` stay as they were."""
    row = await epic_repositories.row_of(session, epic.id, epic.job_repository_id)
    _clear_job(epic)
    if row is not None:
        _mark_comment_failed(epic, row, error, reason=reason)


def preparation_error(label: str, error: str) -> str:
    """The epic's error when a repository's preparation failed, naming it (D21)."""
    return f"Falha ao preparar {label}: {error}"


async def _fail_job(session: AsyncSession, epic: Epic, error: str) -> None:
    """The epic's job failed: the repository being prepared is marked failed and named in the epic's error, and
    the following ones are not tried. The action stays recorded, so "Tentar de novo" repeats it (D12)."""
    row = await _job_row(session, epic)
    if row is not None:
        row.prepare_status = PrepareStatus.FAILED
        row.prepare_error = error
        row.failures += 1
        row.finished_at = utcnow()
        if row.adr_comment_status == AdrCommentStatus.RUNNING:
            # The job died before reporting the comment: it is still to publish when the preparation is retried.
            row.adr_comment_status = AdrCommentStatus.PENDING
        logger.warning(
            "epic_prepare_partial_failure epic_id=%s project_id=%s repository_id=%s label=%r failures=%d",
            epic.id,
            epic.project_id,
            row.repository_id,
            row.repository.label,
            row.failures,
            extra={
                "event": "epic_prepare_partial_failure",
                "epic_id": str(epic.id),
                "project_id": str(epic.project_id),
                "repository_id": str(row.repository_id),
                "failures": row.failures,
            },
        )
        error = preparation_error(row.repository.label, error)
    _fail(epic, error)


def _fail(epic: Epic, error: str) -> None:
    epic.status = EpicStatus.PREPARE_FAILED
    epic.prepare_error = error


async def fail_queued_job(session: AsyncSession, epic: Epic, error: str) -> None:
    """A queued job that cannot be dispatched (no compatible card generator, a refused clone): it leaves
    the queue and the preparation fails, so "Tentar de novo" queues it again once the pipeline is fixed."""
    if epic.job_action == COMMENT_ADRS:
        await _fail_comment_job(session, epic, error, reason=_comment_failure_reason(error))
        return
    epic.job_queued_at = None
    epic.waiting_clone_at = None
    await _fail_job(session, epic, error)


def _comment_failure_reason(error: str) -> str:
    return "runner_outdated" if error == RUNNER_OUTDATED_ADR_COMMENT_ERROR else "not_dispatched"


async def mark_dispatched(session: AsyncSession, epic: Epic, *, adr_comment_work: bool = False) -> None:
    """The epic's prepare/update_adrs job reached a runner: its repository is running (D11); with
    `adr_comment_work` (a comment to publish or delete), so is its ADR comment (epic 3d2480e6, D3)."""
    if epic.job_action == COMMENT_ADRS:
        comment_row = await epic_repositories.row_of(session, epic.id, epic.job_repository_id)
        if comment_row is not None:
            comment_row.adr_comment_status = AdrCommentStatus.RUNNING
        return
    row = await _job_row(session, epic)
    if row is not None:
        row.prepare_status = PrepareStatus.RUNNING
        row.prepare_error = None
        row.attempts += 1
        row.started_at = utcnow()
        row.finished_at = None
        if adr_comment_work:
            row.adr_comment_status = AdrCommentStatus.RUNNING


async def mark_requeued(session: AsyncSession, epic: Epic) -> None:
    """The job went back to the queue before running (unreachable runner, clone gone): its repository waits again."""
    if epic.job_action == COMMENT_ADRS:
        comment_row = await epic_repositories.row_of(session, epic.id, epic.job_repository_id)
        if comment_row is not None and comment_row.adr_comment_status == AdrCommentStatus.RUNNING:
            comment_row.adr_comment_status = AdrCommentStatus.PENDING
        return
    row = await _job_row(session, epic)
    if row is not None and row.prepare_status == PrepareStatus.RUNNING:
        row.prepare_status = PrepareStatus.PENDING
    if row is not None and row.adr_comment_status == AdrCommentStatus.RUNNING:
        row.adr_comment_status = AdrCommentStatus.PENDING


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
    epic.job_repository_id = None
    epic.waiting_clone_at = None


def resolve_card_repositories(
    generated: list[Any],
    links: list[ProjectRepository],
    folders: dict[uuid.UUID, str],
) -> tuple[list[ProjectRepository], str | None]:
    """Resolves each generated card's repository against the epic's affected links (D9, D10, D14).

    With a single affected link, omitting `repository` selects it implicitly; with several, every card must
    cite one. Any unknown reference or one outside the affected set fails naming the repository."""
    resolved: list[ProjectRepository] = []
    choices = ", ".join(link.label for link in links)
    for data in generated:
        ref = (getattr(data, "repository", None) or "").strip()
        if not ref:
            if len(links) == 1:
                resolved.append(links[0])
                continue
            return [], f"Card sem repositório definido ({data.title.strip()}): informe repository entre {choices}"
        link = repository_service.resolve_repository_ref(ref, links, folders)
        if link is None:
            return [], f"Card cita repositório fora do épico: {ref}"
        resolved.append(link)
    return resolved, None


async def _create_cards(
    session: AsyncSession, epic: Epic, generated: list[Any], repositories: list[ProjectRepository]
) -> list[TaskCard]:
    """The generated cards at the end of the target board's Backlog, numbered by the board, each with its
    resolved repository. Decision keys that are not decisions of the epic are dropped
    (contracts/agent-envelope.md)."""
    from app.services.orchestrator import orchestrator

    board = await session.get(KanbanBoard, epic.target_board_id) if epic.target_board_id else None
    if board is None:
        board = await board_service.get_default_board(session, epic.project_id)
    known = {d.key for d in await _decisions(session, epic.id)}
    first = await board_service.allocate_card_numbers(session, board, len(generated))
    initial = await board_service.initial_column(session, board.id)
    position = await orchestrator._next_position(session, board.id, initial.key)
    cards = []
    for i, (data, repository) in enumerate(zip(generated, repositories, strict=True)):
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
            column=initial.key,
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
    if epic.job_action == COMMENT_ADRS:
        await _fail_comment_job(session, epic, error, reason="runner_lost")
        return epic
    epic.job_id = None
    epic.job_queued_at = None
    await _fail_job(session, epic, error)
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
    if await complement_open(session, epic):
        raise EpicCompletionBlockedError(
            f'Não é possível concluir o épico "{epic.title}": há uma rodada técnica complementar aberta.'
        )
    if pending_confirmation(epic):
        raise EpicCompletionBlockedError(
            f'Não é possível concluir o épico "{epic.title}": há decisões novas aguardando confirmação.'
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
    columns = await board_service.active_columns(session, card.board_id)
    candidates = [c for c in columns if c.role != ColumnRole.FINAL]
    for column in reversed(candidates):
        if await board_service.get_column_steps(session, card.board_id, column.key):
            return column.key
    return None


def conflict_notice(branch: str, repository: str | None = None) -> dict[str, str]:
    """The platform notice of a card whose PR conflicts with the feature branch of its repository (RF-10, D8)."""
    where = f"`{branch}` de {repository}" if repository else f"`{branch}`"
    return {
        "kind": "merge_conflict",
        "text": (
            f"O merge do PR deste card na feature branch {where} teve conflito. "
            "Resolva o conflito: atualize o branch do card a partir dela."
        ),
    }
