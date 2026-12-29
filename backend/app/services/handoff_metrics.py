"""Handoff metrics per column and period: the baseline and re-measurement of epic 3d19367b (D9, D10).

Definitions (one rule for both measurements, derived from `agent_runs`):
- execution: a job with `scope = column` that finished, without Play (`isolated`), cancelled or still open runs;
  it belongs to the period of its first run;
- failure: an execution with a `failed` run whose `outcome` is not `error` (NULL included), or whose error is an
  unrecoverable handoff ("Invalid handoff:"); a verdict of error is a review result, not a failure;
- rework: executions that are a "Tentar novamente" (`retry_of_run_id`) plus those in a column earlier in the
  board than the card's previous execution (a card sent back), counted once.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from math import ceil
from statistics import median
from typing import Any, Final

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AgentRun, AgentRunContext, AgentRunStatus, BoardColumn, CardHandoff, PipelineScope
from app.models.enums import AgentRunOutcome
from app.schemas.handoff import HANDOFF_EXTRA_TRUNCATED
from app.schemas.usage import (
    HandoffAgentVersions,
    HandoffChars,
    HandoffColumnMetrics,
    HandoffConsumedVersion,
    HandoffDiscardReason,
    HandoffMetricsRead,
    HandoffStepAgent,
    HandoffStepMetrics,
    UsageRange,
)
from app.services import context_composer as composer
from app.services import usage
from app.services.local_days import local_day_range

INVALID_HANDOFF_PREFIX: Final = "Invalid handoff:"
DISCARDED_CODE: Final = "handoff_refs_discarded"
RETRIED_CODE: Final = "handoff_retried"
NORMALIZED_CODE: Final = "handoff_normalized"
UNKNOWN_REASON: Final = "unknown"
ColumnId = tuple[uuid.UUID | None, str]
StepId = tuple[uuid.UUID | None, str, int]


@dataclass
class _Job:
    card_id: uuid.UUID
    board_id: uuid.UUID | None
    column: str
    started: datetime
    runs: list[Any] = field(default_factory=list)

    @property
    def counted(self) -> bool:
        """Finished, not a Play and not cancelled: the executions of D10."""
        return not any(
            r.isolated or r.status in (AgentRunStatus.CANCELLED, AgentRunStatus.PENDING, AgentRunStatus.RUNNING)
            for r in self.runs
        )

    @property
    def failed(self) -> bool:
        return any(
            r.status == AgentRunStatus.FAILED
            and (r.outcome != AgentRunOutcome.ERROR or (r.error or "").startswith(INVALID_HANDOFF_PREFIX))
            for r in self.runs
        )

    @property
    def retry(self) -> bool:
        return any(r.retry_of_run_id is not None for r in self.runs)


@dataclass
class _Column:
    jobs: list[_Job] = field(default_factory=list)
    rework_jobs: set[int] = field(default_factory=set)
    versions: list[Any] = field(default_factory=list)


def percentile_nearest_rank(values: list[int], pct: int) -> int:
    ordered = sorted(values)
    return ordered[max(ceil(pct / 100 * len(ordered)) - 1, 0)]


def _pct(part: int, total: int) -> float | None:
    return None if total == 0 else round(part * 100 / total, 2)


async def handoff_metrics(
    session: AsyncSession,
    *,
    date_from: date,
    date_to: date,
    tz_name: str,
    project_id: uuid.UUID | None = None,
    board_id: uuid.UUID | None = None,
) -> HandoffMetricsRead:
    tz, _, _ = usage.parse_query(date_from, date_to, tz_name, None)
    start, end = local_day_range(date_from, date_to, tz)

    run_columns = (
        AgentRun.job_id, AgentRun.card_id, AgentRun.board_id, AgentRun.target, AgentRun.step_index, AgentRun.created_at,
        AgentRun.status, AgentRun.outcome, AgentRun.error, AgentRun.isolated, AgentRun.retry_of_run_id,
        AgentRun.warnings, AgentRun.consumed_handoff_chars, AgentRun.agent_id, AgentRun.agent_snapshot,
        AgentRunContext.id.label("context_id"),
        AgentRunContext.chars.label("context_chars"),
        AgentRunContext.sources.label("context_sources"),
        AgentRunContext.warnings.label("context_warnings"),
    )

    def scoped(stmt: Any) -> Any:
        stmt = stmt.where(AgentRun.scope == PipelineScope.COLUMN, AgentRun.card_id.is_not(None))
        if project_id is not None:
            stmt = stmt.where(AgentRun.project_id == project_id)
        if board_id is not None:
            stmt = stmt.where(AgentRun.board_id == board_id)
        return stmt

    # Cards with a run in the period, as a subquery (never a materialized IN list, which hits the bound-parameter limit).
    in_range = scoped(select(AgentRun.card_id).where(AgentRun.created_at >= start, AgentRun.created_at < end))
    # The card's whole history, so a return to an earlier column is seen against the execution before the period.
    rows = (
        await session.execute(
            scoped(
                select(*run_columns)
                .outerjoin(AgentRunContext, AgentRunContext.agent_run_id == AgentRun.id)
                .where(AgentRun.card_id.in_(in_range.scalar_subquery()))
            )
            .order_by(AgentRun.created_at, AgentRun.step_index)
        )
    ).all()
    jobs: dict[uuid.UUID, _Job] = {}
    for row in rows:
        started = row.created_at if row.created_at.tzinfo else row.created_at.replace(tzinfo=UTC)  # SQLite drops the zone
        job = jobs.setdefault(row.job_id, _Job(row.card_id, row.board_id, row.target, started))
        job.runs.append(row)

    positions: dict[ColumnId, int] = {}
    names: dict[ColumnId, str] = {}
    board_ids = {j.board_id for j in jobs.values() if j.board_id is not None}
    if board_ids:
        for col in (await session.scalars(select(BoardColumn).where(BoardColumn.board_id.in_(board_ids)))).all():
            positions[(col.board_id, col.key)] = col.position
            names[(col.board_id, col.key)] = col.name

    columns: dict[ColumnId, _Column] = defaultdict(_Column)
    step_jobs: dict[StepId, list[tuple[_Job, Any]]] = defaultdict(list)
    step_rework: dict[StepId, set[int]] = defaultdict(set)
    previous: dict[tuple[uuid.UUID, uuid.UUID | None], _Job] = {}
    for job in sorted((j for j in jobs.values() if j.counted), key=lambda j: j.started):
        key = (job.board_id, job.column)
        prev = previous.get((job.card_id, job.board_id))
        previous[(job.card_id, job.board_id)] = job
        if not start <= job.started < end:
            continue
        bucket = columns[key]
        bucket.jobs.append(job)
        went_back = (
            prev is not None
            and (job.board_id, job.column) in positions
            and (job.board_id, prev.column) in positions
            and positions[key] < positions[(job.board_id, prev.column)]
        )
        is_rework = job.retry or went_back
        if is_rework:
            bucket.rework_jobs.add(id(job))
        for run in job.runs:
            step_key: StepId = (job.board_id, job.column, int(run.step_index))
            step_jobs[step_key].append((job, run))
            if is_rework:
                step_rework[step_key].add(id(job))

    handoffs = select(CardHandoff, AgentRun.agent_id, AgentRun.agent_snapshot).outerjoin(
        AgentRun, AgentRun.id == CardHandoff.agent_run_id
    ).where(CardHandoff.created_at >= start, CardHandoff.created_at < end)
    if project_id is not None:
        handoffs = handoffs.where(CardHandoff.project_id == project_id)
    if board_id is not None:
        handoffs = handoffs.where(CardHandoff.board_id == board_id)
    for handoff, agent_id, snapshot in (await session.execute(handoffs)).all():
        columns[(handoff.board_id, handoff.column_key)].versions.append((handoff, agent_id, snapshot))

    result = [_column_metrics(key, bucket, names) for key, bucket in columns.items()]
    result.sort(key=lambda c: (positions.get((c.board_id, c.column_key), 10**9), c.column_key, str(c.board_id)))

    steps = [_step_metrics(key, entries, step_rework.get(key, set()), names) for key, entries in step_jobs.items()]
    steps.sort(
        key=lambda s: (positions.get((s.board_id, s.column_key), 10**9), s.column_key, s.step_index, str(s.board_id))
    )
    return HandoffMetricsRead(
        range=UsageRange(from_=date_from, to=date_to, tz=tz_name, granularity=usage.granularity_of(date_from, date_to)),
        columns=result,
        steps=steps,
    )


def _chars_summary(values: list[int]) -> HandoffChars:
    return HandoffChars(
        samples=len(values),
        median=median(values) if values else None,
        p90=percentile_nearest_rank(values, 90) if values else None,
        max=max(values) if values else None,
    )


def _run_signal_counts(runs: list[Any]) -> tuple[dict[str, int], int, int, int, int, int, list[int], list[int]]:
    discards: dict[str, int] = defaultdict(int)
    retries = unrecoverable = missing_input = extras_truncated = recoveries = 0
    pre_chars: list[int] = []
    post_chars: list[int] = []
    for run in runs:
        for warning in run.warnings or []:
            code = warning.get("code") if isinstance(warning, dict) else None
            if code == DISCARDED_CODE:
                discards[str(warning.get("reason") or UNKNOWN_REASON)] += 1
            elif code == RETRIED_CODE:
                retries += 1
            elif code == HANDOFF_EXTRA_TRUNCATED:
                extras_truncated += 1
            elif code == NORMALIZED_CODE:
                recoveries += 1
        for warning in run.context_warnings or []:
            code = warning.get("code") if isinstance(warning, dict) else None
            if code == composer.SECTION_MISSING:
                missing_input += 1
            elif code == composer.CONTEXT_TRUNCATED:
                extras_truncated += 1
        if (run.error or "").startswith(INVALID_HANDOFF_PREFIX):
            unrecoverable += 1
        if run.context_id is not None:
            if run.context_chars is not None:
                post_chars.append(int(run.context_chars))
        elif run.consumed_handoff_chars is not None:
            pre_chars.append(int(run.consumed_handoff_chars))
    return discards, retries, unrecoverable, missing_input, extras_truncated, recoveries, pre_chars, post_chars


def _step_metrics(
    key: StepId, entries: list[tuple[_Job, Any]], rework_ids: set[int], names: dict[ColumnId, str]
) -> HandoffStepMetrics:
    board, column_key, step_index = key
    unique_jobs = {id(job): job for job, _ in entries}
    executions = len(unique_jobs)
    runs = [run for _, run in entries]
    failed_jobs = {
        id(job)
        for job, run in entries
        if run.status == AgentRunStatus.FAILED
        and (run.outcome != AgentRunOutcome.ERROR or (run.error or "").startswith(INVALID_HANDOFF_PREFIX))
    }
    failures = len(failed_jobs)
    rework = len(rework_ids)
    cards = len({job.card_id for job in unique_jobs.values()})
    _, _, unrecoverable, missing_input, extras_truncated, recoveries, pre_chars, post_chars = _run_signal_counts(runs)

    by_agent: dict[tuple[uuid.UUID | None, str | None, int | None], HandoffStepAgent] = {}
    consumed_by_id: dict[str, HandoffConsumedVersion] = {}
    for run in runs:
        snap = run.agent_snapshot or {}
        agent_name = snap.get("name")
        raw_version = snap.get("version")
        agent_version = raw_version if isinstance(raw_version, int) else None
        agent_key = (run.agent_id, agent_name, agent_version)
        entry = by_agent.setdefault(
            agent_key,
            HandoffStepAgent(agent_id=run.agent_id, agent_name=agent_name, agent_version=agent_version, runs=0),
        )
        entry.runs += 1
        for source in run.context_sources or []:
            if not isinstance(source, dict) or not source.get("handoff_id"):
                continue
            hid = str(source["handoff_id"])
            src_version = source.get("agent_version")
            src_seq = source.get("seq")
            consumed = consumed_by_id.setdefault(
                hid,
                HandoffConsumedVersion(
                    handoff_id=hid,
                    agent_name=source.get("agent_name"),
                    agent_version=src_version if isinstance(src_version, int) else None,
                    seq=src_seq if isinstance(src_seq, int) else None,
                    column_key=source.get("column_key"),
                    count=0,
                ),
            )
            consumed.count += 1

    return HandoffStepMetrics(
        board_id=board,
        column_key=column_key,
        column_name=names.get((board, column_key), column_key),
        step_index=step_index,
        executions=executions,
        failures=failures,
        failures_per_100=None if executions == 0 else round(failures * 100 / executions, 2),
        rework=rework,
        rework_per_card=None if cards == 0 else round(rework / cards, 2),
        agents=sorted(by_agent.values(), key=lambda a: (-a.runs, a.agent_name or "", str(a.agent_id or ""))),
        consumed_versions=sorted(consumed_by_id.values(), key=lambda v: (-v.count, v.seq or 0, v.handoff_id)),
        pre_rollout_chars=_chars_summary(pre_chars),
        post_rollout_chars=_chars_summary(post_chars),
        missing_input_warnings=missing_input,
        extras_truncated=extras_truncated,
        handoff_invalid=unrecoverable,
        handoff_recoveries=recoveries,
    )


def _column_metrics(key: ColumnId, bucket: _Column, names: dict[ColumnId, str]) -> HandoffColumnMetrics:
    board, column_key = key
    executions = len(bucket.jobs)
    failures = sum(1 for j in bucket.jobs if j.failed)
    rework = len(bucket.rework_jobs)
    cards = len({j.card_id for j in bucket.jobs})
    runs = [r for j in bucket.jobs for r in j.runs]

    discards, retries, unrecoverable, missing_input, extras_truncated, recoveries, pre_chars, post_chars = (
        _run_signal_counts(runs)
    )
    chars = [r.consumed_handoff_chars for r in runs if r.consumed_handoff_chars is not None]

    by_agent: dict[uuid.UUID | None, HandoffAgentVersions] = {}
    accepted = files_read = 0
    for handoff, agent_id, snapshot in bucket.versions:
        entry = by_agent.setdefault(
            agent_id, HandoffAgentVersions(agent_id=agent_id, agent_name=(snapshot or {}).get("name"), versions=0)
        )
        entry.versions += 1
        accepted += handoff.agent_refs_status == "accepted"
        files_read += any(f.get("access") == "read" for f in (handoff.refs or {}).get("files", []))
    versions = len(bucket.versions)

    return HandoffColumnMetrics(
        board_id=board,
        column_key=column_key,
        column_name=names.get(key, column_key),
        executions=executions,
        failures=failures,
        failures_per_100=None if executions == 0 else round(failures * 100 / executions, 2),
        rework=rework,
        rework_per_card=None if cards == 0 else round(rework / cards, 2),
        versions=versions,
        versions_by_agent=sorted(by_agent.values(), key=lambda a: -a.versions),
        accepted_pct=_pct(accepted, versions),
        files_read_pct=_pct(files_read, versions),
        discards_by_reason=[HandoffDiscardReason(reason=r, count=n) for r, n in sorted(discards.items())],
        retries=retries,
        unrecoverable=unrecoverable,
        consumed_chars=_chars_summary(chars),
        pre_rollout_chars=_chars_summary(pre_chars),
        post_rollout_chars=_chars_summary(post_chars),
        missing_input_warnings=missing_input,
        extras_truncated=extras_truncated,
        handoff_invalid=unrecoverable,
        handoff_recoveries=recoveries,
    )
