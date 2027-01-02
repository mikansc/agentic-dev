"""Kanban / job orchestration: column triggers, dispatch to Local Runners, auto-advance and archiving.

Every state change is committed first and then broadcast to the project's browser clients,
so the UI never shows a state that is not persisted.
"""

import asyncio
import contextlib
import logging
import re
import time
import uuid
from collections import defaultdict
from collections.abc import AsyncIterator, Iterable
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, cast, get_args

from sqlalchemy import ColumnElement, func, or_, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload, undefer
from pydantic import ValidationError

from app.core.agent_actions import denied_actions
from app.core.config import get_settings
from app.core.database import db
from app.core.harnesses import get_harness, required_harnesses
from app.models import (
    CARD_GENERATION_TARGET,
    Agent,
    AgentRun,
    AgentRunLog,
    AgentRunStatus,
    BoardColumn,
    AgentRunContext,
    CardHandoff,
    CardStatus,
    CardType,
    CloneStatus,
    ColumnRole,
    DiscoverIdea,
    DiscoverMessage,
    DiscoverTurn,
    DiscoverTurnKind,
    DiscoverTurnStatus,
    Epic,
    EpicStatus,
    HandoffOrigin,
    IdeaKind,
    KanbanBoard,
    LogStream,
    PipelineScope,
    PipelineStep,
    Project,
    ProjectRepository,
    TaskCard,
    TechDecision,
    TechRoundKind,
    UsageRecord,
    User,
)
from app.models.enums import AgentRunOutcome, JobKind, ModelHarness
from app.models.mixins import utcnow
from app.schemas.agents import AgentRunRead, FallbackInfo, FallbackSpec, RunWarning, StepSpec
from app.schemas.handoff import AgentHandoffRefs, HandoffContent, apply_produce
from app.schemas.slot_queue import SlotQueueItem, SlotQueueRead
from app.schemas.task_card import TaskCardRead
from app.schemas.ws_messages import (
    ADR_COMMENT_PROTOCOL_VERSION,
    CARD_CONTEXT_PROTOCOL_VERSION,
    HANDOFF_INVALID,
    AgentRunFinished,
    AgentRunStarted,
    AgentRunUpdated,
    CardEvent,
    CardLogEvent,
    DiscoverDispatch,
    DiscoverFinished,
    DiscoverLogEvent,
    DiscoverUpdatedEvent,
    DispatchDecision,
    DispatchEpic,
    EpicEvent,
    EpicFinished,
    EpicLogEvent,
    JobCancel,
    JobDispatch,
    JobFinished,
    LogStreamMsg,
    valid_github_pr_url,
    PlatformNotice,
    SlotQueueEvent,
    StepContext,
    WorktreeRelease,
    WorktreeSync,
)
from app.services import boards as board_service
from app.services import card_chain
from app.services import clones as clone_service
from app.services.card_chain import ACTIVE_RUN_CARD_STATUSES
from app.services import discover as discover_service
from app.services import epic_execution, epic_repositories
from app.services import fallback_errors
from app.services import handoffs as handoff_service
from app.services import project_repositories as repository_service
from app.services import projects as project_service
from app.services import provider_profiles as provider_profile_service
from app.services import runners as runner_service
from app.services import usage as usage_service
from app.services.connection_manager import (
    JOB_CLAIM_PROTOCOL_VERSION,
    MULTI_REPO_PROTOCOL_VERSION,
    ActiveJob,
    ConnectionManager,
    RunnerConnection,
    manager,
)
from app.services.discover_envelope import render_transcript
from app.services.log_writer import LogWriter, PendingLog
from app.services.errors import (
    BoardNotFoundError,
    CardBusyError,
    CardNotEditableError,
    ConflictError,
    DiscoverAgentMissingError,
    EpicCardAgentForbiddenError,
    EpicCompletionBlockedError,
    JobRunningError,
    NotFoundError,
    ProviderProfileUnavailableError,
    ValidationFailed,
)

logger = logging.getLogger(__name__)

# A pre-v12 runner cannot honor the step's effort and runs the CLI default; the platform warns about it
# without blocking the job (epic f075e931, D10/D14).
EFFORT_IGNORED_CODE = "effort_ignored"
EFFORT_IGNORED_MESSAGE = "O runner desta máquina não suporta esforço; a etapa executou com o padrão da CLI."

# Column key -> built-in runner actions executed before the column's agents. Only the default
# columns have them: custom columns (c_<hex>) run just their agents (feature 026, research R8).
COLUMN_ACTIONS: dict[str, list[str]] = {
    "review": ["ensure_pull_request"],
}

RETRYABLE = {CardStatus.FAILED, CardStatus.RUNNER_DISCONNECTED, CardStatus.CANCELLED, CardStatus.QUEUED}
# Card statuses of the project's queue: `queued` waits for a runner, `waiting_slot` for a free slot.
QUEUE_CARD_STATUSES = (CardStatus.QUEUED, CardStatus.WAITING_SLOT)
# Statuses of a card waiting to be dispatched, which keep `queued_at` and the restart's step (RF-03).
WAITING_CARD_STATUSES = (*QUEUE_CARD_STATUSES, CardStatus.WAITING_CLONE)
# Shown in the card's `last_error` while it waits in the queue because the owner's runners only speak a protocol
# below the one card jobs need (epic 04edd5a0, D5, RF-22): such a runner would not run the chain with context per step.
OUTDATED_RUNNER_FOR_CARD = (
    f"Runner desatualizado: para executar cards, o servidor exige o protocolo {CARD_CONTEXT_PROTOCOL_VERSION}. "
    "Atualize o agentic-runner; o card segue na fila e roda quando houver um runner atualizado."
)

WorktreeKind = Literal["card", "epic"]
# Why a column was triggered: `auto` is a reaction of the platform (entry in a column, auto-advance,
# end of a job, epic-created cards) and respects the card's agentic flag; `manual` is a user action
# (retry, restart, queue drain) that always runs agents (D3, D17).
ExecutionOrigin = Literal["auto", "manual"]

# Owners whose slot lock the current task already holds: `drain_queue` dispatches through the same
# code as a direct dispatch without acquiring the (non-reentrant) lock again (research R10).
_held_slot_locks: ContextVar[frozenset[uuid.UUID]] = ContextVar("held_slot_locks", default=frozenset())


def _fallback_spec(snapshot: dict[str, Any]) -> FallbackSpec | None:
    """The agent's fallback model from its snapshot, or None without one (a custom command never has one, D1)."""
    if not snapshot.get("fallback_model") or snapshot.get("command"):
        return None
    return FallbackSpec(
        model=snapshot["fallback_model"],
        title=snapshot.get("fallback_model_title"),
        harness=snapshot.get("fallback_harness") or ModelHarness.CLAUDE.value,
        effort=snapshot.get("fallback_effort"),
    )


def step_specs(
    steps: list[PipelineStep],
    start_index: int = 0,
    *,
    isolated: bool = False,
    include_fallback: bool = False,
    restrict: bool = False,
) -> list[StepSpec]:
    """Snapshots each step's agent as it is now: later edits only affect later dispatches.

    From `start_index` on (a restarted chain), keeping each step's original index; `isolated` takes
    only the step at `start_index` (Play). `include_fallback` attaches the agent's fallback model, and only
    `_send_card_job` asks for it: epic, discover and card generation steps never carry one (RF-08, D2).
    `restrict` marks the step with the agent's selected actions and what the runner must deny (epic 1cc2aba3,
    D5, D6): also only `_send_card_job` asks for it. A step delivers a handoff when its manifest has a `produce`.
    """
    specs: list[StepSpec] = []
    for i, s in enumerate(steps):
        if not (i == start_index if isolated else i >= start_index):
            continue
        snapshot = s.agent.snapshot()
        spec = StepSpec(step_index=i, agent_id=s.agent_id, **snapshot)
        spec.produces = handoff_service.produce_from_manifest(snapshot.get("context_manifest")) is not None
        if include_fallback:
            spec.fallback = _fallback_spec(snapshot)
        if restrict:
            spec.restricted = True
            spec.actions = sorted(set(snapshot.get("actions") or []))
            spec.denied_actions = denied_actions(spec.actions)
        specs.append(spec)
    return specs


def is_final_column(column: BoardColumn | None) -> bool:
    """Whether `column` is the final column of its board (by role, never by key; issue #681)."""
    return column is not None and column.role == ColumnRole.FINAL


def platform_notices_for(
    card: TaskCard, steps: list[PipelineStep], job_indexes: list[int], step_index: int, *, in_final: bool
) -> list[PlatformNotice]:
    """The platform notices `step_index` receives (epic 04edd5a0, D8): the card's pending notices go to the steps of
    the job that write in the column, or to the job's first step when none writes. Independent of the manifest."""
    if not card.platform_notices or in_final or not job_indexes:
        return []
    writers = [i for i in job_indexes if i < len(steps) and steps[i].agent.can_write]
    if step_index not in (writers or job_indexes[:1]):
        return []
    return [PlatformNotice.model_validate(n) for n in card.platform_notices]


def _clear_pending_execution(card: TaskCard) -> None:
    """Clears the pending execution marks of a card: resume/isolated step, queue place and auto-resume flag."""
    card.resume_step_index = None
    card.isolated_step_index = None
    card.isolated_agent_id = None
    card.queued_at = None
    card.auto_resume_pending = False


def active_card_filter() -> ColumnElement[bool]:
    """Cards that are standalone or belong to an active epic (feature 014).

    Use with `outerjoin(Epic, Epic.id == TaskCard.epic_id)`.
    """
    return or_(TaskCard.epic_id.is_(None), Epic.archived_at.is_(None))


async def set_requester(session: AsyncSession, card: TaskCard, user_id: uuid.UUID) -> None:
    """Records who triggered the card's dispatch (D1) with the user loaded too, so the card events that
    follow carry the new requester (D13) rather than the one loaded before."""
    card.requested_by_id = user_id
    card.requested_by_user = await session.get(User, user_id)


def branch_name_for(card: TaskCard) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", card.title.lower()).strip("-")[:40].strip("-") or "task"
    return f"feature/{str(card.id)[:8]}-{slug}"


@dataclass(frozen=True, slots=True)
class _LogMeta:
    """Board data of a card's log row, resolved once per job instead of once per chunk (D15)."""

    card_id: uuid.UUID
    board_id: uuid.UUID
    column: str
    project_id: uuid.UUID


@dataclass(frozen=True, slots=True)
class _LostCardJob:
    """A card job whose runner session was lost and which stays reserved for the reconnect grace (v15).

    The agent may still be running on the machine: a reconnection that claims the job adopts this record
    instead of failing the card. Past `deadline`, `expire_lost_jobs` fails it as `runner_disconnected`.
    `runner_id` is None for records rebuilt at startup, when the old process no longer remembers the machine.
    """

    job_id: uuid.UUID
    card_id: uuid.UUID
    project_id: uuid.UUID
    owner_id: uuid.UUID | None
    runner_id: uuid.UUID | None
    runner_name: str
    job: ActiveJob
    last_error: str
    deadline: float


@dataclass(frozen=True, slots=True)
class _DiscoverLogMeta:
    """Where a discover job's activity goes, resolved once per job instead of once per chunk (D16)."""

    idea_id: uuid.UUID
    project_id: uuid.UUID
    turn_id: uuid.UUID | None


# Mirrors the runner's default when a declared error carries no reason (verdict.py).
DECLARED_ERROR_WITHOUT_REASON = "Agent declared error without a reason"
# How long a cancelled job's final buffered LOG_STREAM frames are accepted after JOB_CANCEL: the runner
# flushes its coalesced buffer after the cancel, when the job already left active_jobs (D6).
DRAINING_LOG_TTL_SECONDS = 60.0
HANDOFF_ERROR_PREFIX = "Invalid handoff:"
# Card message (pt-BR) of a producer that left no usable handoff; the run keeps `Invalid handoff:` (D17).
HANDOFF_INVALID_MESSAGE = (
    'O agente "{agent}" não entregou um handoff válido ({detail}). A execução foi interrompida e o '
    "próximo agente não rodou; ajuste o agente e tente novamente."
)
STEP_CONTEXT_FAILED = "Não foi possível compor o contexto do próximo agente. A execução foi interrompida; tente novamente."


def _derive_run_outcome(
    status: AgentRunStatus, msg: AgentRunFinished
) -> tuple[AgentRunOutcome | None, str | None]:
    """The run's outcome and reason (feature 039, data-model.md): the declared verdict or, absent one,
    the final status; skipped/cancelled runs stay NULL. The status wins over a declared success on a
    failed run, and the reason is truncated to 500 as a guard."""
    if status == AgentRunStatus.SUCCESS:
        reason = msg.outcome_reason if msg.outcome == "success" and msg.outcome_reason else None
        return AgentRunOutcome.SUCCESS, reason[:500] if reason else None
    if status == AgentRunStatus.FAILED:
        if msg.outcome == "error":
            reason = msg.outcome_reason or DECLARED_ERROR_WITHOUT_REASON
        else:
            reason = msg.error or "Agent job failed"
        return AgentRunOutcome.ERROR, reason[:500]
    return None, None


def _run_snapshot(spec: StepSpec) -> dict[str, Any]:
    """The agent snapshot persisted on a run. The fallback goes along (without `agent_env`) only when dispatched,
    so the end of a run from a pre-v17 runner knows the step had one (D2). A restricted (card) step also records the
    selected actions and the mark, so the run shows what its agent could reach (epic 1cc2aba3, D5)."""
    snapshot = spec.model_dump(
        mode="json",
        include={"name", "model", "harness", "prompt", "skills", "command", "can_write", "effort", "version"},
    )
    if spec.fallback is not None:
        snapshot["fallback"] = spec.fallback.model_dump(mode="json", exclude={"agent_env"})
    if spec.restricted:
        snapshot["actions"] = list(spec.actions)
        snapshot["restricted"] = True
    return snapshot


# The primary attempt's logs kept for on-demand reading (D5): the tail, cut again here whatever the runner sent.
MAX_FALLBACK_PRIMARY_LOG_BYTES = 256 * 1024
# Fallback outcomes in which the fallback model actually ran, so it has a call of its own (attempt 2, D5).
FALLBACK_RAN_STATUSES = ("success", "failed", "cancelled")


def _reason_code(value: str | None) -> fallback_errors.FallbackReasonCode | None:
    """The reason code when it is one of the fixed ones (D10); an unknown one from a runner is dropped."""
    if value not in get_args(fallback_errors.FallbackReasonCode):
        return None
    return cast(fallback_errors.FallbackReasonCode, value)


def _fallback_info(run: AgentRun, msg: AgentRunFinished, *, logs_available: bool, logs_truncated: bool) -> dict[str, Any]:
    """`fallback_info` of a run whose v17 runner reported a fallback (D2/D5): what the fallback did and why the
    primary failed. The primary's call id is added once recorded; its logs live in `fallback_primary_logs`."""
    assert msg.fallback is not None
    primary = msg.primary_attempt
    snapshot = run.agent_snapshot or {}
    info = FallbackInfo(
        **msg.fallback.model_dump(),
        reason_code=_reason_code(primary.reason_code) if primary is not None else None,
        reason_summary=primary.reason_summary if primary is not None else None,
        primary_model=primary.model if primary is not None else snapshot.get("model"),
        primary_harness=(primary.harness if primary is not None else None) or snapshot.get("harness"),
        primary_effort=snapshot.get("effort"),
        primary_error=primary.error if primary is not None else None,
        primary_logs_available=logs_available,
        primary_logs_truncated=logs_truncated,
    )
    return info.model_dump(mode="json")


_FALLBACK_LOG_REDACTION_MARGIN_BYTES = 16 * 1024


def _primary_logs(msg: AgentRunFinished | DiscoverFinished) -> tuple[str | None, bool]:
    """The primary attempt's logs to keep (D5) and whether they were cut: bounded before redaction so an
    oversized payload cannot stall the event loop, then redacted again here and limited to the last
    `MAX_FALLBACK_PRIMARY_LOG_BYTES`."""
    primary = msg.primary_attempt
    if primary is None or not primary.logs:
        return None, False
    raw_text = primary.logs
    truncated = primary.logs_truncated
    pre_limit = MAX_FALLBACK_PRIMARY_LOG_BYTES + _FALLBACK_LOG_REDACTION_MARGIN_BYTES
    if len(raw_text) > pre_limit:
        raw_text = raw_text[-pre_limit:]
        truncated = True
    raw_bytes = raw_text.encode("utf-8", errors="ignore")
    if len(raw_bytes) > pre_limit:
        raw_text = raw_bytes[-pre_limit:].decode("utf-8", errors="ignore")
        truncated = True
    text = fallback_errors.redact_text(raw_text)
    encoded = text.encode("utf-8")
    if len(encoded) > MAX_FALLBACK_PRIMARY_LOG_BYTES:
        # Cut on the byte limit, dropping a character split at the cut.
        text = encoded[-MAX_FALLBACK_PRIMARY_LOG_BYTES:].decode("utf-8", errors="ignore")
        truncated = True
    return text, truncated


async def _record_run_usage(session: AsyncSession, run: AgentRun, msg: AgentRunFinished) -> None:
    """The run's calls (D5): one per attempt when its fallback was triggered, else a single one.

    The primary that failed is attempt 1, `failed` and priced on its own harness, so it counts as **Desperdício**
    like any failed call; the fallback, when it ran, is attempt 2 with the step's final status, priced on the
    fallback's harness. `fallback_info.primary_usage_record_id` points to attempt 1."""
    primary = msg.primary_attempt
    first: UsageRecord | None = None
    final_status = run.status.value
    if msg.fallback is None:
        first = await usage_service.record_usage_safely(session, run=run, run_status=final_status, usage=msg.usage)
    elif primary is None:
        # Payload without `primary_attempt`: never alias the fallback's record as `primary_usage_record_id`.
        fallback_ran = msg.fallback.status in FALLBACK_RAN_STATUSES and (
            msg.fallback.status != "cancelled" or msg.usage is not None
        )
        await usage_service.record_usage_safely(
            session,
            run=run,
            run_status=final_status,
            usage=msg.usage,
            attempt_index=2 if fallback_ran else 1,
            harness_override=msg.fallback.harness if fallback_ran else None,
        )
    else:
        first = await usage_service.record_usage_safely(
            session,
            run=run,
            run_status=AgentRunStatus.FAILED.value,
            usage=primary.usage,
            attempt_index=1,
            harness_override=primary.harness,
        )
        # A fallback cancelled before it started (while announced) never ran: no call of its own.
        if msg.fallback.status in FALLBACK_RAN_STATUSES and (msg.fallback.status != "cancelled" or msg.usage is not None):
            await usage_service.record_usage_safely(
                session,
                run=run,
                run_status=final_status,
                usage=msg.usage,
                attempt_index=2,
                harness_override=msg.fallback.harness,
            )
    if first is not None and isinstance(run.fallback_info, dict):
        # A new dict: the JSON column only tracks reassignment.
        run.fallback_info = {**run.fallback_info, "primary_usage_record_id": str(first.id)}


RUNNER_UNAWARE_OF_HARNESS_DETAIL = "não executado: o Runner desta máquina não reconhece o {tool}. Atualize o Runner."


def _runner_unaware_of_fallback_harness(
    conn: RunnerConnection, info: dict[str, Any], run_error: str | None
) -> tuple[dict[str, Any], str | None]:
    """The reported `fallback_info` and step error, with the reason of a fallback the machine's Runner could not
    even try for lack of the harness (epic 0a700664, D8): a Runner below the harness' `min_protocol` reports
    `unavailable_harness` as an unknown tool, so the cloud says what to do: update the Runner. The primary's failure
    stays in its own attempt. Anything else is returned as reported."""
    if info.get("status") != "unavailable_harness" or not info.get("harness"):
        return info, run_error
    try:
        spec = get_harness(str(info["harness"]))
    except ValueError:
        return info, run_error
    if conn.protocol_version >= spec.min_protocol:
        return info, run_error
    detail = RUNNER_UNAWARE_OF_HARNESS_DETAIL.format(tool=spec.display_name)
    composed = fallback_errors.compose_failure(info.get("primary_error"), fallback_errors.fallback_label(info), detail)
    return {**info, "error": detail}, composed


def _outdated_runner_fallback(conn: RunnerConnection, run: AgentRun, msg: AgentRunFinished) -> dict[str, Any] | None:
    """`fallback_info` of a failed step whose fallback a pre-v17 runner could not run (D2, RF-14), or None.

    Only when the step was dispatched with a fallback and the primary failed for an eligible reason: the
    conservative classifier runs on `error` only, never on a declared error verdict, a permission denial or
    an invalid handoff."""
    fallback = (run.agent_snapshot or {}).get("fallback")
    if msg.status != "failed" or conn.supports_fallback or msg.fallback is not None or not isinstance(fallback, dict):
        return None
    trigger = fallback_errors.classify_pre_v17_failure(
        error=msg.error,
        output=msg.output,
        outcome=msg.outcome,
        permission_denied=any(w.code == "permission_denied" for w in msg.warnings),
        format_error=bool(msg.error and msg.error.startswith("Invalid handoff")),
    )
    if trigger is None:
        return None
    snapshot = run.agent_snapshot or {}
    info = FallbackInfo(
        status="outdated_runner",
        model=fallback.get("model"),
        title=fallback.get("title"),
        harness=fallback.get("harness"),
        effort=fallback.get("effort"),
        error=fallback_errors.OUTDATED_RUNNER_DETAIL,
        reason_code=trigger.reason_code,
        reason_summary=trigger.summary_pt_br,
        primary_model=snapshot.get("model"),
        primary_harness=snapshot.get("harness"),
        primary_effort=snapshot.get("effort"),
        primary_error=msg.error,
    )
    return info.model_dump(mode="json")


def _turn_fallback_info(
    turn: DiscoverTurn, msg: DiscoverFinished, *, logs_available: bool, logs_truncated: bool
) -> dict[str, Any]:
    """`fallback_info` of a discover/technical turn whose v22 runner reported a fallback (epic 3d2a411e, D2/D5)."""
    assert msg.fallback is not None
    primary = msg.primary_attempt
    snapshot = turn.agent_snapshot or {}
    info = FallbackInfo(
        **msg.fallback.model_dump(),
        reason_code=_reason_code(primary.reason_code) if primary is not None else None,
        reason_summary=primary.reason_summary if primary is not None else None,
        primary_model=primary.model if primary is not None else snapshot.get("model"),
        primary_harness=(primary.harness if primary is not None else None) or snapshot.get("harness"),
        primary_effort=snapshot.get("effort"),
        primary_error=primary.error if primary is not None else None,
        primary_logs_available=logs_available,
        primary_logs_truncated=logs_truncated,
    )
    return info.model_dump(mode="json")


def _outdated_runner_turn_fallback(
    conn: RunnerConnection, turn: DiscoverTurn, msg: DiscoverFinished
) -> dict[str, Any] | None:
    """`fallback_info` of a failed turn whose fallback a runner below v22 could not run (epic 3d2a411e, D2/RF-11)."""
    fallback = (turn.agent_snapshot or {}).get("fallback")
    if (
        msg.status != "failed"
        or conn.supports_discover_fallback
        or msg.fallback is not None
        or not isinstance(fallback, dict)
    ):
        return None
    trigger = fallback_errors.classify_pre_v17_failure(error=msg.error, output=msg.output)
    if trigger is None:
        return None
    snapshot = turn.agent_snapshot or {}
    info = FallbackInfo(
        status="outdated_runner",
        model=fallback.get("model"),
        title=fallback.get("title"),
        harness=fallback.get("harness"),
        effort=fallback.get("effort"),
        error=fallback_errors.OUTDATED_RUNNER_DETAIL,
        reason_code=trigger.reason_code,
        reason_summary=trigger.summary_pt_br,
        primary_model=snapshot.get("model"),
        primary_harness=snapshot.get("harness"),
        primary_effort=snapshot.get("effort"),
        primary_error=msg.error,
    )
    return info.model_dump(mode="json")


async def _record_turn_usage(
    session: AsyncSession, idea: DiscoverIdea, turn: DiscoverTurn, msg: DiscoverFinished
) -> None:
    """The turn's calls (epic 3d2a411e, D5): one per attempt when its fallback was triggered, else a single one.

    The failed primary is attempt 1 (`failed`, priced on its own harness, counted in **Desperdício**);
    the fallback, when it ran, is attempt 2 with the turn's persisted final status (`turn_run_status(turn)`),
    priced on the fallback's harness. `fallback_info.primary_usage_record_id` points to attempt 1."""
    primary = msg.primary_attempt
    first: UsageRecord | None = None
    final_status = usage_service.turn_run_status(turn)
    common = {"turn": turn, "project_id": idea.project_id, "idea_kind": idea.kind}
    if msg.fallback is None:
        first = await usage_service.record_usage_safely(session, run_status=final_status, usage=msg.usage, **common)
    elif primary is None:
        fallback_ran = msg.fallback.status in FALLBACK_RAN_STATUSES and (
            msg.fallback.status != "cancelled" or msg.usage is not None
        )
        await usage_service.record_usage_safely(
            session,
            run_status=final_status,
            usage=msg.usage,
            attempt_index=2 if fallback_ran else 1,
            harness_override=msg.fallback.harness if fallback_ran else None,
            **common,
        )
    else:
        first = await usage_service.record_usage_safely(
            session,
            run_status=AgentRunStatus.FAILED.value,
            usage=primary.usage,
            attempt_index=1,
            harness_override=primary.harness,
            **common,
        )
        if msg.fallback.status in FALLBACK_RAN_STATUSES and (msg.fallback.status != "cancelled" or msg.usage is not None):
            await usage_service.record_usage_safely(
                session,
                run_status=final_status,
                usage=msg.usage,
                attempt_index=2,
                harness_override=msg.fallback.harness,
                **common,
            )
    if first is not None and isinstance(turn.fallback_info, dict):
        turn.fallback_info = {**turn.fallback_info, "primary_usage_record_id": str(first.id)}


class Orchestrator:
    def __init__(self, connections: ConnectionManager) -> None:
        self.connections = connections
        self._log_seq: dict[uuid.UUID, int] = defaultdict(int)
        # Card metadata of each job's log rows, cached until the job ends (D15).
        self._log_meta: dict[uuid.UUID, _LogMeta] = {}
        # Cancelled jobs whose final LOG_STREAM frames still arrive after JOB_CANCEL:
        # job_id -> (runner_id, expiry) (D6).
        self._draining_log_jobs: dict[uuid.UUID, tuple[uuid.UUID, float]] = {}
        # Epic → project of the epic's live logs: resolved once per epic job instead of once per frame (D15).
        self._epic_projects: dict[uuid.UUID, uuid.UUID] = {}
        self._epic_jobs: dict[uuid.UUID, uuid.UUID] = {}
        # Discover job → (idea, project, turn) of its live logs, resolved once per job (D16).
        self._discover_logs: dict[uuid.UUID, _DiscoverLogMeta] = {}
        # Batched persistence of card logs, decoupled from the WebSocket receive loop (D14).
        self._log_writer = LogWriter()
        # One lock per owner around every "is there a free slot -> dispatch" decision: a machine's slots
        # are shared by all the owner's projects, so the decision is owner-wide (AD-137, research R10).
        self._slot_locks: dict[uuid.UUID, asyncio.Lock] = {}
        # Card jobs whose runner was lost and that still wait for a reclaiming reconnection (v15): in memory
        # only, like the sessions themselves; a backend restart rebuilds it from the cards left RUNNING.
        self._lost_jobs: dict[uuid.UUID, _LostCardJob] = {}
        self._lost_lock = asyncio.Lock()
        # Last post-step pipeline task of each card job (epic 04edd5a0, D18): the steps of a job are handled in order,
        # off the receive loop, and `JOB_FINISHED` waits for the last one.
        self._step_tasks: dict[uuid.UUID, asyncio.Task[None]] = {}

    def start_log_writer(self) -> None:
        """Starts the batched log writer with the app (D14); no job is in flight at startup."""
        self._log_writer.start()

    async def stop_log_writer(self) -> None:
        """Persists what is still queued and stops the writer before the database is disposed."""
        await self._log_writer.stop()

    async def _flush_logs(self, reason: str) -> None:
        """Barrier before a control event: a lost batch is logged and the event goes on (D12)."""
        result = await self._log_writer.flush()
        if not result.ok:
            logger.error(
                "Log flush before %s failed (pending=%d, failed_batches=%d, dropped=%d); continuing",
                reason,
                result.pending,
                self._log_writer.failed_batches,
                self._log_writer.dropped,
            )

    @contextlib.asynccontextmanager
    async def _slot_lock(self, owner_id: uuid.UUID) -> AsyncIterator[None]:
        """Serializes slot decisions of an owner. A task that already holds it (the dispatches made by
        `drain_queue`) goes straight through instead of deadlocking on itself."""
        held = _held_slot_locks.get()
        if owner_id in held:
            yield
            return
        lock = self._slot_locks.setdefault(owner_id, asyncio.Lock())
        async with lock:
            token = _held_slot_locks.set(held | {owner_id})
            try:
                yield
            finally:
                _held_slot_locks.reset(token)

    # ---------- broadcasting ----------

    async def broadcast_card(self, card: TaskCard) -> None:
        await self.connections.broadcast(
            card.project_id, CardEvent(card=TaskCardRead.model_validate(card).model_dump(mode="json"))
        )

    async def notify_runner_status(self, owner_id: uuid.UUID, projects: Iterable[uuid.UUID] = ()) -> None:
        """RUNNER_STATUS to the owner's browser sockets only, no user hears of another's machines (D8): the
        /runner page always, the owner's sockets of `projects` (those whose machines changed)."""
        await self.connections.send_runner_status(owner_id, projects)

    # ---------- slot queue (feature 028) ----------

    @staticmethod
    async def _queued_cards(
        session: AsyncSession, project_id: uuid.UUID, statuses: Iterable[CardStatus]
    ) -> list[TaskCard]:
        """Cards of every board waiting in the project's queue, oldest first."""
        return list(
            (
                await session.scalars(
                    select(TaskCard)
                    .outerjoin(Epic, Epic.id == TaskCard.epic_id)
                    .where(
                        TaskCard.project_id == project_id,
                        TaskCard.status.in_(tuple(statuses)),
                        TaskCard.is_archived.is_(False),
                        active_card_filter(),
                    )
                    .order_by(TaskCard.queued_at, TaskCard.id)
                )
            ).all()
        )

    @staticmethod
    async def _queued_epics(
        session: AsyncSession,
        project_id: uuid.UUID | None = None,
        *,
        owner_id: uuid.UUID | None = None,
    ) -> list[Epic]:
        """Active epics whose job (prepare, update_adrs, generate_cards) waits to be dispatched (US4).

        `project_id` limits it to one project; `owner_id` to the epics the user triggered (AD-137).
        A job waiting for the project's clone is not in the queue: its resume is explicit, after the
        clone (epic 3a00a718, D2)."""
        query = select(Epic).where(
            Epic.job_queued_at.is_not(None),
            Epic.job_id.is_(None),
            Epic.waiting_clone_at.is_(None),
            Epic.job_action.in_(epic_execution.SLOT_ACTIONS),
            Epic.archived_at.is_(None),
        )
        if project_id is not None:
            query = query.where(Epic.project_id == project_id)
        if owner_id is not None:
            query = query.where(Epic.requested_by_id == owner_id)
        return list((await session.scalars(query.order_by(Epic.job_queued_at, Epic.id))).all())

    async def _queue(
        self, session: AsyncSession, project_id: uuid.UUID, card_statuses: Iterable[CardStatus]
    ) -> list[TaskCard | Epic]:
        """The project's single FIFO queue of cards and epic jobs by `queued_at`, then `id` (research R5)."""
        items: list[TaskCard | Epic] = [*await self._queued_cards(session, project_id, card_statuses)]
        items += await self._queued_epics(session, project_id)
        return sorted(items, key=self._queue_key)

    @staticmethod
    def _queue_key(item: TaskCard | Epic) -> tuple[bool, datetime | None, uuid.UUID]:
        queued_at = item.job_queued_at if isinstance(item, Epic) else item.queued_at
        return (queued_at is not None, queued_at, item.id)

    @staticmethod
    async def _owner_cards(
        session: AsyncSession, owner_id: uuid.UUID, statuses: Iterable[CardStatus]
    ) -> list[TaskCard]:
        """Cards the user triggered, in any of their projects, oldest first (D6)."""
        return list(
            (
                await session.scalars(
                    select(TaskCard)
                    .outerjoin(Epic, Epic.id == TaskCard.epic_id)
                    .where(
                        TaskCard.requested_by_id == owner_id,
                        TaskCard.status.in_(tuple(statuses)),
                        TaskCard.is_archived.is_(False),
                        active_card_filter(),
                    )
                    .order_by(TaskCard.queued_at, TaskCard.id)
                )
            ).all()
        )

    async def _owner_queue(
        self,
        session: AsyncSession,
        owner_id: uuid.UUID,
        card_statuses: Iterable[CardStatus] = QUEUE_CARD_STATUSES,
    ) -> list[TaskCard | Epic]:
        """The user's queue across every project, in global arrival order: one machine's slots are
        shared by all of the owner's projects, so its queue is drained owner-wide (AD-137, D6)."""
        items: list[TaskCard | Epic] = [*await self._owner_cards(session, owner_id, card_statuses)]
        items += await self._queued_epics(session, owner_id=owner_id)
        return sorted(items, key=self._queue_key)

    async def _queue_not_empty(
        self,
        session: AsyncSession,
        owner_id: uuid.UUID | None,
        *,
        except_card: uuid.UUID | None = None,
        except_epic: uuid.UUID | None = None,
    ) -> bool:
        """Whether a card or an epic job of the user is waiting for a free slot, in any of their projects
        (the queue is drained across the owner's projects, D6)."""
        if owner_id is None:
            return False
        if any(
            epic.id != except_epic
            for epic in await self._queued_epics(session, owner_id=owner_id)
        ):
            return True
        card = await session.scalar(
            select(TaskCard.id)
            .outerjoin(Epic, Epic.id == TaskCard.epic_id)
            .where(
                TaskCard.requested_by_id == owner_id,
                TaskCard.status == CardStatus.WAITING_SLOT,
                TaskCard.is_archived.is_(False),
                active_card_filter(),
                *([TaskCard.id != except_card] if except_card is not None else []),
            )
            .limit(1)
        )
        return card is not None

    async def slot_queue(self, session: AsyncSession, project_id: uuid.UUID) -> SlotQueueRead:
        """Items of the project waiting for a free slot, with their position in the queue of their owner:
        a machine's slots serve every project of the owner, so the position is owner-wide (AD-137)."""
        queue = await self._queue(session, project_id, (CardStatus.WAITING_SLOT,))
        # An epic job waits for a slot only when the user who asked for it has a machine online;
        # otherwise it waits for a runner, like `queued` cards.
        queue = [
            item
            for item in queue
            if not isinstance(item, Epic)
            or self.connections.has_runner_for(item.requested_by_id, item.project_id, any_machine=True)
        ]
        positions: dict[uuid.UUID, int] = {}
        for owner_id in sorted({item.requested_by_id for item in queue if item.requested_by_id is not None}):
            owner_queue = [
                item
                for item in await self._owner_queue(session, owner_id, (CardStatus.WAITING_SLOT,))
                if not isinstance(item, Epic)
                or self.connections.has_runner_for(owner_id, item.project_id, any_machine=True)
            ]
            positions.update({item.id: position for position, item in enumerate(owner_queue, start=1)})
        items: list[SlotQueueItem] = []
        for fallback, item in enumerate(queue, start=1):
            position = positions.get(item.id, fallback)
            if isinstance(item, Epic):
                items.append(SlotQueueItem(kind="epic", epic_id=item.id, position=position))
            else:
                items.append(SlotQueueItem(kind="card", card_id=item.id, board_id=item.board_id, position=position))
        return SlotQueueRead(items=items)

    async def broadcast_slot_queue(self, project_id: uuid.UUID) -> None:
        async with db.session() as session:
            queue = await self.slot_queue(session, project_id)
        await self.connections.broadcast(project_id, SlotQueueEvent(project_id=project_id, items=queue.items))

    async def _card_required_harnesses(self, session: AsyncSession, card: TaskCard) -> frozenset[str]:
        steps = await board_service.get_column_steps(session, card.board_id, card.column)
        if card.isolated_step_index is not None:
            return required_harnesses(step_specs(steps, card.isolated_step_index, isolated=True))
        start = card.resume_step_index or 0
        return required_harnesses(step_specs(steps, start))

    async def _epic_required_harnesses(self, session: AsyncSession, epic: Epic) -> frozenset[str]:
        if epic.job_action != epic_execution.GENERATE_CARDS:
            return frozenset()
        steps = await project_service.get_steps(
            session, epic.project_id, PipelineScope.CARD_GENERATION, CARD_GENERATION_TARGET
        )
        if not steps:
            return frozenset()
        return required_harnesses(step_specs(steps))

    async def drain_queue(self, owner_id: uuid.UUID) -> None:
        """Dispatches the owner's queue, oldest first, while one of their machines has a free slot
        (FR-021, FR-022). The queue spans every project of the owner, in global arrival order, so a slot
        freed in one project starts a card of another (D6).

        Called whenever a slot may have opened for this owner: a job finished, a machine connected or
        started serving a project. Cards go through `trigger_column` (the column's agents, a queued
        restart and the handoff of the moment, research R23). SLOT_QUEUE goes out for the projects that
        had waiting items.
        """
        async with self._slot_lock(owner_id):
            touched: set[uuid.UUID] = set()
            async with db.session() as session:
                queue = await self._owner_queue(session, owner_id)
                for item in queue:
                    epic_job = isinstance(item, Epic)
                    harnesses = (
                        await self._epic_required_harnesses(session, item)
                        if isinstance(item, Epic)
                        else await self._card_required_harnesses(session, item)
                    )
                    auto_resume = isinstance(item, TaskCard) and item.auto_resume_pending
                    if self.connections.dispatchable_runners(owner_id) and not self.connections.has_compatible_runner(
                        owner_id, harnesses
                    ):
                        if isinstance(item, Epic):
                            await self.dispatch_epic_job(session, item, inherit_slot=True)
                        else:
                            await self.trigger_column(
                                session, item, inherit_slot=True, retry=auto_resume, origin="manual"
                            )
                        touched.add(item.project_id)
                        continue
                    # Card jobs only go to runners at protocol 23 (context per step, epic 04edd5a0, D5); epic jobs take any.
                    min_protocol = None if epic_job else CARD_CONTEXT_PROTOCOL_VERSION
                    # A card runs in its target repository: only a machine with that clone can take it (R1).
                    target, by_repo = (
                        (item.project_id, False)
                        if isinstance(item, Epic)
                        else await self._dispatch_target(session, item)
                    )
                    if isinstance(item, TaskCard) and item.status == CardStatus.QUEUED:
                        # A queued card waits for a machine of the owner; one online without the target
                        # repository's clone makes it wait for the clone instead, through the same dispatch (D1, RF-02).
                        if self.connections.needs_clone(
                            owner_id, target, harnesses=harnesses, min_protocol=min_protocol, repository=by_repo
                        ):
                            await self.trigger_column(
                                session, item, inherit_slot=True, retry=auto_resume, origin="manual"
                            )
                            continue
                        if not self.connections.has_runner_for(
                            owner_id, target, harnesses=harnesses, min_protocol=min_protocol, repository=by_repo
                        ):
                            continue
                    if (
                        self.connections.pick_runner(
                            owner_id,
                            target,
                            any_machine=epic_job,
                            harnesses=harnesses,
                            min_protocol=min_protocol,
                            repository=by_repo,
                        )
                        is None
                    ):
                        continue
                    # The head of the queue takes the free slot: no "queue not empty" check.
                    if isinstance(item, Epic):
                        await self.dispatch_epic_job(session, item, inherit_slot=True)
                    else:
                        # The entry into the queue was already decided; draining does not re-evaluate
                        # the agentic flag (D17).
                        await self.trigger_column(
                            session, item, inherit_slot=True, retry=auto_resume, origin="manual"
                        )
                    touched.add(item.project_id)
                # Every slot is busy: cards of this owner in a project with a serving machine online now
                # wait for a slot, keeping their place (research R19). Others stay `queued`.
                leftover: list[TaskCard] = []
                for card in await self._owner_cards(session, owner_id, (CardStatus.QUEUED,)):
                    card_harnesses = await self._card_required_harnesses(session, card)
                    card_target, card_by_repo = await self._dispatch_target(session, card)
                    if self.connections.has_runner_for(
                        owner_id,
                        card_target,
                        harnesses=card_harnesses,
                        min_protocol=CARD_CONTEXT_PROTOCOL_VERSION,
                        repository=card_by_repo,
                    ):
                        leftover.append(card)
                for card in leftover:
                    card.status = CardStatus.WAITING_SLOT
                    card.queued_at = card.queued_at or utcnow()
                    touched.add(card.project_id)
                if leftover:
                    await session.commit()
            for card in leftover:
                await self.broadcast_card(card)
        for project_id in sorted(touched):
            await self.broadcast_slot_queue(project_id)

    # ---------- worktrees (feature 028, US5) ----------

    async def release_worktrees(self, project_id: uuid.UUID, items: Iterable[tuple[WorktreeKind, uuid.UUID]]) -> None:
        """Tells every online runner of the project to remove these job worktrees (FR-036). Runners that
        are offline clean up through WORKTREE_SYNC when they reconnect (research R2)."""
        runners = self.connections.runners_for(project_id)
        async with db.session() as session:
            repos = await repository_service.active_repositories(session, project_id)
        repo_ids = [r.id for r in repos] or [project_id]
        for kind, item_id in items:
            for repo_id in repo_ids:
                message = WorktreeRelease(project_id=project_id, repository_id=repo_id, kind=kind, id=item_id)
                for runner in runners:
                    await self.connections.send_to_runner(runner, message)

    async def release_worktree(self, project_id: uuid.UUID, kind: WorktreeKind, item_id: uuid.UUID) -> None:
        await self.release_worktrees(project_id, [(kind, item_id)])

    async def send_worktree_sync(self, conn: RunnerConnection, project_ids: Iterable[uuid.UUID] | None = None) -> None:
        """Sent right after RUNNER_REGISTERED, one per served project/repository (v8/v16): the ids whose
        worktrees the runner keeps (research R2). `project_ids` narrows it to projects a RUNNER_REPOS just added."""
        for project_id in sorted(conn.projects if project_ids is None else project_ids):
            async with db.session() as session:
                repos = await repository_service.active_repositories(session, project_id)
                cards = await session.scalars(
                    select(TaskCard.id)
                    .outerjoin(Epic, Epic.id == TaskCard.epic_id)
                    .where(TaskCard.project_id == project_id, TaskCard.is_archived.is_(False), active_card_filter())
                    .order_by(TaskCard.id)
                )
                card_ids = list(cards)
                epics = await session.scalars(
                    select(Epic.id).where(Epic.project_id == project_id, Epic.archived_at.is_(None)).order_by(Epic.id)
                )
                epic_ids = list(epics)
            repo_ids = [r.id for r in repos] if repos else [project_id]
            for repo_id in repo_ids:
                if conn.repositories and repo_id not in conn.repositories and project_id not in conn.projects:
                    continue
                await self.connections.send_to_runner(
                    conn, WorktreeSync(project_id=project_id, repository_id=repo_id, cards=card_ids, epics=epic_ids)
                )

    # ---------- card transitions ----------

    async def _next_position(self, session: AsyncSession, board_id: uuid.UUID, column: str) -> int:
        """End of the column on the board, which mixes cards of every epic and standalone ones."""
        current = await session.scalar(
            select(func.max(TaskCard.position)).where(
                TaskCard.board_id == board_id, TaskCard.column == column, TaskCard.is_archived.is_(False)
            )
        )
        return 0 if current is None else current + 1

    @staticmethod
    def _reset_card_state(card: TaskCard) -> None:
        """Clears the execution state of a card that enters a column without dispatching anything."""
        card.status = CardStatus.IDLE
        card.current_job_id = None
        card.current_runner_id = None
        card.current_runner_protocol_version = None
        card.last_error = None
        _clear_pending_execution(card)

    async def move_card(
        self,
        session: AsyncSession,
        card: TaskCard,
        column: str,
        *,
        position: int | None = None,
        force: bool = False,
        inherit_slot: bool = False,
        requested_by: uuid.UUID | None = None,
        origin: ExecutionOrigin = "auto",
    ) -> TaskCard:
        """Moves the card and runs the new column. `inherit_slot` is set only by the auto-advance, whose
        card takes the slot its finished job just freed instead of joining the queue (research R22).

        `requested_by` is the user who moved it, whose runners run the column (D1); the auto-advance
        passes none and the card keeps the previous step's requester. `origin` keeps a user move
        blocked by the card's agentic flag (D15): moving is an entry in a column, not a retry."""
        if card.is_archived:
            raise ConflictError("Archived cards cannot be moved")
        target = await board_service.get_active_column(session, card.board_id, column)
        if requested_by is not None:
            await set_requester(session, card, requested_by)
        if card.column == column:
            if position is not None:
                card.position = position
                await session.commit()
                await self.broadcast_card(card)
            return card
        if target.role == ColumnRole.FINAL:
            await epic_execution.validate_epic_completion(session, card)
        if card.status == CardStatus.RUNNING:
            if not force:
                raise JobRunningError(
                    "An agent job is running for this card; confirm to interrupt it before moving."
                )
            await self._cancel_job(card)
        was_waiting = card.status == CardStatus.WAITING_SLOT
        card.column = column
        card.position = position if position is not None else await self._next_position(session, card.board_id, column)
        self._reset_card_state(card)
        await session.commit()
        if was_waiting:
            await self.broadcast_slot_queue(card.project_id)
        await self.trigger_column(session, card, inherit_slot=inherit_slot, origin=origin)
        return card

    async def change_board(
        self,
        session: AsyncSession,
        card: TaskCard,
        board_id: uuid.UUID,
        column: str,
        *,
        force: bool = False,
    ) -> TaskCard:
        """Moves a card to another board of the same project, giving it a new number and key.

        The destination's active, non-final column receives the card at its end. The card starts idle
        and its agentic flag stays off, so crossing boards never dispatches agents (D1); branch, commit,
        PR and merge date are kept. A running job needs `force`; a waiting card leaves the queue. The
        number is allocated from the destination board and committed together with the move.
        """
        if card.is_archived:
            raise ConflictError("Archived cards cannot be moved")
        board = await board_service.get_board(session, board_id)
        if board.project_id != card.project_id:
            raise BoardNotFoundError("Quadro não encontrado")
        target = await board_service.get_active_column(session, board.id, column)
        if target.role == ColumnRole.FINAL:
            raise ValidationFailed(
                "A coluna final não pode receber um card movido de outro quadro",
                errors=[{"loc": ["column"], "msg": "final_column"}],
            )
        if card.status == CardStatus.RUNNING:
            if not force:
                raise JobRunningError(
                    "An agent job is running for this card; confirm to interrupt it before moving."
                )
            await self._cancel_job(card)
        was_waiting = card.status == CardStatus.WAITING_SLOT
        position = await self._next_position(session, board.id, column)
        number = await board_service.allocate_card_numbers(session, board)
        card.board_id = board.id
        # The readable key comes from the board's prefix, so the relationship must point to the target.
        card.board = board
        card.number = number
        card.column = column
        card.position = position
        self._reset_card_state(card)
        card.agentic_execution = False
        await session.commit()
        if was_waiting:
            await self.broadcast_slot_queue(card.project_id)
        await self.broadcast_card(card)
        return card

    async def set_agentic_execution(self, session: AsyncSession, card: TaskCard, enabled: bool) -> TaskCard:
        """Turns the card's automatic agent dispatch on or off from any non-archived column (D5).

        Unlike `PATCH /cards/{id}`, the flag does not require an idle card in the Backlog. Turning it
        off cancels a wait in the queue (D4); a running job keeps going and only a future automatic
        event sees the new value. Enabling never dispatches anything (D13, D14).
        """
        if card.is_archived:
            raise CardNotEditableError("Archived cards cannot be edited")
        if card.type == CardType.EPIC and enabled:
            raise EpicCardAgentForbiddenError("Cards do tipo Épico não permitem execução de agentes.")
        card.agentic_execution = enabled
        if not enabled and card.status in QUEUE_CARD_STATUSES:
            # D4: turning it off while the card waits cancels the wait; it goes idle in the current
            # column and forgets a pending restart. The helper also broadcasts the slot queue when
            # the card was waiting for a free slot.
            await self._skip_automatic_execution(session, card)
            return card
        await session.commit()
        await self.broadcast_card(card)
        return card

    async def trigger_column(
        self,
        session: AsyncSession,
        card: TaskCard,
        *,
        inherit_slot: bool = False,
        retry: bool = False,
        origin: ExecutionOrigin = "auto",
    ) -> None:
        """Reacts to a card entering (or being retried in) its current column.

        A card queued by a restart (`resume_step_index`) resumes from that step if the chain still allows it.
        `retry` marks a re-execution (retry or restart), whose runs point to the ones they redo (D6).

        With `origin="auto"` and the card's agentic flag off, nothing is dispatched: the card stays
        `idle` in its column (and leaves the queue, if it was in it). Manual retry, restart and the queue
        drain pass `origin="manual"` and keep running agents (D3, D17).
        """
        column = await board_service.find_column(session, card.board_id, card.column)
        auto_archive = column is not None and column.role == ColumnRole.FINAL and column.auto_archive
        if card.type == CardType.EPIC:
            if auto_archive:
                await self.archive_card(session, card)
            else:
                await self._skip_automatic_execution(session, card)
            return
        if card.isolated_step_index is not None:
            # Play is a manual action independent of the agentic flag (D9).
            await self._run_isolated_job(session, card, inherit_slot=inherit_slot)
            return
        if card.resume_step_index is not None:
            if origin == "auto" and not card.agentic_execution:
                await self._skip_automatic_execution(session, card)
                return
            await self._resume_card_job(session, card, card.resume_step_index, inherit_slot=inherit_slot)
            return
        steps = await board_service.get_column_steps(session, card.board_id, card.column)
        merges_into_feature = await self._merges_into_feature(session, card, column)
        if (steps or merges_into_feature) and origin == "auto" and not card.agentic_execution:
            await self._skip_automatic_execution(session, card)
            return
        if steps or merges_into_feature:
            await self._dispatch_card_job(session, card, steps, inherit_slot=inherit_slot, retry=retry)
        elif auto_archive:
            await self.archive_card(session, card)
        else:
            if card.status in WAITING_CARD_STATUSES:
                # The column lost its agents while the card waited (feature 028).
                card.status = CardStatus.IDLE
                card.queued_at = None
            await session.commit()
            await self.broadcast_card(card)

    async def _skip_automatic_execution(self, session: AsyncSession, card: TaskCard) -> None:
        """The card's agentic flag blocked an automatic dispatch: it stays idle in the current column,
        leaving the queue and any pending resume behind (D3)."""
        was_waiting = card.status == CardStatus.WAITING_SLOT
        card.status = CardStatus.IDLE
        card.current_job_id = None
        card.current_runner_id = None
        card.current_runner_protocol_version = None
        _clear_pending_execution(card)
        await session.commit()
        await self.broadcast_card(card)
        if was_waiting:
            await self.broadcast_slot_queue(card.project_id)

    async def _resume_card_job(
        self, session: AsyncSession, card: TaskCard, start: int, *, inherit_slot: bool = False
    ) -> None:
        """Dispatches a queued restart (a re-execution, so its runs point to the ones they redo); fails the card if the chain changed while it waited (research R4)."""
        steps, latest = await card_chain.load_chain(session, card)
        try:
            card_chain.validate_resume(steps, latest, start)
        except ConflictError as exc:
            hint = "" if "Tentar novamente" in exc.detail else ' Use "Tentar novamente" para rodar a cadeia inteira.'
            card.status = CardStatus.FAILED
            card.last_error = f"Não foi possível retomar a partir do agente {start + 1}: {exc.detail}{hint}"
            _clear_pending_execution(card)
            await session.commit()
            await self.broadcast_card(card)
            return
        await self._dispatch_card_job(session, card, steps, start, inherit_slot=inherit_slot, retry=True)

    async def _run_isolated_job(
        self, session: AsyncSession, card: TaskCard, *, inherit_slot: bool = False
    ) -> None:
        """Dispatches a pending Play (one step, its original index, no retry links), revalidating the chain."""
        step_index = card.isolated_step_index
        if step_index is None:
            return
        steps, latest = await card_chain.load_chain(session, card)
        try:
            card_chain.validate_isolated_resume(steps, latest, step_index, card.isolated_agent_id)
        except ConflictError as exc:
            hint = "" if "Tentar novamente" in exc.detail else ' Use "Tentar novamente" para rodar a cadeia inteira.'
            card.status = CardStatus.FAILED
            card.last_error = f"Não foi possível retomar a partir do agente {step_index + 1}: {exc.detail}{hint}"
            _clear_pending_execution(card)
            await session.commit()
            await self.broadcast_card(card)
            return
        await self._dispatch_card_job(session, card, steps, step_index, inherit_slot=inherit_slot, isolated=True)

    async def _dispatch_card_job(
        self,
        session: AsyncSession,
        card: TaskCard,
        steps: list[PipelineStep],
        start_index: int = 0,
        *,
        inherit_slot: bool = False,
        retry: bool = False,
        isolated: bool = False,
    ) -> None:
        """Dispatches the chain from `start_index`; without a runner (`queued`), without the project's clone
        on the requester's machines online (`waiting_clone`, epic 3a00a718, D1) or without a free slot
        (`waiting_slot`) the card waits and remembers where to resume.

        Every card job goes through here (move, retry, restart, queue, recovery), so this is where a
        consuming column gets the context composed from the handoff versions of the moment (epic 04edd5a0, D4);
        without any version it runs with no handoff, so it never fails here (this replaces feature 027, R6).
        A direct dispatch joins the end of a non-empty queue unless it `inherit_slot` (research R22).
        """
        column = await board_service.find_column(session, card.board_id, card.column)
        handoff = None
        # Epic 04edd5a0, D4/D11: the context is composed from the board's versions at every dispatch (Play, restart,
        # retry) driven by the agent's manifest; without any version it still runs, with no handoff.
        if (card.merge_conflict_at is not None and not is_final_column(column)) or steps:
            handoff = await handoff_service.compose_for_dispatch(session, card, steps, start_index)
        project = await session.get(Project, card.project_id)
        assert project is not None
        owner_id = card.requested_by_id
        if owner_id is None:
            # A legacy row nobody asked for: it runs nowhere, not even on a colleague's machine (D17).
            logger.info("Card %s has no requester; it waits as queued (AD-137, D17)", card.id)
            await self._enqueue_card(session, card, CardStatus.QUEUED, start_index)
            return
        harnesses = required_harnesses(step_specs(steps, start_index, isolated=isolated))
        async with self._slot_lock(owner_id):
            if self.connections.dispatchable_runners(owner_id) and not self.connections.has_compatible_runner(
                owner_id, harnesses
            ):
                missing = self.connections.missing_harnesses(owner_id, harnesses)
                card.status = CardStatus.FAILED
                card.last_error = missing.error()
                card.current_job_id = None
                _clear_pending_execution(card)
                await session.commit()
                await self.broadcast_card(card)
                return
            # The job runs in the target repository (`_send_card_job`): a machine with only another
            # repository of the project cannot take it (R1).
            target, by_repo = await self._dispatch_target(session, card)
            # Card jobs only go to runners at protocol 23 or more (epic 04edd5a0, D5): with only older ones online the card
            # waits in the queue, with a notice, until one is updated.
            min_protocol = CARD_CONTEXT_PROTOCOL_VERSION
            if self.connections.has_outdated_only(owner_id, harnesses, min_protocol=min_protocol):
                card.last_error = OUTDATED_RUNNER_FOR_CARD
                await self._enqueue_card(session, card, CardStatus.QUEUED, start_index)
                return
            if card.last_error == OUTDATED_RUNNER_FOR_CARD:
                card.last_error = None
            if self.connections.needs_clone(
                owner_id, target, harnesses=harnesses, min_protocol=min_protocol, repository=by_repo
            ):
                await self._wait_for_clone(session, card, owner_id, start_index, required_harnesses=harnesses)
                return
            if not self.connections.has_runner_for(
                owner_id, target, harnesses=harnesses, min_protocol=min_protocol, repository=by_repo
            ):
                await self._enqueue_card(session, card, CardStatus.QUEUED, start_index)
                return
            runner = self.connections.pick_runner(
                owner_id, target, harnesses=harnesses, min_protocol=min_protocol, repository=by_repo
            )
            if runner is None or (
                not inherit_slot and await self._queue_not_empty(session, owner_id, except_card=card.id)
            ):
                await self._enqueue_card(session, card, CardStatus.WAITING_SLOT, start_index)
                await self.broadcast_slot_queue(card.project_id)
                return
            await self._send_card_job(
                session,
                card,
                runner,
                project,
                column,
                handoff,
                steps,
                start_index,
                retry=retry,
                isolated=isolated,
            )

    @staticmethod
    async def _card_feature_branch(session: AsyncSession, card: TaskCard, epic: Epic | None) -> str | None:
        """The epic's feature branch in the card's repository, when that repository has it (D13); None for a
        card outside an epic, or of a repository the epic did not prepare (it starts from the base branch)."""
        if epic is None or not epic.feature_branch or card.type == CardType.EPIC:
            return None
        repository = await Orchestrator._card_repository(session, card)
        row = await epic_repositories.row_of(session, epic.id, repository.id)
        return epic.feature_branch if row is not None and row.has_branch else None

    @staticmethod
    async def _merges_into_feature(session: AsyncSession, card: TaskCard, column: BoardColumn | None) -> bool:
        """Epic cards whose repository has the feature branch merge their PR into it on reaching the final
        column, when it has the merge option on (R9, D13; issue #681)."""
        if (
            column is None
            or column.role != ColumnRole.FINAL
            or not column.auto_merge
            or card.epic_id is None
            or card.type == CardType.EPIC
            or card.pr_merged_at is not None
        ):
            return False
        epic = await session.get(Epic, card.epic_id)
        return await Orchestrator._card_feature_branch(session, card, epic) is not None

    @staticmethod
    async def _dispatch_epic(
        session: AsyncSession, card: TaskCard, epic: Epic | None, feature_branch: str | None
    ) -> DispatchEpic | None:
        """The epic the card's prompt cites, with the decisions the card implements, and the feature branch and
        PR body of the card's repository (None when it has no feature branch, D13)."""
        if epic is None:
            return None
        decisions = (
            await session.scalars(
                select(TechDecision)
                .options(selectinload(TechDecision.versions))
                .where(
                    TechDecision.epic_id == epic.id,
                    TechDecision.key.in_(card.decision_keys or []),
                    TechDecision.removed_at.is_(None),
                    TechDecision.archived_at.is_(None),
                )
                .order_by(TechDecision.position)
            )
        ).all()
        return DispatchEpic(
            id=epic.id,
            title=epic.title,
            feature_branch=feature_branch,
            feature_pr_body=(
                await epic_execution.feature_pr_body(session, epic, await Orchestrator._card_repository(session, card))
                if feature_branch
                else None
            ),
            decisions=[
                DispatchDecision(key=d.key, title=next(v.title for v in d.versions if v.version == d.current_version))
                for d in decisions
            ],
        )

    @staticmethod
    async def _card_repository(session: AsyncSession, card: TaskCard) -> ProjectRepository:
        """The repository link a card job runs in: the card's own link, falling back to the project's
        first active link only when the card has none (D7)."""
        if card.repository_id is not None:
            repo = card.repository or await session.get(ProjectRepository, card.repository_id)
            if repo is not None:
                return repo
        return await repository_service.first_active(session, card.project_id)

    @staticmethod
    async def _dispatch_target(session: AsyncSession, card: TaskCard) -> tuple[uuid.UUID, bool]:
        """The repository a card job runs in, and whether it is a repository link: the card's own link
        (`_send_card_job`). The machine is chosen by this clone, not by any clone of the project (R1, D7).
        A project without active links falls back to its own id, served by any clone of it."""
        if card.repository_id is not None:
            return card.repository_id, True
        try:
            return (await repository_service.first_active(session, card.project_id)).id, True
        except NotFoundError:
            return card.project_id, False

    async def _enqueue_card(self, session: AsyncSession, card: TaskCard, status: CardStatus, start_index: int) -> None:
        """The card waits for a runner (`queued`), a clone (`waiting_clone`) or a slot (`waiting_slot`) at the
        end of the queue, remembering where a restart resumes."""
        card.status = status
        card.current_job_id = None
        card.queued_at = utcnow()
        card.resume_step_index = None if card.isolated_step_index is not None else (start_index or None)
        await session.commit()
        await self.broadcast_card(card)

    async def _wait_for_clone(
        self,
        session: AsyncSession,
        card: TaskCard,
        owner_id: uuid.UUID,
        start_index: int,
        *,
        required_harnesses: Iterable[str] = (),
    ) -> None:
        """The requester has a machine online but none with the repository's clone (D1, D5)."""
        await self._enqueue_card(session, card, CardStatus.WAITING_CLONE, start_index)
        repo = await self._card_repository(session, card)
        request, created = await clone_service.open_for_dispatch(
            session,
            owner_id,
            card.project_id,
            self.connections,
            required_harnesses=required_harnesses,
            repository_ids=[repo.id],
            min_protocol=CARD_CONTEXT_PROTOCOL_VERSION,
        )
        if request is None:
            return
        logger.info(
            "Card %s waits for clone request %s (%s) of project %s",
            card.id, request.id, "new" if created else request.status, card.project_id,
        )
        if request.status == CloneStatus.AWAITING_CONFIRMATION:
            await clone_service.notify_request(owner_id, request.id, required_harnesses=required_harnesses)

    @staticmethod
    async def _forget_served(session: AsyncSession, conn: RunnerConnection, project_id: uuid.UUID) -> None:
        """D6: a job found the clone gone, even if its RUNNER_REPOS has not been processed yet. Forgetting it
        here stops a dispatch loop on the same machine before the clone is back. The machine is chosen by the
        target repository's clone (R1), so the project's repositories are forgotten along with the project."""
        repo_ids = {r.id for r in await repository_service.active_repositories(session, project_id)}
        conn.projects = conn.projects - {project_id}
        conn.repositories = conn.repositories - repo_ids

    async def _return_card_to_clone_wait(self, session: AsyncSession, card: TaskCard) -> None:
        """A card job failed with `clone_missing` before any agent ran (D6): not a definitive failure. The card
        waits for a clone again (or in the queue when another machine already has it), from step 0."""
        card.current_job_id = None
        card.last_error = None
        card.queued_at = None
        owner_id = card.requested_by_id
        if owner_id is None:
            await self._enqueue_card(session, card, CardStatus.QUEUED, 0)
            return
        harnesses = await self._card_required_harnesses(session, card)
        target, by_repo = await self._dispatch_target(session, card)
        if self.connections.needs_clone(
            owner_id, target, harnesses=harnesses, min_protocol=CARD_CONTEXT_PROTOCOL_VERSION, repository=by_repo
        ):
            await self._wait_for_clone(session, card, owner_id, 0, required_harnesses=harnesses)
            return
        await self._enqueue_card(session, card, CardStatus.QUEUED, 0)

    async def resume_waiting_clone(self, owner_id: uuid.UUID, project_id: uuid.UUID) -> None:
        """The clone the owner's items waited on is in place (RF-16): they go back to the queue, keeping their
        arrival order and restart step, and leave it through the normal dispatch; discover turns waiting
        for it are dispatched again (D2, D7)."""
        await self.requeue_waiting_clone(owner_id, project_id)
        await self.resume_waiting_discover_turns(owner_id, project_id)
        await self.drain_queue(owner_id)

    async def requeue_waiting_clone(self, owner_id: uuid.UUID, project_id: uuid.UUID) -> None:
        """Puts the owner's cards and epic jobs waiting for the project's clone back in the queue, for the next
        `drain_queue`: the clone's result, or a RUNNER_REPOS that reports the clone in place. The epic keeps
        its `job_queued_at`, so the resume keeps its place in the FIFO (D01, D17)."""
        async with db.session() as session:
            cards = await self._waiting_clone(session, owner_id, project_id)
            epics = await self._waiting_clone_epics(session, owner_id, project_id)
            if not cards and not epics:
                return
            for card in cards:
                card.status = CardStatus.QUEUED
            for epic in epics:
                epic.waiting_clone_at = None
            await session.commit()
            for card in cards:
                await self.broadcast_card(card)
            for epic in epics:
                await self.broadcast_epic(epic)
        logger.info(
            "Clone of project %s in place: %d waiting card(s) and %d epic job(s) of %s resume",
            project_id, len(cards), len(epics), owner_id,
        )

    async def fail_waiting_clone(
        self,
        owner_id: uuid.UUID,
        project_id: uuid.UUID,
        error: str,
        *,
        repository_ids: Iterable[uuid.UUID] | None = None,
        batch: bool = False,
    ) -> None:
        """The clone the owner's items waited on was refused (RF-08) or failed for good (RF-20): they fail with
        `error`, and the normal retry dispatches them again, which opens a new request.

        With `repository_ids` (the repositories whose requests ended), only the items that waited on them fail
        (R2). A card, an epic job outside a multi-repository generation and a single-repository project's turn
        need their target repository's clone: they fail when it is among the ended ones and no other request of
        it is active. A multi-repository discover turn or card generation needs every clone: it fails when a
        batch item ended (`batch`), or when a single request of one of its repositories ended while no batch is
        active (`open_for_dispatch` then hands it that request). Items waiting on another repository, or on a
        batch still active, keep waiting."""
        async with db.session() as session:
            cards = await self._waiting_clone(session, owner_id, project_id)
            epics = await self._waiting_clone_epics(session, owner_id, project_id)
            fail_turns = True
            if repository_ids is not None:
                ended = frozenset(repository_ids)
                repo_ids = [r.id for r in await repository_service.active_repositories(session, project_id)]
                multi_repo = len(repo_ids) > 1
                target = repo_ids[0] if repo_ids else None
                single_target = (
                    target in ended
                    and await clone_service.owner_request(session, owner_id, project_id, repository_id=target)
                    is None
                )
                multi_target = batch or (
                    bool(ended & frozenset(repo_ids))
                    and await clone_service.owner_batch_request(session, owner_id, project_id) is None
                )

                def waits_on_it(multi_repo_job: bool) -> bool:
                    return multi_target if multi_repo_job else single_target

                async def epic_waits_on_it(epic: Epic) -> bool:
                    # A repository's preparation waits only on that repository's clone (D12).
                    targets, multi_repo_job = await self._epic_target(session, epic)
                    if multi_repo_job or not targets or targets[0] == target:
                        return waits_on_it(multi_repo_job)
                    return (
                        targets[0] in ended
                        and await clone_service.owner_request(session, owner_id, project_id, repository_id=targets[0])
                        is None
                    )

                cards = cards if waits_on_it(False) else []
                epics = [epic for epic in epics if await epic_waits_on_it(epic)]
                fail_turns = waits_on_it(multi_repo)
            for card in cards:
                card.status = CardStatus.FAILED
                card.last_error = error
                card.current_job_id = None
                _clear_pending_execution(card)
            for epic in epics:
                await epic_execution.fail_queued_job(session, epic, error)
            await session.commit()
            for card in cards:
                await self.broadcast_card(card)
            for epic in epics:
                await self.broadcast_epic(epic)
        if fail_turns:
            await self.fail_waiting_discover_turns(owner_id, project_id, error)
        logger.info(
            "Clone of project %s ended without a clone: %d waiting card(s) and %d epic job(s) of %s failed",
            project_id, len(cards), len(epics), owner_id,
        )

    async def _waiting_clone(self, session: AsyncSession, owner_id: uuid.UUID, project_id: uuid.UUID) -> list[TaskCard]:
        """The owner's cards of the project waiting for its clone, oldest first."""
        cards = await self._queued_cards(session, project_id, (CardStatus.WAITING_CLONE,))
        return [card for card in cards if card.requested_by_id == owner_id]

    async def _waiting_clone_epics(
        self, session: AsyncSession, owner_id: uuid.UUID, project_id: uuid.UUID
    ) -> list[Epic]:
        """The owner's epic jobs of the project waiting for its clone, oldest first."""
        return list(
            (
                await session.scalars(
                    select(Epic)
                    .where(
                        Epic.project_id == project_id,
                        Epic.requested_by_id == owner_id,
                        Epic.waiting_clone_at.is_not(None),
                        Epic.archived_at.is_(None),
                    )
                    .order_by(Epic.job_queued_at, Epic.id)
                )
            ).all()
        )

    @staticmethod
    async def _waiting_clone_turns(
        session: AsyncSession, owner_id: uuid.UUID, project_id: uuid.UUID
    ) -> list[DiscoverTurn]:
        """The owner's discover turns of the project waiting for its clone, oldest first."""
        return list(
            (
                await session.scalars(
                    select(DiscoverTurn)
                    .join(DiscoverIdea, DiscoverIdea.id == DiscoverTurn.idea_id)
                    .where(
                        DiscoverIdea.project_id == project_id,
                        DiscoverTurn.requested_by_id == owner_id,
                        DiscoverTurn.status == DiscoverTurnStatus.WAITING_CLONE,
                    )
                    .order_by(DiscoverTurn.started_at, DiscoverTurn.id)
                )
            ).all()
        )

    async def resume_waiting_discover_turns(self, owner_id: uuid.UUID, project_id: uuid.UUID) -> None:
        """The clone is in place: the owner's turns waiting for it are dispatched again (RF-16, D2).

        Each turn is claimed with a conditional UPDATE from `waiting_clone` to `running` before the send:
        of two clone events at the same time, only one dispatches the turn (D7)."""
        async with db.session() as session:
            turn_ids = [turn.id for turn in await self._waiting_clone_turns(session, owner_id, project_id)]
        for turn_id in turn_ids:
            async with db.session() as session:
                claimed = await session.execute(
                    update(DiscoverTurn)
                    .where(DiscoverTurn.id == turn_id, DiscoverTurn.status == DiscoverTurnStatus.WAITING_CLONE)
                    .values(status=DiscoverTurnStatus.RUNNING)
                    .execution_options(synchronize_session=False)
                )
                if claimed.rowcount == 0:  # type: ignore[attr-defined]
                    await session.rollback()
                    continue
                turn = await session.get(DiscoverTurn, turn_id)
                idea = await session.get(DiscoverIdea, turn.idea_id) if turn is not None else None
                await session.commit()
                if turn is None or idea is None:
                    continue
                await self.dispatch_discover_turn(session, idea, turn)
        if turn_ids:
            logger.info(
                "Clone of project %s in place: %d waiting discover turn(s) of %s resume",
                project_id, len(turn_ids), owner_id,
            )

    async def fail_waiting_discover_turns(self, owner_id: uuid.UUID, project_id: uuid.UUID, error: str) -> None:
        """The clone ended without a clone (refused, RF-08; definitive failure, RF-20): the owner's turns
        waiting for it fail with `error`, and "Tentar novamente" starts a new turn, which opens a new request."""
        async with db.session() as session:
            turn_ids = [turn.id for turn in await self._waiting_clone_turns(session, owner_id, project_id)]
        for turn_id in turn_ids:
            async with db.session() as session:
                turn = await session.get(DiscoverTurn, turn_id)
                if turn is None:
                    continue
                idea = await discover_service.lock_idea(session, turn.idea_id)
                await session.refresh(turn)
                if turn.status != DiscoverTurnStatus.WAITING_CLONE:
                    await session.rollback()
                    continue
                await discover_service.finish_turn(session, idea, turn, DiscoverTurnStatus.FAILED, error=error)
                await session.commit()
                await self._broadcast_conversation(session, idea)
        if turn_ids:
            logger.info(
                "Clone of project %s ended without a clone: %d waiting discover turn(s) of %s failed",
                project_id, len(turn_ids), owner_id,
            )

    async def _fail_cards_after_lost_clone(
        self, owner_id: uuid.UUID, project_id: uuid.UUID, repository_id: uuid.UUID
    ) -> None:
        """The cards waiting for the clone the machine took with it become `runner_disconnected`
        (RF-24, CA-14). Cards wait for their target repository's clone (R1): a lost clone of another
        repository of the project leaves them waiting (R9). Only when no other active request of that
        repository remains: with one, the clone can still arrive and the cards keep waiting (D19). The retry of
        such a card passes through the clone detection again and opens a new request (D10)."""
        async with db.session() as session:
            all_waiting = await self._waiting_clone(session, owner_id, project_id)
            cards: list[TaskCard] = []
            for card in all_waiting:
                target, _ = await self._dispatch_target(session, card)
                if target == repository_id:
                    cards.append(card)
            if not cards:
                return
            other = await clone_service.owner_request(session, owner_id, project_id, repository_id=repository_id)
            if other is not None:
                logger.info(
                    "Project %s has another active clone request: %d waiting card(s) keep waiting",
                    project_id, len(cards),
                )
                return
            for card in cards:
                self._mark_runner_disconnected(card, clone_service.RUNNER_LOST_MESSAGE)
                card.queued_at = None
            await session.commit()
            for card in cards:
                await self.broadcast_card(card)
        logger.info(
            "Clone of project %s lost with its machine: %d waiting card(s) fail as runner_disconnected",
            project_id, len(cards),
        )

    async def _send_card_job(
        self,
        session: AsyncSession,
        card: TaskCard,
        runner: RunnerConnection,
        project: Project,
        column: BoardColumn | None,
        handoff: handoff_service.ComposedDispatch | None,
        steps: list[PipelineStep],
        start_index: int,
        *,
        retry: bool = False,
        isolated: bool = False,
    ) -> None:
        # Only card jobs carry the fallback (RF-08); epic cards never reach this point, the guard keeps it so.
        specs = step_specs(
            steps,
            start_index,
            isolated=isolated,
            include_fallback=card.type != CardType.EPIC,
            restrict=True,
        )
        try:
            # Resolved at every send, before the card changes state: the token only lives in this message (D4).
            # A fallback whose profile cannot be decrypted only marks `profile_unavailable` (D2, RF-14).
            # Pre-v17 runners never run the fallback: its spec still travels (outdated_runner), its token does not.
            await provider_profile_service.attach_agent_env(
                session, specs, include_fallback=runner.supports_fallback
            )
        except ProviderProfileUnavailableError as exc:
            card.status = CardStatus.FAILED
            card.last_error = exc.detail
            card.current_job_id = None
            _clear_pending_execution(card)
            await session.commit()
            await self.broadcast_card(card)
            return
        job_id = uuid.uuid4()
        card.current_job_id = job_id
        # Persisted so a backend restart knows the machine/protocol owning the job (v15 grace).
        card.current_runner_id = runner.runner_id
        card.current_runner_protocol_version = runner.protocol_version
        card.status = CardStatus.RUNNING
        card.last_error = None
        card.resume_step_index = None
        card.queued_at = None
        card.auto_resume_pending = False
        card.branch_name = card.branch_name or branch_name_for(card)
        runs = self._pending_runs(
            card.project_id,
            job_id,
            PipelineScope.COLUMN,
            card.column,
            specs,
            card_id=card.id,
            board=card.board,
            isolated=isolated,
        )
        # The first run records the version it received; the next ones are composed (and recorded) as the chain
        # goes, when each previous step ends (epic 04edd5a0, D5, D9, D21).
        context_text = handoff_service.render_context(handoff)
        if handoff is not None and runs:
            runs[0].consumed_handoff_id = handoff.source_id
        if retry and not isolated:
            await self._link_retries(session, card, runs)
        ignored = self._ignored_efforts(runner, specs)
        self._add_effort_ignored_warnings(runs, ignored)
        session.add_all(runs)
        if runs:
            # Insert the runs before the registry points at the first one: `AgentRun.context` is view-only, so no
            # relationship orders this flush, and PostgreSQL refuses a registry inserted before its run.
            await session.flush()
            handoff_service.record_context(session, runs[0].id, handoff, context_text)
        await session.commit()
        await self._broadcast_runs(card.project_id, runs)
        await self._log_effort_ignored_card(session, card, job_id, count=len(ignored))
        epic = await session.get(Epic, card.epic_id) if card.epic_id is not None else None
        feature_branch = await self._card_feature_branch(session, card, epic)
        actions = list(COLUMN_ACTIONS.get(card.column, []))
        if not isolated and await self._merges_into_feature(session, card, column):
            actions.append("merge_pull_request")
        repository = await self._card_repository(session, card)
        message = JobDispatch(
            project_id=project.id,
            repository_id=repository.id,
            repo_url=repository.repo_url,
            task_id=card.id,
            job_id=job_id,
            epic_id=card.epic_id,
            column=card.column,
            column_name=column.name if column is not None else None,
            board_name=card.board.name,
            branch_name=card.branch_name,
            # Cards whose repository has the epic's feature branch start from it and their PRs target it (R8, D13);
            # the others start from their repository's base branch.
            base_branch=feature_branch or repository.default_branch,
            title=card.title,
            description=card.description,
            github_issue_number=card.github_issue_number,
            card_key=card.key,
            steps=specs,
            actions=actions,
            epic=await self._dispatch_epic(session, card, epic, feature_branch),
            context_text=context_text,
            platform_notices=platform_notices_for(
                card,
                steps,
                [start_index] if isolated else list(range(start_index, len(steps))),
                start_index,
                in_final=is_final_column(column),
            ),
            setup_command=repository.worktree_setup_command,
        )
        runner.active_jobs[job_id] = ActiveJob(
            JobKind.CARD,
            card.id,
            project_id=project.id,
            repository_ids=frozenset({repository.id}),
        )
        if not await self.connections.send_to_runner(runner, message):
            runner.active_jobs.pop(job_id, None)
            self._mark_runner_disconnected(card, "Failed to reach runner")
            await self._close_runs(session, job_id, "Failed to reach runner")
            await session.commit()
        await self.broadcast_card(card)

    @staticmethod
    async def _link_retries(session: AsyncSession, card: TaskCard, runs: list[AgentRun]) -> None:
        """Points each new run to the card's latest run of the same step in the current column (D6, D8).
        Only explicit re-executions come here: moving the card back is rework, not a retry."""
        for run in runs:
            run.retry_of_run_id = await session.scalar(
                select(AgentRun.id)
                .where(
                    AgentRun.card_id == card.id,
                    AgentRun.scope == PipelineScope.COLUMN,
                    AgentRun.target == card.column,
                    AgentRun.step_index == run.step_index,
                )
                .order_by(AgentRun.created_at.desc(), AgentRun.id)
                .limit(1)
            )

    async def _cancel_job(self, card: TaskCard) -> None:
        job_id = card.current_job_id
        if job_id is None:
            return
        # A job inside the reconnect grace is not in any session's active_jobs: drop its reservation so the
        # reconnection does not adopt it as still running.
        async with self._lost_lock:
            self._lost_jobs.pop(job_id, None)
        runner = self.connections.find_job(job_id)
        if runner is not None:
            runner.active_jobs.pop(job_id, None)
            # The job leaves active_jobs now, but the runner flushes its final buffered LOG_STREAM after
            # receiving JOB_CANCEL: accept those frames during the drain TTL (D6).
            now = time.monotonic()
            for stale_id, (_, expires_at) in list(self._draining_log_jobs.items()):
                if expires_at <= now:
                    self._draining_log_jobs.pop(stale_id, None)
                    self._log_meta.pop(stale_id, None)
                    self._log_seq.pop(stale_id, None)
            self._draining_log_jobs[job_id] = (runner.runner_id, now + DRAINING_LOG_TTL_SECONDS)
            await self.connections.send_to_runner(runner, JobCancel(task_id=card.id, job_id=job_id))
        else:
            self._log_meta.pop(job_id, None)
        await self._close_runs_of_job(job_id, "Job cancelled", AgentRunStatus.CANCELLED)

    async def cancel_card(self, session: AsyncSession, card: TaskCard) -> TaskCard:
        if card.status == CardStatus.WAITING_CLONE:
            # Leaves the wait only: the clone it asked for goes on, and the project ends up ready (RF-23).
            card.status = CardStatus.CANCELLED
            _clear_pending_execution(card)
            await session.commit()
            await self.broadcast_card(card)
            return card
        if card.status != CardStatus.RUNNING:
            raise ConflictError("No job is running for this card")
        return await self._cancel_running(session, card)

    async def _cancel_running(self, session: AsyncSession, card: TaskCard) -> TaskCard:
        await self._cancel_job(card)
        card.status = CardStatus.CANCELLED
        card.current_job_id = None
        card.current_runner_id = None
        card.current_runner_protocol_version = None
        _clear_pending_execution(card)
        await session.commit()
        await self.broadcast_card(card)
        return card

    @staticmethod
    def _apply_manual_dispatch_reset(card: TaskCard, *, resume_step_index: int | None = None) -> None:
        """Resets the execution state shared by every manual dispatch (run, retry, step restart).

        A manual decision starts clean: the previous error and in-flight job owner are gone, the
        automatic-resume budget (and its pending marker) is renewed, and the restart's step is the
        given one (`None` runs the whole chain).
        """
        card.current_job_id = None
        card.current_runner_id = None
        card.current_runner_protocol_version = None
        card.last_error = None
        card.resume_step_index = resume_step_index
        card.auto_resume_attempts = 0
        card.auto_resume_window_started_at = None
        card.auto_resume_pending = False

    async def retry_card(
        self, session: AsyncSession, card: TaskCard, *, requested_by: uuid.UUID | None = None
    ) -> TaskCard:
        if card.type == CardType.EPIC:
            raise EpicCardAgentForbiddenError(card_chain.CARD_EPIC_FORBIDDEN)
        if card.status not in RETRYABLE:
            raise ConflictError(f"Cards with status '{card.status}' cannot be retried")
        if requested_by is not None:
            await set_requester(session, card, requested_by)
        # Retry always runs the whole chain, even over a queued restart or Play; a manual decision
        # renews the automatic-resume budget and clears the previous error and the Play/resume marks.
        _clear_pending_execution(card)
        self._apply_manual_dispatch_reset(card)
        await self.trigger_column(session, card, retry=True, origin="manual")
        return card

    async def run_card(
        self, session: AsyncSession, card: TaskCard, *, requested_by: uuid.UUID | None = None
    ) -> TaskCard:
        """Runs the whole chain of the card's current column as a manual action (RF-16, RF-19, D6).

        Unlike a retry, this is a new execution: its runs do not point to the ones they redo. It runs
        regardless of the card's agentic flag, which is left as it is. Any non-archived card in a column
        with agents qualifies while it has no active run (D10); the compare-and-set on the non-active
        statuses keeps two clicks from dispatching twice (D11).
        """
        if card.type == CardType.EPIC:
            raise EpicCardAgentForbiddenError(card_chain.CARD_EPIC_FORBIDDEN)
        if card.is_archived:
            raise ConflictError("Archived cards cannot run agents")
        if card.status in ACTIVE_RUN_CARD_STATUSES:
            raise ConflictError(f"Cards with status '{card.status}' cannot run agents")
        steps = await board_service.get_column_steps(session, card.board_id, card.column)
        if not steps:
            raise ConflictError("The card's column has no agents to run")
        claimed = await session.execute(
            update(TaskCard)
            .where(TaskCard.id == card.id, TaskCard.status.not_in(ACTIVE_RUN_CARD_STATUSES))
            .values(
                status=CardStatus.QUEUED,
                current_job_id=None,
                current_runner_id=None,
                current_runner_protocol_version=None,
                last_error=None,
                resume_step_index=None,
                auto_resume_attempts=0,
                auto_resume_window_started_at=None,
                isolated_step_index=None,
                isolated_agent_id=None,
                queued_at=None,
                auto_resume_pending=False,
            )
            .execution_options(synchronize_session=False)
        )
        if claimed.rowcount == 0:  # type: ignore[attr-defined]
            await session.rollback()
            raise ConflictError("The card is already running or queued")
        card.status = CardStatus.QUEUED
        # A manual run is a new user decision: the whole chain from the first agent, not a
        # re-execution, with no resume, no retry links and a fresh automatic-resume budget (D14, D18).
        _clear_pending_execution(card)
        self._apply_manual_dispatch_reset(card)
        if requested_by is not None:
            await set_requester(session, card, requested_by)
        await self.trigger_column(session, card, origin="manual")
        return card

    async def run_step(
        self,
        session: AsyncSession,
        card: TaskCard,
        step_index: int,
        agent_id: uuid.UUID,
        *,
        requested_by: uuid.UUID | None = None,
    ) -> TaskCard:
        """Runs only this chain step on demand (Play, feature 016, D2/D9).

        Independent of the agentic flag, which is left as it is. The compare-and-set on the non-active
        statuses keeps two simultaneous clicks from dispatching twice (D9).
        """
        await card_chain.validate_run_step(session, card, step_index, agent_id)
        claimed = await session.execute(
            update(TaskCard)
            .where(TaskCard.id == card.id, TaskCard.status.not_in(ACTIVE_RUN_CARD_STATUSES))
            .values(
                status=CardStatus.QUEUED,
                last_error=None,
                isolated_step_index=step_index,
                isolated_agent_id=agent_id,
                resume_step_index=None,
                queued_at=None,
                auto_resume_pending=False,
                auto_resume_attempts=0,
                auto_resume_window_started_at=None,
            )
            .execution_options(synchronize_session=False)
        )
        if claimed.rowcount == 0:  # type: ignore[attr-defined]
            await session.rollback()
            raise CardBusyError(card_chain.CARD_BUSY)
        card.status = CardStatus.QUEUED
        card.last_error = None
        card.isolated_step_index = step_index
        card.isolated_agent_id = agent_id
        card.resume_step_index = None
        card.queued_at = None
        card.auto_resume_pending = False
        card.auto_resume_attempts = 0
        card.auto_resume_window_started_at = None
        if requested_by is not None:
            await set_requester(session, card, requested_by)
        await self.trigger_column(session, card, origin="manual")
        return card

    async def restart_step(
        self,
        session: AsyncSession,
        card: TaskCard,
        step_index: int,
        agent_id: uuid.UUID,
        *,
        requested_by: uuid.UUID | None = None,
    ) -> TaskCard:
        """Runs the chain again from `step_index` as the automatic flow would (feature 016, R1):
        a new job with steps `step_index..end`, the first receiving the context composed now (epic 04edd5a0, D5)."""
        steps, latest = await card_chain.validate_restart(session, card, step_index, agent_id)
        # Compare-and-set on the status read above: of two concurrent restarts only one matches
        # the row (R8). The update stays in the dispatch's transaction, so no one sees it half done.
        claimed = await session.execute(
            update(TaskCard)
            .where(TaskCard.id == card.id, TaskCard.status == card.status)
            .values(
                status=CardStatus.QUEUED,
                current_job_id=None,
                current_runner_id=None,
                current_runner_protocol_version=None,
                last_error=None,
                resume_step_index=step_index,
                auto_resume_attempts=0,
                auto_resume_window_started_at=None,
                auto_resume_pending=False,
                isolated_step_index=None,
                isolated_agent_id=None,
            )
            .execution_options(synchronize_session=False)
        )
        if claimed.rowcount == 0:  # type: ignore[attr-defined]
            await session.rollback()
            raise CardBusyError(card_chain.CARD_BUSY)
        card.status = CardStatus.QUEUED
        _clear_pending_execution(card)
        self._apply_manual_dispatch_reset(card, resume_step_index=step_index)
        if requested_by is not None:
            await set_requester(session, card, requested_by)
        await self._dispatch_card_job(session, card, steps, step_index, retry=True)
        return card

    async def stop_step(
        self, session: AsyncSession, card: TaskCard, step_index: int, agent_id: uuid.UUID
    ) -> TaskCard:
        """Stops the running agent and the rest of the chain: the card's job is cancelled (R7)."""
        await card_chain.validate_stop(session, card, step_index, agent_id)
        return await self._cancel_running(session, card)

    async def archive_card(self, session: AsyncSession, card: TaskCard) -> TaskCard:
        completed_epic = await epic_execution.validate_epic_completion(session, card)
        was_waiting = card.status == CardStatus.WAITING_SLOT
        card.is_archived = True
        card.archived_at = utcnow()
        if card.status not in (CardStatus.SUCCESS,):
            card.status = CardStatus.SUCCESS
        card.current_job_id = None
        _clear_pending_execution(card)
        if completed_epic is not None:
            completed_epic.status = EpicStatus.COMPLETED
            completed_epic.completed_at = utcnow()
        await session.commit()
        await self.broadcast_card(card)
        if completed_epic is not None:
            await self.broadcast_epic(completed_epic)
        if was_waiting:
            await self.broadcast_slot_queue(card.project_id)
        # The card ended its cycle: its worktree goes away, the branch stays (FR-036).
        await self.release_worktree(card.project_id, "card", card.id)
        if completed_epic is not None:
            await self.release_worktree(completed_epic.project_id, "epic", completed_epic.id)
        return card

    # ---------- runner lifecycle ----------

    async def recover_after_restart(self) -> None:
        """Rebuilds the lost-jobs grace from the cards left running, then fails what nobody can reclaim.

        The runner process survives a backend restart (deploy, sleep) and reconnects claiming its jobs
        (v15): keeping those cards RUNNING during the grace lets the agent finish instead of losing the
        card on every deploy. Cards without a job id, and every run whose job was not kept, fail as before."""
        grace = self._grace_seconds()
        kept: set[uuid.UUID] = set()
        async with db.session() as session:
            if grace > 0:
                running_cards = (
                    await session.scalars(
                        select(TaskCard).where(
                            TaskCard.status == CardStatus.RUNNING, TaskCard.current_job_id.is_not(None)
                        )
                    )
                ).all()
                deadline = time.monotonic() + grace
                for card in running_cards:
                    assert card.current_job_id is not None
                    protocol = card.current_runner_protocol_version
                    # Only v15 runners claim their jobs on reconnection: an older runner (or a job left by
                    # a pre-v15 backend, with no owner recorded) keeps failing immediately as before.
                    if protocol is None or protocol < JOB_CLAIM_PROTOCOL_VERSION:
                        continue
                    self._lost_jobs[card.current_job_id] = _LostCardJob(
                        job_id=card.current_job_id,
                        card_id=card.id,
                        project_id=card.project_id,
                        owner_id=card.requested_by_id,
                        runner_id=card.current_runner_id,
                        runner_name="unknown",
                        job=ActiveJob(JobKind.CARD, card.id, project_id=card.project_id),
                        last_error="Server restarted during the job",
                        deadline=deadline,
                    )
                    kept.add(card.current_job_id)
            card_update = update(TaskCard).where(TaskCard.status == CardStatus.RUNNING)
            if kept:
                card_update = card_update.where(
                    or_(TaskCard.current_job_id.is_(None), TaskCard.current_job_id.not_in(kept))
                )
            cards = await session.execute(
                card_update.values(
                    status=CardStatus.RUNNER_DISCONNECTED,
                    current_job_id=None,
                    current_runner_id=None,
                    current_runner_protocol_version=None,
                    last_error="Server restarted during the job",
                    # Recency for the v15 automatic resume: a redeploy must not replay old failures.
                    runner_disconnected_at=utcnow(),
                )
            )
            run_update = update(AgentRun).where(AgentRun.status == AgentRunStatus.RUNNING)
            pending_update = update(AgentRun).where(AgentRun.status == AgentRunStatus.PENDING)
            if kept:
                # The kept jobs keep their running step and their pending steps: the runner still owns them.
                run_update = run_update.where(or_(AgentRun.job_id.is_(None), AgentRun.job_id.not_in(kept)))
                pending_update = pending_update.where(or_(AgentRun.job_id.is_(None), AgentRun.job_id.not_in(kept)))
            runs = await session.execute(
                run_update.values(status=AgentRunStatus.FAILED, error="runner_disconnected", finished_at=utcnow())
            )
            skipped = await session.execute(pending_update.values(status=AgentRunStatus.SKIPPED))
            # Epic jobs that were running go back to the queue (the runner will redo them idempotently).
            await session.execute(
                update(Epic)
                .where(Epic.job_id.is_not(None), Epic.job_action.in_(epic_execution.SLOT_ACTIONS))
                .values(job_id=None, job_queued_at=utcnow())
            )
            await session.execute(update(Epic).where(Epic.job_id.is_not(None)).values(job_id=None))
            # Turns waiting for a clone keep waiting: no runner had them when the process died (D2, RF-04).
            running_turns = await session.scalars(
                select(DiscoverTurn).where(DiscoverTurn.status == DiscoverTurnStatus.RUNNING)
            )
            for turn in running_turns.all():
                idea = await session.get(DiscoverIdea, turn.idea_id)
                if idea is not None:
                    await discover_service.finish_turn(
                        session, idea, turn, DiscoverTurnStatus.FAILED, error="Servidor reiniciado durante o turno"
                    )
            await session.commit()
        logger.warning(
            "Recovered after restart: %d card(s) marked runner_disconnected, %d run(s) failed, %d skipped, "
            "%d job(s) kept for the reconnect grace",
            cast(CursorResult[Any], cards).rowcount,
            cast(CursorResult[Any], runs).rowcount,
            cast(CursorResult[Any], skipped).rowcount,
            len(kept),
        )

    async def on_runner_online(self, conn: RunnerConnection) -> None:
        """A machine of `conn.owner_id` came online: their whole queue leaves in one FIFO pass by
        `queued_at`, across every project of the owner (research R19, AD-137)."""
        await self.notify_runner_status(conn.owner_id, conn.projects)
        # v15: cards this machine lost within the recency window go back to the queue first, so the drain
        # below dispatches them together with the work that was already waiting (runner disconnections).
        await self.auto_resume_cards(conn)
        await self.drain_queue(conn.owner_id)

    @staticmethod
    def _mark_runner_disconnected(card: TaskCard, error: str) -> None:
        """Records the card's loss of its machine (v15): the auto-resume window starts from this moment.

        `auto_resume_attempts` is kept on purpose: a card that is re-executed and disconnects again must
        still run out of the per-card limit instead of retrying forever."""
        card.status = CardStatus.RUNNER_DISCONNECTED
        card.current_job_id = None
        card.current_runner_id = None
        card.current_runner_protocol_version = None
        card.last_error = error
        card.runner_disconnected_at = utcnow()
        card.auto_resume_pending = False

    async def auto_resume_cards(self, conn: RunnerConnection) -> int:
        """Requeues the owner's recent `runner_disconnected` cards when one of their machines reconnects.

        Only cards of the projects the machine serves, with the agentic flag on, whose disconnect happened
        inside the recency window. The card goes back to `queued` and the caller's queue drain dispatches
        it, so a restart or a sleep that exceeded the grace no longer needs a manual retry. The attempt
        counter caps the automatic retries per card within the window."""
        settings = get_settings()
        max_attempts = max(0, settings.runner_auto_resume_max_attempts)
        window = timedelta(hours=max(0.0, settings.runner_auto_resume_window_hours))
        if max_attempts == 0 or window <= timedelta(0) or not conn.projects:
            return 0
        now = utcnow()
        resumed: list[TaskCard] = []
        async with self._slot_lock(conn.owner_id), db.session() as session:
            cards = (
                await session.scalars(
                    select(TaskCard)
                    .outerjoin(Epic, Epic.id == TaskCard.epic_id)
                    .where(
                        TaskCard.status == CardStatus.RUNNER_DISCONNECTED,
                        TaskCard.requested_by_id == conn.owner_id,
                        TaskCard.project_id.in_(conn.projects),
                        TaskCard.is_archived.is_(False),
                        # A card of an archived epic is read-only: the drain would never dispatch it, so
                        # requeuing it here would leave it stuck in QUEUED forever.
                        active_card_filter(),
                        TaskCard.agentic_execution.is_(True),
                        TaskCard.type != CardType.EPIC,
                        TaskCard.runner_disconnected_at.is_not(None),
                        TaskCard.runner_disconnected_at >= now - window,
                    )
                    .order_by(TaskCard.runner_disconnected_at, TaskCard.id)
                )
            ).all()
            for card in cards:
                started = card.auto_resume_window_started_at
                # SQLite hands back naive datetimes; compare them as UTC so the window works on both backends.
                started_at = (
                    started if started is None or started.tzinfo is not None else started.replace(tzinfo=UTC)
                )
                reset_window = started_at is None or now - started_at > window
                if not reset_window and card.auto_resume_attempts >= max_attempts:
                    continue
                attempts = 1 if reset_window else card.auto_resume_attempts + 1
                # Compare-and-set on `runner_disconnected`: of two concurrent reconnections selecting the
                # same card only one claims it, so the other cannot overwrite a later RUNNING back to QUEUED
                # or dispatch it a second time (R12).
                claimed = await session.execute(
                    update(TaskCard)
                    .where(TaskCard.id == card.id, TaskCard.status == CardStatus.RUNNER_DISCONNECTED)
                    .values(
                        auto_resume_attempts=attempts,
                        auto_resume_window_started_at=now if reset_window else started,
                        resume_step_index=None,
                        status=CardStatus.QUEUED,
                        current_job_id=None,
                        current_runner_id=None,
                        current_runner_protocol_version=None,
                        queued_at=now,
                        auto_resume_pending=True,
                    )
                    .execution_options(synchronize_session=False)
                )
                if claimed.rowcount == 0:  # type: ignore[attr-defined]
                    continue
                card.auto_resume_attempts = attempts
                if reset_window:
                    card.auto_resume_window_started_at = now
                # The whole chain, as a retry: the interrupted step's partial work is not resumed locally.
                card.resume_step_index = None
                card.status = CardStatus.QUEUED
                card.current_job_id = None
                card.current_runner_id = None
                card.current_runner_protocol_version = None
                card.queued_at = now
                card.auto_resume_pending = True
                resumed.append(card)
            if resumed:
                await session.commit()
        for card in resumed:
            await self.broadcast_card(card)
        if resumed:
            logger.info(
                "Runner %s online: %d card(s) resumed automatically after runner_disconnected",
                conn.name,
                len(resumed),
            )
        return len(resumed)

    @staticmethod
    def _grace_seconds() -> float:
        return max(0.0, get_settings().runner_reconnect_grace_seconds)

    def clear_lost_jobs(self) -> None:
        """Drops the registry between tests (or when the process is shutting down): jobs are memory state."""
        self._lost_jobs.clear()

    @staticmethod
    def _claimable(record: _LostCardJob, conn: RunnerConnection) -> bool:
        """Only the owner's machine, the same machine when the record knows it, serving the card's project."""
        if record.owner_id is not None and record.owner_id != conn.owner_id:
            return False
        if record.runner_id is not None and record.runner_id != conn.runner_id:
            return False
        return conn.serves(record.project_id)

    def _card_claimable(self, card: TaskCard, job_id: uuid.UUID, conn: RunnerConnection) -> bool:
        """A job discovered from its AgentRun still belongs to this owner, machine and served project."""
        record = _LostCardJob(
            job_id=job_id,
            card_id=card.id,
            project_id=card.project_id,
            owner_id=card.requested_by_id,
            runner_id=card.current_runner_id,
            runner_name=conn.name,
            job=ActiveJob(JobKind.CARD, card.id, project_id=card.project_id),
            last_error="",
            deadline=0.0,
        )
        return self._claimable(record, conn)

    def _live_claimer(self, record: _LostCardJob) -> RunnerConnection | None:
        """A live session of the record's machine that claimed the job, adopted or still only listed (v15)."""
        if record.runner_id is not None:
            conn = self.connections.get_runner(record.runner_id)
            candidates = [conn] if conn is not None else []
        elif record.owner_id is not None:
            candidates = self.connections.runners_of(record.owner_id)
        else:
            candidates = self.connections.all_runners()
        return next(
            (
                conn
                for conn in candidates
                if conn.supports_job_claim
                and (record.job_id in conn.claimed_jobs or record.job_id in conn.active_jobs)
                and self._claimable(record, conn)
            ),
            None,
        )

    async def adopt_jobs(self, conn: RunnerConnection, replaced: RunnerConnection | None = None) -> int:
        """Moves the card jobs a reconnecting v15 machine lists as still running back into its session.

        Jobs of the replaced socket move first; the rest come from the lost-jobs grace registry. Only a card
        still RUNNING on that very job is adopted: one cancelled (or moved) while its job was in flight has
        the job cancelled on the reconnected session instead. Epic and discover jobs are never adopted: their
        own failure path is unchanged (scoped to card jobs)."""
        if not conn.supports_job_claim or not conn.claimed_jobs:
            return 0
        adopted = 0
        stale: list[tuple[uuid.UUID, uuid.UUID]] = []
        async with self._lost_lock, db.session() as session:
            for job_id in conn.claimed_jobs:
                if job_id in conn.active_jobs:
                    continue
                job: ActiveJob | None = None
                card_id: uuid.UUID | None = None
                if replaced is not None:
                    candidate = replaced.active_jobs.get(job_id)
                    if candidate is not None and candidate.kind == JobKind.CARD:
                        replaced.active_jobs.pop(job_id, None)
                        job = candidate
                        card_id = candidate.task_id
                if job is None:
                    record = self._lost_jobs.get(job_id)
                    if record is not None:
                        if not self._claimable(record, conn):
                            continue
                        del self._lost_jobs[job_id]
                        card_id = record.card_id
                        job = record.job
                if job is not None:
                    card = await session.get(TaskCard, card_id) if card_id is not None else None
                    if card is None or card.status != CardStatus.RUNNING or card.current_job_id != job_id:
                        if card_id is not None:
                            stale.append((card_id, job_id))
                        continue
                    if not self._card_claimable(card, job_id, conn):
                        stale.append((card.id, job_id))
                        continue
                    conn.active_jobs[job_id] = job
                    adopted += 1
                    continue
                # Neither the replaced socket nor the grace knew the job. A card job whose card no longer
                # owns it was cancelled (or moved) in flight and must be stopped on the machine.
                found = await session.scalar(
                    select(AgentRun.card_id)
                    .where(AgentRun.job_id == job_id, AgentRun.card_id.is_not(None))
                    .limit(1)
                )
                if found is None:
                    continue
                card = await session.get(TaskCard, found)
                if card is None or card.status != CardStatus.RUNNING or card.current_job_id != job_id:
                    stale.append((found, job_id))
                    continue
                # A live card still owns the job even without a grace entry: reconstruct it so its finish is
                # accepted instead of leaving the card RUNNING with nobody to report, but only for the
                # machine and project that actually own the card (R13).
                if not self._card_claimable(card, job_id, conn):
                    stale.append((card.id, job_id))
                    continue
                conn.active_jobs[job_id] = ActiveJob(JobKind.CARD, card.id, project_id=card.project_id)
                adopted += 1
        for card_id, job_id in stale:
            self._log_meta.pop(job_id, None)
            await self.connections.send_to_runner(conn, JobCancel(task_id=card_id, job_id=job_id))
        if adopted:
            logger.warning(
                "Runner %s reclaimed %d card job(s) after reconnecting (session %s)",
                conn.name,
                adopted,
                conn.session_id or "?",
            )
        if stale:
            logger.warning(
                "Runner %s reported %d card job(s) no longer current; cancelling them (session %s)",
                conn.name,
                len(stale),
                conn.session_id or "?",
            )
        return adopted

    async def expire_lost_jobs(self, runner_id: uuid.UUID | None = None, *, owner_id: uuid.UUID | None = None) -> int:
        """Fails lost card jobs past their grace, or all of `runner_id`'s after it reconnected without them.

        Records whose machine was unknown (restart of an older backend) expire when any of the owner's
        machines reconnects without claiming them. Before failing, a live session that claimed the job (a
        registration racing the disconnect handler) adopts it instead: the machine is running the agent, so
        the card must not be failed."""
        now = time.monotonic()
        async with self._lost_lock:
            if runner_id is None:
                due = [record for record in self._lost_jobs.values() if now >= record.deadline]
            else:
                due = [
                    record
                    for record in self._lost_jobs.values()
                    if record.runner_id == runner_id
                    or (
                        record.runner_id is None
                        and owner_id is not None
                        and record.owner_id == owner_id
                    )
                ]
            for record in due:
                del self._lost_jobs[record.job_id]
        for record in due:
            await self._fail_lost_job(record)
        return len(due)

    async def _fail_lost_job(self, record: _LostCardJob) -> None:
        """The grace ended without a claim: the card goes to `runner_disconnected`, as a pre-v15 runner does."""
        async with self._lost_lock:
            conn = self._live_claimer(record)
            if conn is not None:
                if record.job_id in conn.active_jobs:
                    # The live session already adopted the job (a reconnect racing the old handler): the
                    # card stays RUNNING and its finish is still expected from this session (R11).
                    logger.warning(
                        "Runner %s already owns card job %s at the end of the grace", conn.name, record.job_id
                    )
                    return
                conn.active_jobs[record.job_id] = record.job
                logger.warning(
                    "Runner %s reclaimed card job %s at the end of the grace", conn.name, record.job_id
                )
                return
        async with db.session() as session:
            card = await session.get(TaskCard, record.card_id)
            if card is None or card.status != CardStatus.RUNNING or card.current_job_id != record.job_id:
                return
            await self._close_runs(session, record.job_id, "runner_disconnected")
            self._mark_runner_disconnected(card, record.last_error)
            await session.commit()
        self._log_meta.pop(record.job_id, None)
        self._log_seq.pop(record.job_id, None)
        await self.broadcast_card(card)
        logger.warning(
            "Grace ended without a claim: card %s failed as runner_disconnected (runner %s, job %s)",
            record.card_id,
            record.runner_name,
            record.job_id,
        )

    async def on_runner_lost(self, conn: RunnerConnection, *, release_queue: bool = True) -> None:
        """Runner disconnected or missed heartbeats: its in-flight jobs and clones can no longer complete.

        Card jobs of a v15 machine are first kept in the reconnect grace registry: the agent may still be
        running locally and a reconnection that claims it continues the job. Every other job (and every job
        of an older runner) fails immediately, as before. The requests the machine was only pre-selected for
        and nobody confirmed are cancelled and their cards go back to the queue (D8, D22, D23).
        `release_queue=False` leaves that queue drain to the caller, which a replaced session needs until its
        new socket finished registering (D24)."""
        # Logs accepted before the loss still belong to the job: persist them before it is failed.
        await self._flush_logs("runner loss")
        for job_id, job in conn.active_jobs.items():
            if job.kind == JobKind.EPIC:
                self._forget_epic_logs(job_id=job_id)
            elif job.kind == JobKind.DISCOVER:
                self._discover_logs.pop(job_id, None)
        # Cancelled jobs of this session have no runner left to send their final frames: drop their caches.
        for job_id, (runner_id, _) in list(self._draining_log_jobs.items()):
            if runner_id == conn.runner_id:
                self._draining_log_jobs.pop(job_id, None)
                self._log_meta.pop(job_id, None)
                self._log_seq.pop(job_id, None)
        deferred: dict[uuid.UUID, _LostCardJob] = {}
        kept: set[uuid.UUID] = set()
        grace = self._grace_seconds()
        if grace > 0 and conn.supports_job_claim:
            deadline = time.monotonic() + grace
            async with self._lost_lock:
                # A reconnect racing this handler may already have adopted the job into a live session of
                # the same machine: it is no longer the lost session's job (R11).
                live = self.connections.get_runner(conn.runner_id)
                live_owned = (
                    set(live.active_jobs)
                    if live is not None and live is not conn
                    else set()
                )
                for job_id, job in conn.active_jobs.items():
                    if job.kind != JobKind.CARD or job.task_id is None or job.project_id is None:
                        continue
                    if job_id in live_owned or job_id in self._lost_jobs:
                        # Already adopted elsewhere or reserved by another grace record: do not overwrite
                        # it and do not fail the card for this session's loss.
                        kept.add(job_id)
                        continue
                    deferred[job_id] = _LostCardJob(
                        job_id=job_id,
                        card_id=job.task_id,
                        project_id=job.project_id,
                        owner_id=conn.owner_id,
                        runner_id=conn.runner_id,
                        runner_name=conn.name,
                        job=job,
                        last_error=f"Runner '{conn.name}' disconnected during the job",
                        deadline=deadline,
                    )
                    kept.add(job_id)
                if deferred:
                    self._lost_jobs.update(deferred)
        async with db.session() as session:
            for job_id in conn.active_jobs:
                if job_id in kept:
                    continue
                self._log_meta.pop(job_id, None)
                await self._close_runs(session, job_id, "runner_disconnected")
            await session.commit()
            # The job kind decides what to fail (research R9).
            for job_id, job in list(conn.active_jobs.items()):
                if job_id in kept:
                    continue
                if job.kind == JobKind.CARD:
                    card = await session.get(TaskCard, job.task_id) if job.task_id is not None else None
                    if card is not None and card.current_job_id == job_id:
                        self._mark_runner_disconnected(
                            card, f"Runner '{conn.name}' disconnected during the job"
                        )
                        await session.commit()
                        await self.broadcast_card(card)
                elif job.kind == JobKind.EPIC:
                    epic = await epic_execution.fail_running_job(
                        session, job_id, f"Runner '{conn.name}' desconectou durante o job do épico"
                    )
                    await session.commit()
                    if epic is not None:
                        await self.broadcast_epic(epic)
                else:
                    await self._fail_discover_job(session, job_id, discover_service.RUNNER_LOST)
            conn.active_jobs.clear()
            # A clone this machine had in flight ends now: nothing can deliver its result anymore (RF-24, D18).
            lost_clones = await clone_service.fail_in_flight(session, conn.runner_id)
            # A request waiting for the confirmation of the user cannot be confirmed on it anymore (D8, D22).
            cancelled = await clone_service.cancel_awaiting(session, conn.runner_id)
        for request in [*lost_clones, *cancelled]:
            await clone_service.notify_state(
                conn.owner_id, request.project_id, conn.runner_id, repository_id=request.repository_id
            )
            await clone_service.notify_request(conn.owner_id, request.id)
        for project_id, repository_id in sorted(
            {(request.project_id, request.repository_id) for request in lost_clones}, key=str
        ):
            await self._fail_cards_after_lost_clone(conn.owner_id, project_id, repository_id)
        cancelled_projects = sorted({request.project_id for request in cancelled})
        for project_id in cancelled_projects:
            await self.requeue_waiting_clone(conn.owner_id, project_id)
        if cancelled_projects and release_queue:
            await self.drain_queue(conn.owner_id)
        await self.notify_runner_status(conn.owner_id, conn.projects)
        if deferred:
            logger.warning(
                "Runner %s lost %d card job(s) kept for a %.0fs reconnect grace",
                conn.name,
                len(deferred),
                grace,
            )

    # ---------- agent runs ----------

    @staticmethod
    def _ignored_efforts(runner: RunnerConnection, specs: list[StepSpec]) -> list[int]:
        """Indexes of steps whose effort a pre-v12 runner cannot honor (epic f075e931, D10).

        The connection already carries the protocol: no extra call is made (RNF-06)."""
        if runner.supports_effort:
            return []
        return [index for index, spec in enumerate(specs) if spec.effort is not None]

    @staticmethod
    def _add_effort_ignored_warnings(runs: list[AgentRun], ignored: list[int]) -> None:
        """Marks the pending run of each ignored step; the runner's own warnings are appended after (D16)."""
        for index in ignored:
            runs[index].warnings = [*runs[index].warnings, RunWarning(code=EFFORT_IGNORED_CODE).model_dump()]

    async def _log_effort_ignored_card(
        self, session: AsyncSession, card: TaskCard, job_id: uuid.UUID, *, count: int
    ) -> None:
        """Persists and broadcasts one system line per ignored step, so the card log survives a reload (D10)."""
        if count == 0:
            return
        chunk = f"{EFFORT_IGNORED_MESSAGE}\n"
        for _ in range(count):
            self._log_seq[job_id] += 1
            session.add(
                AgentRunLog(
                    card_id=card.id,
                    job_id=job_id,
                    board_id=card.board_id,
                    column=card.column,
                    seq=self._log_seq[job_id],
                    stream=LogStream.SYSTEM,
                    chunk=chunk,
                )
            )
        await session.commit()
        for _ in range(count):
            await self.connections.broadcast(
                card.project_id,
                CardLogEvent(task_id=card.id, job_id=job_id, stream=LogStream.SYSTEM, chunk=chunk),
            )

    @staticmethod
    def _pending_runs(
        project_id: uuid.UUID,
        job_id: uuid.UUID,
        scope: PipelineScope,
        target: str,
        specs: list[StepSpec],
        *,
        card_id: uuid.UUID | None = None,
        epic_id: uuid.UUID | None = None,
        board: KanbanBoard | None = None,
        isolated: bool = False,
    ) -> list[AgentRun]:
        """One `pending` row per dispatched step, so the UI shows the whole pipeline while it runs.

        The board is assigned (not just its id) so the first broadcast already carries its prefix and name (D12).
        Each spec learns the id of its run (`agent_run_id`, epic 04edd5a0, D10) and `produce_handoff` marks the runs
        of the steps that deliver a handoff.
        """
        for spec in specs:
            spec.agent_run_id = uuid.uuid4()
        return [
            AgentRun(
                id=spec.agent_run_id,
                project_id=project_id,
                job_id=job_id,
                card_id=card_id,
                epic_id=epic_id,
                board_id=board.id if board is not None else None,
                board=board,
                scope=scope,
                target=target,
                step_index=spec.step_index,
                agent_id=spec.agent_id,
                agent_snapshot=_run_snapshot(spec),
                output="",
                skills_called=[],
                warnings=[],
                status=AgentRunStatus.PENDING,
                isolated=isolated,
                produce_handoff=spec.produces,
            )
            for spec in specs
        ]

    async def _broadcast_runs(self, project_id: uuid.UUID, runs: list[AgentRun]) -> None:
        for run in runs:
            await self.connections.broadcast(project_id, AgentRunUpdated(run=AgentRunRead.model_validate(run)))

    async def _close_runs(
        self,
        session: AsyncSession,
        job_id: uuid.UUID,
        reason: str,
        running_status: AgentRunStatus = AgentRunStatus.FAILED,
    ) -> list[AgentRun]:
        """Ends a job's unfinished runs: the running step ends with `running_status`, pending steps never ran."""
        runs = (
            await session.scalars(
                select(AgentRun).where(
                    AgentRun.job_id == job_id,
                    AgentRun.status.in_((AgentRunStatus.PENDING, AgentRunStatus.RUNNING)),
                )
            )
        ).all()
        for run in runs:
            if run.status == AgentRunStatus.RUNNING:
                run.status = running_status
                run.error = reason
                run.finished_at = utcnow()
            else:
                run.status = AgentRunStatus.SKIPPED
        return list(runs)

    async def _close_runs_of_job(
        self,
        job_id: uuid.UUID,
        reason: str,
        running_status: AgentRunStatus = AgentRunStatus.FAILED,
    ) -> None:
        async with db.session() as session:
            runs = await self._close_runs(session, job_id, reason, running_status)
            await session.commit()
        for run in runs:
            await self._broadcast_runs(run.project_id, [run])

    async def _get_run(self, session: AsyncSession, conn: RunnerConnection, job_id: uuid.UUID, step: int) -> AgentRun | None:
        return await session.scalar(
            select(AgentRun).where(
                AgentRun.job_id == job_id,
                AgentRun.step_index == step,
                AgentRun.project_id.in_(conn.projects)
            )
        )

    async def handle_agent_run_started(self, conn: RunnerConnection, msg: AgentRunStarted) -> None:
        async with db.session() as session:
            run = await self._get_run(session, conn, msg.job_id, msg.step_index)
            if run is None or run.status != AgentRunStatus.PENDING:
                return
            run.status = AgentRunStatus.RUNNING
            run.started_at = msg.started_at or utcnow()
            await session.commit()
        await self._broadcast_runs(run.project_id, [run])

    async def handle_agent_run_finished(self, conn: RunnerConnection, msg: AgentRunFinished) -> None:
        # The runner flushed its logs before this event: persist them before exposing the run's result.
        await self._flush_logs("AGENT_RUN_FINISHED")
        async with db.session() as session:
            run = await self._get_run(session, conn, msg.job_id, msg.step_index)
            if run is None or (msg.agent_run_id is not None and msg.agent_run_id != run.id):
                return
            if run.status not in (AgentRunStatus.PENDING, AgentRunStatus.RUNNING):
                # A resend after a reconnection (idempotent by `agent_run_id`, D10): nothing is saved twice, and the
                # answer the runner is waiting for goes out again.
                if run.card_id is not None:
                    self._schedule_step_pipeline(conn, msg, run.id)
                return
            run.status = AgentRunStatus(msg.status)
            run.output = msg.output
            run.skills_called = msg.skills_called
            # Platform warnings (e.g. effort_ignored) come first and survive the runner's own (D10, D16).
            run.warnings = [*(run.warnings or []), *(w.model_dump() for w in msg.warnings)]
            run.error = msg.error
            if msg.fallback is not None:
                logs, truncated = _primary_logs(msg)
                # Deferred column: written here, read only by the fallback-logs endpoint (D5).
                run.fallback_primary_logs = logs
                run.fallback_info, run.error = _runner_unaware_of_fallback_harness(
                    conn,
                    _fallback_info(run, msg, logs_available=logs is not None, logs_truncated=truncated),
                    run.error,
                )
            elif (outdated := _outdated_runner_fallback(conn, run, msg)) is not None:
                # A pre-v17 runner cannot run the fallback: the step fails with both reasons (D2, RF-14).
                run.fallback_info = outdated
                run.error = fallback_errors.compose_failure(
                    msg.error, fallback_errors.fallback_label(outdated), outdated["error"]
                )
            if msg.handoff is not None and msg.status == "success":
                # The runner validated the block; the cloud does not trust it blindly (feature 027, R4).
                try:
                    # The manifest's ceilings are checked again here (epic 04edd5a0, D6): the cloud does not trust the
                    # runner's cuts either. Codes the runner already warned about are not repeated.
                    extra_codes: list[str] = []
                    produce = await handoff_service.agent_produce(session, run.agent_id)
                    produced = apply_produce(
                        HandoffContent.model_validate(
                            msg.handoff, context={"produce": produce.default_fields} if produce is not None else None
                        ),
                        produce,
                        extra_codes,
                    ).model_dump()
                    run.warnings = [
                        *(run.warnings or []),
                        *handoff_service.extra_warnings(extra_codes, known={w.code for w in msg.warnings}),
                    ]
                    # The agent's references ride along until the handoff is saved, when the system's are merged in
                    # (epic 3d19367b, D15); an invalid block drops them, never the handoff (D16).
                    # The runner may already have dropped them (`handoff_refs_discarded` warning, D4/D8).
                    if any(w.code == handoff_service.REFS_DISCARDED_CODE for w in msg.warnings):
                        produced["refs_discarded"] = True
                    elif msg.handoff.get("refs") is not None:
                        try:
                            produced["refs"] = AgentHandoffRefs.model_validate(msg.handoff["refs"]).model_dump(
                                mode="json"
                            )
                        except ValidationError as refs_exc:
                            # Never marks the run as failed: only the references go, with a visible warning.
                            produced["refs_discarded"] = True
                            run.warnings = [*(run.warnings or []), handoff_service.refs_discarded_warning(refs_exc)]
                    run.produced_handoff = produced
                except ValidationError:
                    # The step pipeline recovers it from the output (LLM) and only fails the run if that fails too.
                    run.produced_handoff = None
            # Feature 039: record the declared verdict, else derive the outcome from the final status
            # (status wins); the reason is truncated again here as a guard (data-model.md).
            run.outcome, run.outcome_reason = _derive_run_outcome(
                run.status, msg if run.error == msg.error else msg.model_copy(update={"error": run.error})
            )
            run.started_at = run.started_at or utcnow()
            run.finished_at = msg.finished_at or utcnow()
            await _record_run_usage(session, run, msg)
            await session.commit()
            await session.refresh(run, ["usages"])  # browsers show the run's usage right away (US3)
        await self._broadcast_runs(run.project_id, [run])
        if msg.status == "success" and run.card_id is not None:
            self._schedule_step_pipeline(conn, msg, run.id)

    # ---------- context per step (epic 04edd5a0, D5, D7) ----------

    def _schedule_step_pipeline(self, conn: RunnerConnection, msg: AgentRunFinished, run_id: uuid.UUID) -> None:
        """Queues what follows a finished step, after the job's earlier ones: the receive loop never waits for it."""
        job_id = msg.job_id
        previous = self._step_tasks.get(job_id)

        async def pipeline() -> None:
            if previous is not None:
                with contextlib.suppress(Exception):
                    await asyncio.shield(previous)
            await self._after_step(conn, msg, run_id)

        task = asyncio.create_task(pipeline(), name=f"after-step-{run_id}")
        self._step_tasks[job_id] = task

        def forget(done: asyncio.Task[None]) -> None:
            if self._step_tasks.get(job_id) is done:
                self._step_tasks.pop(job_id, None)

        task.add_done_callback(forget)

    async def _await_step_pipeline(self, job_id: uuid.UUID) -> None:
        """`JOB_FINISHED` comes after the last step's pipeline: its handoff is saved before the card moves on."""
        task = self._step_tasks.get(job_id)
        if task is not None:
            with contextlib.suppress(Exception):
                await asyncio.shield(task)

    async def _after_step(self, conn: RunnerConnection, msg: AgentRunFinished, run_id: uuid.UUID) -> None:
        try:
            await self._step_pipeline(conn, msg, run_id)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Post-step pipeline of run %s failed", run_id)
            await self._fail_step_context(conn, run_id, STEP_CONTEXT_FAILED)

    async def _step_pipeline(self, conn: RunnerConnection, msg: AgentRunFinished, run_id: uuid.UUID) -> None:
        """Saves the step's handoff, composes the next step's context, records it and answers the runner (D5, D7)."""
        async with db.session() as session:
            run = await session.get(AgentRun, run_id)
            card = await session.get(TaskCard, run.card_id) if run is not None and run.card_id is not None else None
            if run is None or card is None:
                return
            if run.status == AgentRunStatus.FAILED and (run.error or "").startswith(HANDOFF_ERROR_PREFIX):
                # A resend of a producer that already failed: the answer is the cancellation again.
                await self._send_handoff_cancel(conn, card, run)
                return
            if run.status != AgentRunStatus.SUCCESS or card.status != CardStatus.RUNNING or card.current_job_id != run.job_id:
                return
            if run.produce_handoff:
                detail = await self._save_step_handoff(session, card, run, msg)
                if detail is not None:
                    await self._fail_producer(session, conn, card, run, detail)
                    return
            next_run = await session.scalar(
                select(AgentRun)
                .where(
                    AgentRun.job_id == run.job_id,
                    AgentRun.step_index > run.step_index,
                    AgentRun.status == AgentRunStatus.PENDING,
                )
                .order_by(AgentRun.step_index)
                .limit(1)
            )
            if next_run is None:
                return
            reply = StepContext(
                task_id=card.id,
                job_id=run.job_id,
                step_index=next_run.step_index,
                agent_run_id=next_run.id,
            )
            recorded = await session.scalar(
                select(AgentRunContext)
                .where(AgentRunContext.agent_run_id == next_run.id)
                .options(undefer(AgentRunContext.text))
            )
            if recorded is not None:
                # Already composed for this run: a resend gets exactly what was recorded (D9, D10).
                text = recorded.text
            else:
                composed = await self._compose_step(session, card, next_run.step_index)
                text = handoff_service.render_context(composed)
                handoff_service.record_context(session, next_run.id, composed, text)
                await session.commit()
            if card.platform_notices:
                column_steps = await board_service.get_column_steps(session, card.board_id, card.column)
                job_indexes = sorted(
                    await session.scalars(select(AgentRun.step_index).where(AgentRun.job_id == run.job_id))
                )
                column = await board_service.find_column(session, card.board_id, card.column)
                reply.platform_notices = platform_notices_for(
                    card, column_steps, job_indexes, next_run.step_index, in_final=is_final_column(column)
                )
        reply.context_text = text
        await self.connections.send_to_runner(conn, reply)

    async def _compose_step(
        self, session: AsyncSession, card: TaskCard, step_index: int
    ) -> handoff_service.ComposedDispatch | None:
        """The context of the step at `step_index`, composed now from the newest versions (RF-09, D4)."""
        steps = await board_service.get_column_steps(session, card.board_id, card.column)
        column = await board_service.find_column(session, card.board_id, card.column)
        if not steps and not (card.merge_conflict_at is not None and not is_final_column(column)):
            return None
        return await handoff_service.compose_for_dispatch(session, card, steps, step_index)

    async def _save_step_handoff(
        self, session: AsyncSession, card: TaskCard, run: AgentRun, msg: AgentRunFinished
    ) -> str | None:
        """Saves the version of a producing step as soon as it ends (RF-08, D7); None on success, else why it failed.

        A block the runner could not extract is recovered from the output by the LLM; without a usable handoff
        nothing is invented. Idempotent by the run: a version already saved for it is kept."""
        saved = await session.scalar(select(CardHandoff.id).where(CardHandoff.agent_run_id == run.id))
        if saved is not None:
            return None
        recovered = False
        agent_refs: AgentHandoffRefs | None = None
        agent_refs_status: handoff_service.AgentRefsStatus = "absent"
        produce = await handoff_service.agent_produce(session, run.agent_id)
        if run.produced_handoff is None:
            agent_model_id, agent_model_identifier = await self._resolve_run_agent_model(session, run)
            recovery_codes: list[str] = []
            normalized, detail = await handoff_service.normalize_handoff_output(
                session,
                raw_output=run.output or "",
                project_id=card.project_id,
                epic_id=card.epic_id,
                agent_model_id=agent_model_id,
                agent_model_identifier=agent_model_identifier,
                produce=produce,
                warnings=recovery_codes,
            )
            if normalized is None:
                return (detail or handoff_service.HANDOFF_MISSING).strip()
            run.produced_handoff = normalized.model_dump()
            run.warnings = [
                *list(run.warnings or []),
                {"code": "handoff_normalized", "detail": handoff_service.HANDOFF_NORMALIZED_DETAIL},
                *handoff_service.extra_warnings(recovery_codes),
            ]
            recovered = True
            agent_refs_status = "recovered"  # only the system's references: the text is not trusted
        else:
            agent_refs, agent_refs_status = handoff_service.agent_refs_of(run.produced_handoff)
        # The Runner's survey is the truth for files, commits and PR; the card's PR stands in (D3).
        refs = handoff_service.merge_refs(handoff_service.parse_system_refs(msg.handoff_system_refs), agent_refs, card.pr_url)
        handoff = await handoff_service.create_version(
            session,
            card,
            card.column,
            HandoffContent.model_validate(
                run.produced_handoff, context={"produce": produce.default_fields} if produce is not None else None
            ),
            origin=HandoffOrigin.AGENT,
            agent_run_id=run.id,
            refs=refs,
            agent_refs_status=agent_refs_status,
            agent_id=run.agent_id,
            agent_name=(run.agent_snapshot or {}).get("name"),
            agent_version=(run.agent_snapshot or {}).get("version"),
            step_index=run.step_index,
        )
        if recovered:
            await self._broadcast_runs(card.project_id, [run])
        await handoff_service.broadcast(handoff)
        return None

    async def _fail_producer(
        self, session: AsyncSession, conn: RunnerConnection, card: TaskCard, run: AgentRun, detail: str
    ) -> None:
        """A producer without a usable handoff fails its run and the card, and the job is cancelled (RF-07, D7, D17)."""
        error = detail if detail.startswith(HANDOFF_ERROR_PREFIX) else f"{HANDOFF_ERROR_PREFIX} {detail}"
        run.status = AgentRunStatus.FAILED
        run.error = error
        run.outcome, run.outcome_reason = AgentRunOutcome.ERROR, error[:500]
        # The usage of the run was recorded as a success when the step ended: it follows the status that stands now.
        await session.execute(update(UsageRecord).where(UsageRecord.agent_run_id == run.id).values(run_status="failed"))
        skipped = await self._close_runs(session, run.job_id, error)
        name = (run.agent_snapshot or {}).get("name") or "O agente"
        card.status = CardStatus.FAILED
        card.last_error = HANDOFF_INVALID_MESSAGE.format(agent=name, detail=detail.removeprefix(HANDOFF_ERROR_PREFIX).strip())
        card.current_job_id = None
        card.current_runner_id = None
        card.current_runner_protocol_version = None
        _clear_pending_execution(card)
        await session.commit()
        await self._broadcast_runs(card.project_id, [run, *skipped])
        await self.broadcast_card(card)
        await self._send_handoff_cancel(conn, card, run)

    async def _send_handoff_cancel(self, conn: RunnerConnection, card: TaskCard, run: AgentRun) -> None:
        """JOB_CANCEL of a job whose producer left no usable handoff: the runner stops waiting and the job ends."""
        conn.active_jobs.pop(run.job_id, None)
        self._draining_log_jobs[run.job_id] = (conn.runner_id, time.monotonic() + DRAINING_LOG_TTL_SECONDS)
        await self.connections.send_to_runner(
            conn,
            JobCancel(
                task_id=card.id, job_id=run.job_id, reason=HANDOFF_INVALID, error=card.last_error or run.error
            ),
        )

    async def _fail_step_context(self, conn: RunnerConnection, run_id: uuid.UUID, message: str) -> None:
        """An unexpected failure of the pipeline: the card fails and the job is cancelled, never left waiting."""
        async with db.session() as session:
            run = await session.get(AgentRun, run_id)
            card = await session.get(TaskCard, run.card_id) if run is not None and run.card_id is not None else None
            if run is None or card is None or card.status != CardStatus.RUNNING or card.current_job_id != run.job_id:
                return
            skipped = await self._close_runs(session, run.job_id, message)
            card.status = CardStatus.FAILED
            card.last_error = message
            card.current_job_id = None
            card.current_runner_id = None
            card.current_runner_protocol_version = None
            _clear_pending_execution(card)
            await session.commit()
        await self._broadcast_runs(card.project_id, skipped)
        await self.broadcast_card(card)
        await self._send_handoff_cancel(conn, card, run)

    # ---------- runner messages ----------

    async def handle_log(self, conn: RunnerConnection, msg: LogStreamMsg) -> None:
        """Relays a log chunk live and hands it to the batch writer; the receive loop never waits for a commit.

        Chunks are persisted in the order they arrive, after the live broadcast. Only the card's metadata is
        read (once per job and cached); a chunk of a job this session does not have in flight is a leftover
        from before a reconnection and is dropped (D16).
        """
        if msg.task_id is not None:
            if msg.job_id is not None and not self._accepts_logs(conn, msg.job_id):
                logger.debug("Dropping LOG_STREAM of job %s not active on runner %s", msg.job_id, conn.name)
                return
            resolved = await self._log_metadata(conn, msg)
            if resolved is None:
                return
            job_id, meta = resolved
            self._log_seq[job_id] += 1
            self._log_writer.enqueue(
                PendingLog(
                    card_id=meta.card_id,
                    job_id=job_id,
                    board_id=meta.board_id,
                    column=meta.column,
                    seq=self._log_seq[job_id],
                    stream=msg.stream,
                    chunk=msg.chunk,
                )
            )
            await self.connections.broadcast(
                meta.project_id, CardLogEvent(task_id=msg.task_id, job_id=job_id, stream=msg.stream, chunk=msg.chunk)
            )
        elif msg.epic_id is not None:
            if msg.job_id is not None and msg.job_id not in conn.active_jobs:
                logger.debug("Dropping epic LOG_STREAM of job %s not active on runner %s", msg.job_id, conn.name)
                return
            project_id = self._epic_projects.get(msg.epic_id)
            if project_id is None:
                async with db.session() as session:
                    project_id = await session.scalar(select(Epic.project_id).where(Epic.id == msg.epic_id))
                if project_id is None:
                    return
                # Cached until the job finishes or the runner is lost: no SELECT per frame (D15).
                self._epic_projects[msg.epic_id] = project_id
                if msg.job_id is not None:
                    self._epic_jobs[msg.job_id] = msg.epic_id
            if not conn.serves(project_id):
                return
            await self.connections.broadcast(
                project_id, EpicLogEvent(epic_id=msg.epic_id, stream=msg.stream, chunk=msg.chunk)
            )
        elif msg.idea_id is not None:
            if msg.job_id is not None and msg.job_id not in conn.active_jobs:
                logger.debug("Dropping LOG_STREAM of discover job %s not active on %s", msg.job_id, conn.name)
                return
            await self._relay_discover_log(conn, msg)

    def _accepts_logs(self, conn: RunnerConnection, job_id: uuid.UUID) -> bool:
        """Whether a job's LOG_STREAM belongs to this session: active now or cancelled within the drain TTL."""
        if job_id in conn.active_jobs:
            return True
        entry = self._draining_log_jobs.get(job_id)
        if entry is None:
            return False
        runner_id, expires_at = entry
        if runner_id != conn.runner_id:
            return False
        if expires_at <= time.monotonic():
            self._draining_log_jobs.pop(job_id, None)
            self._log_meta.pop(job_id, None)
            self._log_seq.pop(job_id, None)
            return False
        return True

    async def _log_metadata(
        self, conn: RunnerConnection, msg: LogStreamMsg
    ) -> tuple[uuid.UUID, _LogMeta] | None:
        """Card, board and column of the chunk's row, cached by job (D15)."""
        assert msg.task_id is not None
        if msg.job_id is not None and (cached := self._log_meta.get(msg.job_id)) is not None:
            if cached.card_id == msg.task_id and conn.serves(cached.project_id):
                return msg.job_id, cached
        async with db.session() as session:
            card = await session.get(TaskCard, msg.task_id)
            if card is None or not conn.serves(card.project_id):
                return None
            job_id = msg.job_id or card.current_job_id or uuid.uuid5(card.id, "legacy-card-log")
            # A deterministic id per card: the nil UUID used before was a single cache/sequence key shared
            # by every card whose frames carried no job id (review of PR #359).
            meta = _LogMeta(card_id=card.id, board_id=card.board_id, column=card.column, project_id=card.project_id)
        self._log_meta[job_id] = meta
        return job_id, meta

    def _forget_epic_logs(self, *, epic_id: uuid.UUID | None = None, job_id: uuid.UUID | None = None) -> None:
        """Drops the epic log cache of a job that finished or was lost (D15)."""
        if epic_id is not None:
            self._epic_projects.pop(epic_id, None)
        if job_id is not None and (cached := self._epic_jobs.pop(job_id, None)) is not None:
            self._epic_projects.pop(cached, None)

    async def handle_job_finished(self, conn: RunnerConnection, msg: JobFinished) -> None:
        # The runner's final flush precedes this event: everything the job logged is stored before the card
        # moves on and the job disappears from the runner's active set (issue #203).
        await self._flush_logs("JOB_FINISHED")
        await self._finish_card_job(conn, msg)
        # After the auto-advance (which inherits the freed slot) and the produced handoff (R22).
        await self._drain_served(conn)

    @staticmethod
    async def _outdated_fallback_error(session: AsyncSession, job_id: uuid.UUID | None) -> str | None:
        """The composed error of the job's step whose fallback a pre-v17 runner could not run (D2), if any:
        the runner's JOB_FINISHED only carries the primary's reason."""
        if job_id is None:
            return None
        runs = (
            await session.scalars(
                select(AgentRun).where(AgentRun.job_id == job_id, AgentRun.status == AgentRunStatus.FAILED)
            )
        ).all()
        return next(
            (r.error for r in runs if isinstance(r.fallback_info, dict) and r.fallback_info.get("status") == "outdated_runner"),
            None,
        )

    async def _drain_served(self, conn: RunnerConnection) -> None:
        """A slot of the machine opened: every project of its owner may take it (AD-137)."""
        await self.drain_queue(conn.owner_id)

    async def _finish_card_job(self, conn: RunnerConnection, msg: JobFinished) -> None:
        job_id = msg.job_id
        if job_id is None:
            # Older runners may omit `job_id` on JOB_FINISHED: the card's current job still identifies it.
            async with db.session() as lookup:
                current_card = await lookup.get(TaskCard, msg.task_id)
                job_id = (
                    current_card.current_job_id
                    if current_card is not None and current_card.status == CardStatus.RUNNING
                    else None
                )
        if job_id is not None:
            # The last step's handoff is saved (or its producer failed) before the card is judged (epic 04edd5a0, D18).
            await self._await_step_pipeline(job_id)
            conn.active_jobs.pop(job_id, None)
            self._log_seq.pop(job_id, None)
            self._log_meta.pop(job_id, None)
            self._draining_log_jobs.pop(job_id, None)
            await self._close_runs_of_job(job_id, msg.error or msg.status)
        async with db.session() as session:
            card = await session.get(TaskCard, msg.task_id)
            if card is None:
                return
            if msg.status == "failed" and msg.error_code == "clone_missing":
                # D6: the clone vanished between dispatch and the job's first step. The card is not failed:
                # it goes back to waiting for a clone, as a dispatch would, once the machine stops serving it.
                if card.status != CardStatus.RUNNING or (msg.job_id is not None and msg.job_id != card.current_job_id):
                    logger.info("Ignoring stale clone_missing JOB_FINISHED for card %s", card.id)
                    return
                await self._forget_served(session, conn, card.project_id)
                await self._return_card_to_clone_wait(session, card)
                return
            if not conn.serves(card.project_id):
                return
            if card.status != CardStatus.RUNNING or (msg.job_id is not None and msg.job_id != card.current_job_id):
                logger.info("Ignoring stale JOB_FINISHED for card %s", card.id)
                return
            # The machine ran a job of this repository: /runners/me shows it as the last activity (D7).
            repo = await self._card_repository(session, card)
            await runner_service.touch_last_used(session, conn.runner_id, repo.id)
            card.current_job_id = None
            card.current_runner_id = None
            card.current_runner_protocol_version = None
            card.commit_hash = msg.commit_hash or card.commit_hash
            card.last_summary = msg.summary
            if msg.pr_url:
                clean_pr_url = valid_github_pr_url(msg.pr_url)
                if clean_pr_url is not None:
                    card.pr_url = clean_pr_url
                else:
                    logger.warning(
                        "Ignoring invalid pr_url in JOB_FINISHED for card %s: %r",
                        card.id,
                        msg.pr_url[:200],
                    )
            if msg.pr_merged:
                card.pr_merged_at = utcnow()
                card.merge_conflict_at = None
                card.platform_notices = None
            if msg.status == "failed" and msg.error_code == "merge_conflict":
                await self._send_back_for_conflict(session, card, msg.error)
                return
            if msg.status == "failed":
                # Edge case: a failing agent never advances the card.
                card.status = CardStatus.FAILED
                card.last_error = (
                    await self._outdated_fallback_error(session, job_id) or msg.error or msg.summary or "Agent job failed"
                )
                _clear_pending_execution(card)
                await session.commit()
                await self.broadcast_card(card)
                return
            if msg.status == "cancelled":
                card.status = CardStatus.CANCELLED
                _clear_pending_execution(card)
                await session.commit()
                await self.broadcast_card(card)
                return

            column = await board_service.find_column(session, card.board_id, card.column)
            all_runs: list[AgentRun] = []
            if job_id is not None:
                # Filtered in Python: an unset JSON column may hold JSON null rather than SQL NULL.
                all_runs = list(
                    (
                        await session.scalars(
                            select(AgentRun)
                            .options(selectinload(AgentRun.usages), selectinload(AgentRun.consumed_handoff))
                            .where(AgentRun.job_id == job_id)
                            .order_by(AgentRun.step_index.desc())
                        )
                    ).all()
                )
            last_run = all_runs[0] if all_runs else None
            # A Play is also recognized by the card mark when no runs could be loaded (legacy JOB_FINISHED
            # without `job_id`), so it never advances or archives the card (D5).
            isolated = any(r.isolated for r in all_runs) or card.isolated_step_index is not None
            # The handoff of each producing step was saved when that step ended (epic 04edd5a0, D7).
            if isolated:
                # Play ends for review in the current column: no advance, no archive, regardless of flag.
                card.status = CardStatus.READY_FOR_REVIEW
                _clear_pending_execution(card)
                await session.commit()
                await self.broadcast_card(card)
                return

            card.status = CardStatus.SUCCESS
            _clear_pending_execution(card)
            if column is not None and column.role == ColumnRole.FINAL:
                if not column.auto_archive:
                    # The column keeps the card: it is archived by hand (issue #681).
                    await session.commit()
                    await self.broadcast_card(card)
                    return
                # Successful pipeline in the final column == deploy confirmed.
                try:
                    await self.archive_card(session, card)
                except EpicCompletionBlockedError as exc:
                    logger.warning("Epic completion blocked on final column for card %s: %s", card.id, exc.detail)
                    card.status = CardStatus.FAILED
                    card.last_error = exc.detail
                    _clear_pending_execution(card)
                    await session.commit()
                    await self.broadcast_card(card)
                return
            following = await board_service.next_column(session, card.board_id, card.column)
            # D4: with the flag off a successful job ends in `ready_for_review` in the current column;
            # only the automatic advance (and the next dispatch) is blocked.
            if card.agentic_execution and column is not None and column.auto_advance and following is not None:
                await self.move_card(session, card, following.key, inherit_slot=True)
            else:
                card.status = CardStatus.READY_FOR_REVIEW
                await session.commit()
                await self.broadcast_card(card)

    @staticmethod
    async def _resolve_run_agent_model(
        session: AsyncSession, run: AgentRun
    ) -> tuple[uuid.UUID | None, str | None]:
        """Resolves `(model_id, model_identifier)` for structured-output fallback from `run`'s agent or snapshot."""
        agent_model_id: uuid.UUID | None = None
        agent_model_identifier: str | None = None
        if run.agent_id is not None:
            agent_row = await session.get(Agent, run.agent_id)
            if agent_row is not None:
                agent_model_id = agent_row.model_id
                if agent_row.model is not None:
                    agent_model_identifier = agent_row.model.identifier
        if not agent_model_identifier:
            snap_model = (run.agent_snapshot or {}).get("model")
            if isinstance(snap_model, str) and snap_model.strip():
                agent_model_identifier = snap_model.strip()
        return agent_model_id, agent_model_identifier

    async def _send_back_for_conflict(self, session: AsyncSession, card: TaskCard, error: str | None) -> None:
        """The card's PR conflicts with its epic's feature branch: back to the last agent column before the
        final one, carrying the merge-conflict platform notice, and that column runs (R9, epic 04edd5a0, D8)."""
        epic = await session.get(Epic, card.epic_id) if card.epic_id is not None else None
        # The feature branch of the card's repository, the one its PR targets (D13).
        branch = await self._card_feature_branch(session, card, epic) or "da feature"
        label = (await self._card_repository(session, card)).label
        target = await epic_execution.merge_conflict_column(session, card)
        card.merge_conflict_at = utcnow()
        # The notice rides on the card, not on a handoff version: it reaches the agents whatever their manifest (D8).
        card.platform_notices = [epic_execution.conflict_notice(branch, label)]
        card.last_error = error or f"Conflito ao mergear na feature branch {branch} de {label}"
        if target is None:
            card.status = CardStatus.FAILED
            _clear_pending_execution(card)
            await session.commit()
            await self.broadcast_card(card)
            return
        card.status = CardStatus.IDLE
        await self.move_card(session, card, target, inherit_slot=True)

    # ---------- epic jobs (feature 029) ----------

    async def broadcast_epic(self, epic: Epic) -> None:
        await self.connections.broadcast(
            epic.project_id,
            EpicEvent(
                epic_id=epic.id,
                status=epic.status,
                archived=epic.archived_at is not None,
                product_in_review=epic.product_review_at is not None,
                job_state=epic_execution.job_state(epic),
            ),
        )

    async def dispatch_epic_job(self, session: AsyncSession, epic: Epic, *, inherit_slot: bool = False) -> None:
        """Sends the epic's queued job to a runner with a free slot; otherwise it keeps its place in the
        project's queue (FIFO with the cards, research R5) until `drain_queue` picks it."""
        project = await session.get(Project, epic.project_id)
        assert project is not None
        owner_id = epic.requested_by_id
        if owner_id is None:
            # Nobody who asked for it: the job waits as queued, never on a colleague's machine (D17).
            await session.refresh(epic)
            if epic.job_action is None or epic.job_id is not None or epic.archived_at is not None:
                return
            logger.info("Epic %s has no requester; its job waits as queued (AD-137, D17)", epic.id)
            await self.broadcast_epic(epic)
            return
        async with self._slot_lock(owner_id):
            await session.refresh(epic)
            if epic.job_action is None or epic.job_id is not None or epic.archived_at is not None:
                return
            specs: list[StepSpec] = []
            if epic.job_action == epic_execution.GENERATE_CARDS:
                try:
                    step = await epic_execution.card_generation_step(session, epic.project_id)
                except DiscoverAgentMissingError as exc:
                    # Leaves the queue as a failed preparation that "Tentar de novo" can repeat.
                    await epic_execution.fail_queued_job(session, epic, exc.detail)
                    await session.commit()
                    await self.broadcast_epic(epic)
                    return
                # Only card generation carries the fallback (D4, RF-08/RF-11): prepare and update_adrs are
                # deterministic Git/GitHub actions. The harness check below only reads the primary model.
                specs = step_specs([step], include_fallback=True)
            harnesses = required_harnesses(specs)
            if self.connections.dispatchable_runners(owner_id) and not self.connections.has_compatible_runner(
                owner_id, harnesses
            ):
                missing = self.connections.missing_harnesses(owner_id, harnesses)
                await epic_execution.fail_queued_job(session, epic, missing.error())
                await session.commit()
                await self.broadcast_epic(epic)
                return
            is_comment = epic.job_action == epic_execution.COMMENT_ADRS
            if is_comment and self.connections.has_outdated_only(
                owner_id, harnesses, min_protocol=ADR_COMMENT_PROTOCOL_VERSION
            ):
                # Only runners below v21 are online: ends now with guidance, without holding the queue (D5).
                await epic_execution.fail_queued_job(session, epic, epic_execution.RUNNER_OUTDATED_ADR_COMMENT_ERROR)
                await session.commit()
                await self.broadcast_epic(epic)
                return
            repo_ids, is_multi_repo_gen = await self._epic_target(session, epic)
            min_protocol = (
                ADR_COMMENT_PROTOCOL_VERSION
                if is_comment
                else MULTI_REPO_PROTOCOL_VERSION if is_multi_repo_gen else None
            )
            if is_multi_repo_gen and self.connections.has_outdated_only(
                owner_id, harnesses, min_protocol=MULTI_REPO_PROTOCOL_VERSION
            ):
                await epic_execution.fail_queued_job(
                    session,
                    epic,
                    "Atualize o Local Runner para a versão mais recente (protocolo v16) para gerar cards em projetos multi-repositório.",
                )
                await session.commit()
                await self.broadcast_epic(epic)
                return
            # Outside a multi-repository generation the job runs in one repository: the one being prepared (D12),
            # or the generation's (R1).
            target: uuid.UUID | list[uuid.UUID] = (
                repo_ids if is_multi_repo_gen else repo_ids[0] if repo_ids else epic.project_id
            )
            by_repo = bool(repo_ids) and not is_multi_repo_gen
            if self.connections.needs_clone(
                owner_id, target, harnesses=harnesses, min_protocol=min_protocol, repository=by_repo
            ):
                # The approver has a machine online but none with the required clone(s) (D1, D5).
                await self._wait_epic_for_clone(
                    session,
                    epic,
                    owner_id,
                    required_harnesses=harnesses,
                    repository_ids=repo_ids or None,
                    min_protocol=min_protocol,
                )
                return
            if not self.connections.has_runner_for(
                owner_id, target, any_machine=True, harnesses=harnesses, min_protocol=min_protocol, repository=by_repo
            ):
                # Nobody who asked for it has a machine online: the job waits for one (D17).
                await self.broadcast_epic(epic)
                return
            runner = None
            if epic.write_adrs is False and epic.job_action in epic_execution.PREPARE_ACTIONS:
                # ADR writing off: a runner at v21 publishes the ADR comment; older ones still prepare the epic (D3).
                runner = self.connections.pick_runner(
                    owner_id,
                    target,
                    any_machine=True,
                    harnesses=harnesses,
                    min_protocol=ADR_COMMENT_PROTOCOL_VERSION,
                    repository=by_repo,
                )
            if runner is None:
                runner = self.connections.pick_runner(
                    owner_id,
                    target,
                    any_machine=True,
                    harnesses=harnesses,
                    min_protocol=min_protocol,
                    repository=by_repo,
                )
            if runner is None or (
                not inherit_slot and await self._queue_not_empty(session, owner_id, except_epic=epic.id)
            ):
                await self.broadcast_epic(epic)
                await self.broadcast_slot_queue(epic.project_id)
                return
            job_id = uuid.uuid4()
            if epic.job_action == epic_execution.GENERATE_CARDS:
                try:
                    # Pre-v17 runners never run the fallback: its spec travels (outdated_runner), its token does not.
                    await provider_profile_service.attach_agent_env(
                        session, specs, include_fallback=runner.supports_fallback
                    )
                except ProviderProfileUnavailableError as exc:
                    await epic_execution.fail_queued_job(session, epic, exc.detail)
                    await session.commit()
                    await self.broadcast_epic(epic)
                    return
            message = await epic_execution.build_dispatch(session, epic, project, job_id, specs)
            runs = self._pending_runs(
                epic.project_id, job_id, PipelineScope.CARD_GENERATION, CARD_GENERATION_TARGET, specs, epic_id=epic.id
            )
            ignored = self._ignored_efforts(runner, specs)
            self._add_effort_ignored_warnings(runs, ignored)
            epic.job_id = job_id
            epic.job_queued_at = None
            epic.waiting_clone_at = None
            await epic_execution.mark_dispatched(
                session, epic, adr_comment_work=message.adr_comment is not None or message.adr_comment_id is not None
            )
            session.add_all(runs)
            await session.commit()
            await self._broadcast_runs(epic.project_id, runs)
            # Epic jobs have no persisted log: the warning reaches the live log only (D13).
            for _ in ignored:
                await self.connections.broadcast(
                    epic.project_id,
                    EpicLogEvent(epic_id=epic.id, stream=LogStream.SYSTEM, chunk=f"{EFFORT_IGNORED_MESSAGE}\n"),
                )
            # A preparation uses its repository's clone; the generation, the affected repositories' (D8, D14).
            used = repo_ids
            runner.active_jobs[job_id] = ActiveJob(
                JobKind.EPIC,
                project_id=epic.project_id,
                repository_ids=frozenset(used or [epic.project_id]),
            )
            if not await self.connections.send_to_runner(runner, message):
                runner.active_jobs.pop(job_id, None)
                await self._close_runs(session, job_id, "Failed to reach runner")
                epic.job_id = None
                epic.job_queued_at = utcnow()
                await epic_execution.mark_requeued(session, epic)
                await session.commit()
        await self.broadcast_epic(epic)

    @staticmethod
    async def _epic_target(session: AsyncSession, epic: Epic) -> tuple[list[uuid.UUID], bool]:
        """The repositories whose clones the epic's job needs, and whether it is a multi-repository generation:
        every affected repository for a generation that affects more than one (D8, D12); otherwise the job's
        repository, the one being prepared for a prepare/update_adrs job, or the only affected one for a
        generation, which keeps running on v14/v15 runners."""
        if not await repository_service.active_repositories(session, epic.project_id):
            return [], False
        if epic.job_action == epic_execution.GENERATE_CARDS:
            repo_ids = [link.id for link in await epic_execution.generation_repositories(session, epic)]
            if len(repo_ids) > 1:
                return repo_ids, True
        return [(await epic_execution.job_repository(session, epic)).id], False

    async def _wait_epic_for_clone(
        self,
        session: AsyncSession,
        epic: Epic,
        owner_id: uuid.UUID,
        *,
        required_harnesses: Iterable[str] = (),
        repository_ids: Iterable[uuid.UUID] | None = None,
        min_protocol: int | None = None,
    ) -> None:
        """The approver's machine online has no clone of the required repository(ies) (D1, D5)."""
        epic.waiting_clone_at = utcnow()
        await session.commit()
        await self.broadcast_epic(epic)
        request, created = await clone_service.open_for_dispatch(
            session,
            owner_id,
            epic.project_id,
            self.connections,
            required_harnesses=required_harnesses,
            repository_ids=repository_ids,
            min_protocol=min_protocol,
        )
        if request is None:
            return
        logger.info(
            "Epic %s waits for clone request %s (%s) of project %s",
            epic.id, request.id, "new" if created else request.status, epic.project_id,
        )
        if request.status == CloneStatus.AWAITING_CONFIRMATION:
            await clone_service.notify_request(owner_id, request.id, required_harnesses=required_harnesses)

    async def _return_epic_to_clone_wait(self, session: AsyncSession, epic: Epic) -> None:
        """An epic job failed with `clone_missing` before reaching the agents (D6): the job ends, the epic
        keeps its action and goes back to waiting for a clone (its place in the queue is restored)."""
        epic.job_id = None
        if epic.job_action in epic_execution.SLOT_ACTIONS:
            epic.job_queued_at = utcnow()
        await epic_execution.mark_requeued(session, epic)
        owner_id = epic.requested_by_id
        harnesses = await self._epic_required_harnesses(session, epic)
        repo_ids, multi_repo_gen = await self._epic_target(session, epic)
        target: uuid.UUID | list[uuid.UUID] = (
            repo_ids if multi_repo_gen else repo_ids[0] if repo_ids else epic.project_id
        )
        min_protocol = (
            ADR_COMMENT_PROTOCOL_VERSION
            if epic.job_action == epic_execution.COMMENT_ADRS
            else MULTI_REPO_PROTOCOL_VERSION if multi_repo_gen else None
        )
        if owner_id is not None and self.connections.needs_clone(
            owner_id,
            target,
            harnesses=harnesses,
            min_protocol=min_protocol,
            repository=bool(repo_ids) and not multi_repo_gen,
        ):
            await self._wait_epic_for_clone(
                session,
                epic,
                owner_id,
                required_harnesses=harnesses,
                repository_ids=repo_ids or None,
                min_protocol=min_protocol,
            )
            return
        await session.commit()
        await self.broadcast_epic(epic)

    async def handle_epic_finished(self, conn: RunnerConnection, msg: EpicFinished) -> None:
        """Applies the outcome of an epic job (epic_execution) and gives its slot to the queue."""
        # No barrier here: epic logs are live-only and never enter the writer (D12).
        self._forget_epic_logs(epic_id=msg.epic_id, job_id=msg.job_id)
        conn.active_jobs.pop(msg.job_id, None)
        await self._close_runs_of_job(msg.job_id, msg.error or msg.status)
        logger.info("EPIC_FINISHED %s for epic %s: %s", msg.action, msg.epic_id, msg.status)
        async with db.session() as session:
            epic = await session.get(Epic, msg.epic_id)
            if epic is None or epic.job_id != msg.job_id:
                logger.info("Ignoring stale EPIC_FINISHED for epic %s", msg.epic_id)
            elif msg.status == "failed" and msg.error_code == "clone_missing":
                # D6: the job never reached the agents because the clone is gone. Not a failure of the epic:
                # it waits for a clone again, and the owner's tabs show the confirmation.
                await self._forget_served(session, conn, epic.project_id)
                await self._return_epic_to_clone_wait(session, epic)
            elif not conn.serves(epic.project_id):
                logger.info("Ignoring stale EPIC_FINISHED for epic %s", msg.epic_id)
            else:
                # The machine ran a job of this repository: /runners/me shows it as the last activity (D7).
                repo = await epic_execution.job_repository(session, epic)
                await runner_service.touch_last_used(session, conn.runner_id, repo.id)
                if msg.status == "failed":
                    # A pre-v17 runner cannot run the fallback: the failed step's composed error (both
                    # reasons) is the epic's, not the runner's one-sided message (D4, RF-14).
                    composed = await self._outdated_fallback_error(session, msg.job_id)
                    if composed:
                        msg = msg.model_copy(update={"error": composed})
                cards = await epic_execution.on_epic_finished(session, epic, msg)
                await session.commit()
                await self.broadcast_epic(epic)
                if epic.status == EpicStatus.COMPLETED:
                    # The epic reached main: its worktree goes away (the branch stays on GitHub).
                    await self.release_worktree(epic.project_id, "epic", epic.id)
                for card in cards:
                    await session.refresh(card, ["board", "epic"])
                    await self.trigger_column(session, card)
                if epic.job_queued_at is not None:
                    # The next action (cards after the branch) takes the slot this job freed.
                    await self.dispatch_epic_job(session, epic, inherit_slot=True)
        await self._drain_served(conn)

    # ---------- discover turns (feature 019) ----------

    async def broadcast_idea(
        self, project_id: uuid.UUID, idea_id: uuid.UUID, turn_status: DiscoverTurnStatus | None = None
    ) -> None:
        """DISCOVER_UPDATED; `turn_status` is the idea's active turn, so the browser paints the wait for the
        clone from the event itself (epic 3a00a718, RF-05)."""
        await self.connections.broadcast(
            project_id, DiscoverUpdatedEvent(idea_id=idea_id, turn_status=turn_status)
        )

    async def _broadcast_idea_state(self, session: AsyncSession, idea: DiscoverIdea) -> None:
        """DISCOVER_UPDATED with the status of the idea's active turn, read after the commit."""
        await self.broadcast_idea(
            idea.project_id, idea.id, await discover_service.active_turn_status(session, idea)
        )

    @staticmethod
    def _discover_step(turn: DiscoverTurn) -> StepSpec:
        """The turn's single step, rebuilt from the snapshot it was dispatched with."""
        return StepSpec(
            step_index=0,
            agent_id=turn.agent_id or uuid.UUID(int=0),
            fallback=_fallback_spec(turn.agent_snapshot),
            **{
                k: v
                for k, v in turn.agent_snapshot.items()
                if k in StepSpec.model_fields
                and k not in ("agent_env", "fallback")
                and not (k == "harness" and v is None)
            },
        )

    async def dispatch_discover_turn(self, session: AsyncSession, idea: DiscoverIdea, turn: DiscoverTurn) -> bool:
        """Sends a committed running turn to the project's runner and broadcasts DISCOVER_UPDATED.

        The requester has a machine online but none with the project's clone: the turn waits in
        `waiting_clone` instead of failing (epic 3a00a718, D1, D2), and goes on after the clone (RF-16).

        Without a runner, or when sending fails, the turn is finished as failed (no queue, R7) and
        False is returned; the outcome is committed either way.
        """
        step = self._discover_step(turn)
        harnesses = required_harnesses([step])
        owner_id = turn.requested_by_id
        if (
            owner_id is not None
            and self.connections.dispatchable_runners(owner_id)
            and not self.connections.has_compatible_runner(owner_id, harnesses)
        ):
            missing = self.connections.missing_harnesses(owner_id, harnesses)
            await self._fail_discover_job(session, turn.job_id, missing.error(), broadcast=False)
            await self._broadcast_idea_state(session, idea)
            return False
        active_repos = await repository_service.active_repositories(session, idea.project_id)
        repo_ids = [r.id for r in active_repos]
        is_multi_repo = len(repo_ids) > 1
        idea_context = await discover_service.idea_context_text(session, idea)
        with_context = idea_context is not None
        min_protocol = discover_service.discover_min_protocol(is_multi_repo, with_context)
        if (
            owner_id is not None
            and min_protocol is not None
            and self.connections.has_outdated_only(owner_id, harnesses, min_protocol=min_protocol)
        ):
            await self._fail_discover_job(
                session, turn.job_id, discover_service.outdated_runner_message(with_context), broadcast=False
            )
            await self._broadcast_idea_state(session, idea)
            return False
        target: uuid.UUID | list[uuid.UUID] = repo_ids if is_multi_repo else idea.project_id
        if owner_id is not None and self.connections.needs_clone(
            owner_id, target, harnesses=harnesses, min_protocol=min_protocol
        ):
            await self._wait_discover_for_clone(
                session,
                idea,
                turn,
                owner_id,
                required_harnesses=harnesses,
                repository_ids=repo_ids,
                min_protocol=min_protocol,
            )
            return False
        runner = self.connections.pick_runner(
            turn.requested_by_id,
            target,
            slots=False,
            any_machine=True,
            harnesses=harnesses,
            min_protocol=min_protocol,
        )
        project = await session.get(Project, idea.project_id)
        assert project is not None
        trigger = await session.get(DiscoverMessage, turn.trigger_message_id) if turn.trigger_message_id else None
        # Active messages only: what a restart archived never reaches the agent again (D1).
        earlier = [
            m
            for m in await discover_service.list_messages(session, idea.id)
            if trigger is None or m.seq < trigger.seq
        ]
        try:
            # The turn's snapshot has no token: the profile is resolved again on every send (D4).
            # Never send fallback credentials to runners below v22 (epic 3d2a411e, D2).
            await provider_profile_service.attach_agent_env(
                session,
                [step],
                include_fallback=runner is not None and runner.supports_discover_fallback,
            )
        except ProviderProfileUnavailableError as exc:
            await self._fail_discover_job(session, turn.job_id, exc.detail, broadcast=False)
            await self._broadcast_idea_state(session, idea)
            return False
        repository = active_repos[0] if active_repos else await repository_service.first_active(session, project.id)
        round_kind = (
            await self._technical_round_kind(session, idea) if turn.kind == DiscoverTurnKind.TECH_CLOSE else None
        )
        message = DiscoverDispatch(
            project_id=project.id,
            repository_id=repository.id,
            repo_url=repository.repo_url,
            job_id=turn.job_id,
            idea_id=idea.id,
            turn_id=turn.id,
            kind=turn.kind.value,
            conversation_kind=idea.kind.value,
            context=await self._technical_context(session, idea),
            idea_context=idea_context,
            project_name=project.name,
            base_branch=repository.default_branch,
            session_id=turn.resumed_session_id,
            message=discover_service.turn_content(turn, trigger, round_kind),
            transcript=render_transcript(earlier),
            step=step,
            repositories=await repository_service.dispatch_repositories(session, project.id),
        )
        sent = False
        if runner is not None:
            runner.active_jobs[turn.job_id] = ActiveJob(
                JobKind.DISCOVER,
                project_id=project.id,
                repository_ids=frozenset(repo_ids or [project.id]),
            )
            sent = await self.connections.send_to_runner(runner, message)
            if not sent:
                runner.active_jobs.pop(turn.job_id, None)
        if not sent:
            error = "Falha ao contatar o Local Runner" if runner is not None else discover_service.NO_RUNNER
            await self._fail_discover_job(session, turn.job_id, error, broadcast=False)
        elif runner is not None and not runner.supports_effort and step.effort is not None:
            # Discover has no AgentRun: the warning goes to the live activity log only (D18).
            await self.connections.broadcast(
                project.id,
                DiscoverLogEvent(
                    idea_id=idea.id, turn_id=turn.id, chunk=f"{EFFORT_IGNORED_MESSAGE}\n"
                ),
            )
        await self._broadcast_idea_state(session, idea)
        return sent

    async def _wait_discover_for_clone(
        self,
        session: AsyncSession,
        idea: DiscoverIdea,
        turn: DiscoverTurn,
        owner_id: uuid.UUID,
        *,
        required_harnesses: Iterable[str] = (),
        repository_ids: Iterable[uuid.UUID] | None = None,
        min_protocol: int | None = None,
    ) -> None:
        """The requester's machines online lack one or more clones of the project (D1, D5)."""
        turn.status = DiscoverTurnStatus.WAITING_CLONE
        await session.commit()
        await self._broadcast_idea_state(session, idea)
        request, created = await clone_service.open_for_dispatch(
            session,
            owner_id,
            idea.project_id,
            self.connections,
            required_harnesses=required_harnesses,
            repository_ids=repository_ids,
            min_protocol=min_protocol,
        )
        if request is None:
            return
        logger.info(
            "Discover turn %s waits for clone request %s (%s) of project %s",
            turn.id, request.id, "new" if created else request.status, idea.project_id,
        )
        if request.status == CloneStatus.AWAITING_CONFIRMATION:
            await clone_service.notify_request(owner_id, request.id, required_harnesses=required_harnesses)

    async def _return_discover_to_clone_wait(
        self, session: AsyncSession, idea: DiscoverIdea, turn: DiscoverTurn
    ) -> None:
        """A turn failed with `clone_missing` before it started (D6): it goes back to `waiting_clone`, with the
        owner's request opened if none waits for it. Without a requester it fails as a dispatch would."""
        owner_id = turn.requested_by_id
        if owner_id is None:
            await discover_service.finish_turn(
                session, idea, turn, DiscoverTurnStatus.FAILED, error=discover_service.NO_RUNNER
            )
            await session.commit()
            await self._broadcast_conversation(session, idea)
            return
        harnesses = required_harnesses([self._discover_step(turn)])
        # A multi-repository turn waits for the batch of every active repository again (D4, D5), not only
        # for the first one.
        repo_ids = [r.id for r in await repository_service.active_repositories(session, idea.project_id)]
        multi = len(repo_ids) > 1
        min_protocol = discover_service.discover_min_protocol(multi, await discover_service.has_idea_context(session, idea))
        await self._wait_discover_for_clone(
            session,
            idea,
            turn,
            owner_id,
            required_harnesses=harnesses,
            repository_ids=repo_ids if multi else None,
            min_protocol=min_protocol,
        )

    async def _technical_round_kind(self, session: AsyncSession, idea: DiscoverIdea) -> TechRoundKind | None:
        """The kind of the technical conversation's open round, if any."""
        if idea.kind != IdeaKind.TECHNICAL or idea.epic_id is None:
            return None
        from app.services import epic_technical  # deferred: it imports the discover service

        round_ = await epic_technical.open_round(session, idea.epic_id)
        return round_.kind if round_ is not None else None

    async def _technical_context(self, session: AsyncSession, idea: DiscoverIdea) -> dict[str, Any]:
        """The PRD and decisions a technical turn works on (feature 029); empty for product ideas."""
        if idea.kind != IdeaKind.TECHNICAL:
            return {}
        from app.services import epic_technical  # deferred: it imports the discover service

        return await epic_technical.turn_context(session, idea)

    async def _broadcast_conversation(self, session: AsyncSession, idea: DiscoverIdea) -> None:
        """DISCOVER_UPDATED, and EPIC_UPDATED when a technical turn may have changed its epic."""
        await self._broadcast_idea_state(session, idea)
        epic = await session.get(Epic, idea.epic_id) if idea.kind == IdeaKind.TECHNICAL and idea.epic_id else None
        if epic is not None:
            await session.refresh(epic)
            await self.connections.broadcast(
                idea.project_id,
                EpicEvent(
                    epic_id=epic.id,
                    status=epic.status,
                    archived=epic.archived_at is not None,
                    product_in_review=epic.product_review_at is not None,
                    job_state=epic_execution.job_state(epic),
                ),
            )

    async def cancel_discover_job(self, project_id: uuid.UUID, job_id: uuid.UUID) -> None:
        """Asks the runner running `job_id` to stop it (JOB_CANCEL without a card). The turn itself is
        finished by the caller: a late DISCOVER_FINISHED is then ignored as stale (R14)."""
        self._discover_logs.pop(job_id, None)
        runner = self.connections.find_job(job_id)
        if runner is not None:
            runner.active_jobs.pop(job_id, None)
            self._log_meta.pop(job_id, None)
            await self.connections.send_to_runner(runner, JobCancel(task_id=None, job_id=job_id))

    async def _fail_discover_job(
        self, session: AsyncSession, job_id: uuid.UUID, error: str, *, broadcast: bool = True
    ) -> None:
        """Fails the running turn of `job_id`, if any, and commits."""
        self._discover_logs.pop(job_id, None)
        turn = await session.scalar(select(DiscoverTurn).where(DiscoverTurn.job_id == job_id))
        if turn is None:
            return
        idea = await discover_service.lock_idea(session, turn.idea_id)
        await session.refresh(turn)
        if turn.status != DiscoverTurnStatus.RUNNING:
            return
        await discover_service.finish_turn(session, idea, turn, DiscoverTurnStatus.FAILED, error=error)
        await session.commit()
        if broadcast:
            await self._broadcast_conversation(session, idea)

    async def handle_discover_finished(self, conn: RunnerConnection, msg: DiscoverFinished) -> None:
        # No barrier here: discover activity is live-only and never enters the writer (D12).
        self._discover_logs.pop(msg.job_id, None)
        conn.active_jobs.pop(msg.job_id, None)
        async with db.session() as session:
            turn = await session.scalar(select(DiscoverTurn).where(DiscoverTurn.job_id == msg.job_id))
            if turn is None or turn.id != msg.turn_id or turn.idea_id != msg.idea_id:
                logger.info("Ignoring DISCOVER_FINISHED of unknown job %s", msg.job_id)
                return
            idea = await discover_service.lock_idea(session, turn.idea_id)
            await session.refresh(turn)
            if turn.status != DiscoverTurnStatus.RUNNING:
                logger.info("Ignoring stale DISCOVER_FINISHED for idea %s", idea.id)
                return
            if msg.status == "failed" and msg.error_code == "clone_missing":
                # D6: the turn never reached the agent because the clone is gone. It waits for a clone again
                # and stays the idea's active turn, exactly as a dispatch without a clone would.
                await self._forget_served(session, conn, idea.project_id)
                await self._return_discover_to_clone_wait(session, idea, turn)
                return
            if not conn.serves(idea.project_id):
                return
            # The machine ran a turn of this repository: /runners/me shows it as the last activity (D7).
            repo = await repository_service.first_active(session, idea.project_id)
            await runner_service.touch_last_used(session, conn.runner_id, repo.id)
            status = {
                "success": DiscoverTurnStatus.SUCCEEDED,
                "failed": DiscoverTurnStatus.FAILED,
                "cancelled": DiscoverTurnStatus.CANCELLED,
            }[msg.status]
            error = msg.error
            if msg.fallback is not None:
                logs, truncated = _primary_logs(msg)
                # Deferred column: written here, never loaded in turn listings (D5).
                turn.fallback_primary_logs = logs
                turn.fallback_info, error = _runner_unaware_of_fallback_harness(
                    conn,
                    _turn_fallback_info(turn, msg, logs_available=logs is not None, logs_truncated=truncated),
                    error,
                )
            elif (outdated := _outdated_runner_turn_fallback(conn, turn, msg)) is not None:
                # A runner below v22 cannot run the fallback: the turn fails with both reasons (D2, RF-11).
                turn.fallback_info = outdated
                error = fallback_errors.compose_failure(
                    msg.error, fallback_errors.fallback_label(outdated), outdated["error"]
                )
            await discover_service.finish_turn(
                session,
                idea,
                turn,
                status,
                output=msg.output,
                error=error,
                session_id=msg.session_id,
                session_reset=msg.session_reset,
            )
            # The turn's final status, not `msg.status`: `finish_turn` may have failed a reported success (#467).
            await _record_turn_usage(session, idea, turn, msg)
            await session.commit()
            await self._broadcast_conversation(session, idea)

    async def _relay_discover_log(self, conn: RunnerConnection, msg: LogStreamMsg) -> None:
        """Turn activity goes to browsers only (DISCOVER_LOG); it is not stored."""
        assert msg.idea_id is not None
        cached = self._discover_logs.get(msg.job_id) if msg.job_id is not None else None
        if cached is not None and cached.idea_id == msg.idea_id:
            # Two SELECTs on the first frame, none afterwards (D16).
            if not conn.serves(cached.project_id):
                return
            await self.connections.broadcast(
                cached.project_id, DiscoverLogEvent(idea_id=msg.idea_id, turn_id=cached.turn_id, chunk=msg.chunk)
            )
            return
        async with db.session() as session:
            idea = await session.get(DiscoverIdea, msg.idea_id)
            if idea is None or not conn.serves(idea.project_id):
                return
            project_id = idea.project_id
            turn_id = idea.active_turn_id
            if msg.job_id is not None:
                turn_id = await session.scalar(
                    select(DiscoverTurn.id).where(DiscoverTurn.job_id == msg.job_id, DiscoverTurn.idea_id == idea.id)
                )
        if msg.job_id is not None:
            self._discover_logs[msg.job_id] = _DiscoverLogMeta(
                idea_id=msg.idea_id, project_id=project_id, turn_id=turn_id
            )
        await self.connections.broadcast(
            project_id, DiscoverLogEvent(idea_id=msg.idea_id, turn_id=turn_id, chunk=msg.chunk)
        )


async def get_card(session: AsyncSession, card_id: uuid.UUID) -> TaskCard:
    card = await session.get(TaskCard, card_id)
    if card is None:
        raise NotFoundError("Card not found")
    return card


orchestrator = Orchestrator(manager)
