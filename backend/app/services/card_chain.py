"""Restart / stop rules for the agents of a card's column chain (feature 016, research R5).

The REST API, and the MCP server through it, use these rules both to show which step can be
restarted or stopped (`GET /cards/{id}/chain`) and to validate those requests, so the buttons
and the API never disagree.

The "latest run" of step `i` is the newest `AgentRun` of the card in its current column with
`step_index = i`. When that run belongs to another agent than the one now at step `i` (the chain
was reordered or changed), the step counts as never run.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import KanbanBoard, AgentRun, AgentRunStatus, CardStatus, CardType, PipelineScope, PipelineStep, TaskCard
from app.schemas.agents import AgentRunRead, AgentSummary
from app.schemas.card_chain import CardChainRead, ChainStepRead
from app.services import boards as board_service
from app.services import context_validation
from app.services.context_validation import ChainReport
from app.services.errors import (
    AgentNotRunningError,
    CardBusyError,
    CardNotRestartableError,
    ChainChangedError,
    ConflictError,
    EpicCardAgentForbiddenError,
    PreviousStepNotDoneError,
    StepNotRunnableError,
)

# A restart starts a new job: the card must have run (or tried to run) in this column and not run now.
RESTARTABLE = {
    CardStatus.FAILED,
    CardStatus.CANCELLED,
    CardStatus.RUNNER_DISCONNECTED,
    CardStatus.QUEUED,
    CardStatus.SUCCESS,
    CardStatus.READY_FOR_REVIEW,
}
# Card statuses with an active run or a pending dispatch: the manual run does not start over them.
ACTIVE_RUN_CARD_STATUSES = (
    CardStatus.RUNNING,
    CardStatus.QUEUED,
    CardStatus.WAITING_SLOT,
    CardStatus.WAITING_CLONE,
)
# Step statuses that can run on their own (Play); no valid run means `not_run`.
RUNNABLE_STEP_STATUSES = {AgentRunStatus.SKIPPED, AgentRunStatus.CANCELLED}

CHAIN_CHANGED = (
    'A cadeia da coluna mudou desde a última leitura. Atualize o card ou use "Tentar novamente" '
    "para rodar a cadeia inteira."
)
PREVIOUS_STEP_NOT_DONE = "Só é possível reiniciar um agente cujos agentes anteriores concluíram com sucesso."
CARD_BUSY = "Já existe uma execução em andamento neste card."
AGENT_NOT_RUNNING = "Este agente não está em execução."
CARD_IDLE = "Nenhuma execução desta coluna para retomar."
CARD_ARCHIVED = "Cards arquivados não podem ser executados."
CARD_EPIC_FORBIDDEN = "Cards do tipo Épico não podem executar agentes."
STEP_NOT_RUNNABLE = "Só é possível executar um agente que não rodou, foi pulado ou foi cancelado."

# Latest run of each step index, whatever its agent.
LatestRuns = dict[int, AgentRun]


async def load_chain(session: AsyncSession, card: TaskCard) -> tuple[list[PipelineStep], LatestRuns]:
    """Current steps of the card's column (agents loaded fresh) and the latest run of each step index."""
    steps = await board_service.get_column_steps(session, card.board_id, card.column)
    # A restart dispatches the agents as they are now (FR-009): never reuse a stale identity-map copy.
    for step in steps:
        await session.refresh(step.agent)
    runs = (
        await session.scalars(
            select(AgentRun)
            .where(
                AgentRun.card_id == card.id,
                AgentRun.scope == PipelineScope.COLUMN,
                AgentRun.target == card.column,
            )
            .order_by(AgentRun.created_at)
        )
    ).all()
    latest: LatestRuns = {}
    for run in runs:
        latest[run.step_index] = run
    return steps, latest


def valid_run(steps: list[PipelineStep], latest: LatestRuns, i: int) -> AgentRun | None:
    """Latest run of step `i`, only if it ran the agent that is at step `i` now."""
    run = latest.get(i)
    if run is None or i >= len(steps) or run.agent_id != steps[i].agent_id:
        return None
    return run


def restart_blocker(card: TaskCard) -> ConflictError | None:
    """Card-level reason why no step can restart, if any."""
    if card.type == CardType.EPIC:
        return EpicCardAgentForbiddenError(CARD_EPIC_FORBIDDEN)
    if card.is_archived:
        return CardNotRestartableError(CARD_ARCHIVED)
    if card.status == CardStatus.RUNNING:
        return CardBusyError(CARD_BUSY)
    if card.status not in RESTARTABLE:
        return CardNotRestartableError(CARD_IDLE)
    return None


def run_blocker(card: TaskCard) -> ConflictError | None:
    """Card-level reason why a step cannot run on its own (Play), if any."""
    if card.type == CardType.EPIC:
        return EpicCardAgentForbiddenError(CARD_EPIC_FORBIDDEN)
    if card.is_archived:
        return CardNotRestartableError(CARD_ARCHIVED)
    if card.status in ACTIVE_RUN_CARD_STATUSES:
        return CardBusyError(CARD_BUSY)
    return None


def run_blocked_reason(card: TaskCard, steps: list[PipelineStep], latest: LatestRuns, i: int) -> str | None:
    """First reason why step `i` cannot run on its own (Play), or None when it can."""
    if (blocker := run_blocker(card)) is not None:
        return blocker.code
    run = valid_run(steps, latest, i)
    if run is not None and run.status not in RUNNABLE_STEP_STATUSES:
        return StepNotRunnableError.code
    return None


def previous_steps_done(steps: list[PipelineStep], latest: LatestRuns, i: int) -> bool:
    return all(
        (run := valid_run(steps, latest, j)) is not None and run.status == AgentRunStatus.SUCCESS for j in range(i)
    )


def can_stop(card: TaskCard, run: AgentRun | None) -> bool:
    return (
        card.status == CardStatus.RUNNING
        and run is not None
        and run.job_id == card.current_job_id
        and run.status == AgentRunStatus.RUNNING
    )


def restart_blocked_reason(card: TaskCard, steps: list[PipelineStep], latest: LatestRuns, i: int) -> str | None:
    if (blocker := restart_blocker(card)) is not None:
        return blocker.code
    if not previous_steps_done(steps, latest, i):
        return PreviousStepNotDoneError.code
    return None


def build_view(
    card: TaskCard,
    steps: list[PipelineStep],
    latest: LatestRuns,
    column_name: str,
    report: ChainReport | None = None,
) -> CardChainRead:
    items = []
    for i, step in enumerate(steps):
        run = valid_run(steps, latest, i)
        reason = restart_blocked_reason(card, steps, latest, i)
        run_reason = run_blocked_reason(card, steps, latest, i)
        items.append(
            ChainStepRead(
                step_index=i,
                agent_id=step.agent_id,
                agent=AgentSummary.model_validate(step.agent),
                agent_version=step.agent.version,
                chain_previous=step.chain_previous and i > 0,
                warnings=[] if report is None else report.for_step(card.column, i),
                latest_run=None if run is None else AgentRunRead.model_validate(run),
                status="not_run" if run is None else run.status,
                can_restart=reason is None,
                can_stop=can_stop(card, run),
                can_run=run_reason is None,
                restart_blocked_reason=reason,
                run_blocked_reason=run_reason,
            )
        )
    return CardChainRead(
        card_id=card.id,
        column=card.column,
        column_name=column_name,
        card_status=card.status,
        current_job_id=card.current_job_id,
        resume_step_index=card.resume_step_index,
        isolated_step_index=card.isolated_step_index,
        steps=items,
    )


async def build_chain_view(session: AsyncSession, card: TaskCard) -> CardChainRead:
    steps, latest = await load_chain(session, card)
    board = await session.get(KanbanBoard, card.board_id)
    report = None if board is None else await context_validation.validate_chain(session, board)
    return build_view(
        card, steps, latest, await board_service.column_name(session, card.board_id, card.column), report
    )


def previous_output_for(steps: list[PipelineStep], latest: LatestRuns, n: int) -> str | None:
    """Input of step `n` when the chain restarts there: the output of step `n - 1`, if `n` chains."""
    if n == 0 or n >= len(steps) or not steps[n].chain_previous:
        return None
    run = valid_run(steps, latest, n - 1)
    return run.output if run is not None and run.status == AgentRunStatus.SUCCESS else None


def _ensure_step(steps: list[PipelineStep], step_index: int, agent_id: uuid.UUID) -> None:
    if not 0 <= step_index < len(steps) or steps[step_index].agent_id != agent_id:
        raise ChainChangedError(CHAIN_CHANGED)


async def validate_restart(
    session: AsyncSession, card: TaskCard, step_index: int, agent_id: uuid.UUID
) -> tuple[list[PipelineStep], LatestRuns]:
    """Raises the contract's errors in order; returns the loaded chain for the dispatch."""
    if (blocker := restart_blocker(card)) is not None:
        raise blocker
    steps, latest = await load_chain(session, card)
    _ensure_step(steps, step_index, agent_id)
    if not previous_steps_done(steps, latest, step_index):
        raise PreviousStepNotDoneError(PREVIOUS_STEP_NOT_DONE)
    return steps, latest


async def validate_run_step(
    session: AsyncSession, card: TaskCard, step_index: int, agent_id: uuid.UUID
) -> PipelineStep:
    """Raises the contract's errors in order; returns the step to run on its own."""
    if (blocker := run_blocker(card)) is not None:
        raise blocker
    steps, latest = await load_chain(session, card)
    _ensure_step(steps, step_index, agent_id)
    if run_blocked_reason(card, steps, latest, step_index) is not None:
        raise StepNotRunnableError(STEP_NOT_RUNNABLE)
    return steps[step_index]


async def validate_stop(
    session: AsyncSession, card: TaskCard, step_index: int, agent_id: uuid.UUID
) -> tuple[list[PipelineStep], LatestRuns]:
    steps, latest = await load_chain(session, card)
    _ensure_step(steps, step_index, agent_id)
    if not can_stop(card, valid_run(steps, latest, step_index)):
        raise AgentNotRunningError(AGENT_NOT_RUNNING)
    return steps, latest


def validate_isolated_resume(
    steps: list[PipelineStep], latest: LatestRuns, step_index: int, agent_id: uuid.UUID | None
) -> None:
    """Re-checks a queued Play when dispatched: the step must still hold the agent requested.

    `latest` is kept for symmetry with `validate_resume`; the Play request itself stores the agent,
    so a changed agent is caught directly without relying on the latest run.
    """
    del latest
    if agent_id is None:
        raise ChainChangedError(CHAIN_CHANGED)
    _ensure_step(steps, step_index, agent_id)


def validate_resume(steps: list[PipelineStep], latest: LatestRuns, start: int) -> None:
    """Re-checks a queued restart when it is finally dispatched: the chain may have changed meanwhile.

    The agent originally asked for is not stored, so the latest run of the resumed step (of any
    agent) must belong to the agent now there; this catches a removed step whose successor moved in.
    """
    if start >= len(steps):
        raise ChainChangedError(CHAIN_CHANGED)
    run = latest.get(start)
    if run is not None and run.agent_id != steps[start].agent_id:
        raise ChainChangedError(CHAIN_CHANGED)
    if not previous_steps_done(steps, latest, start):
        raise PreviousStepNotDoneError(PREVIOUS_STEP_NOT_DONE)
