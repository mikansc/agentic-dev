"""Candidates for token savings: the project's calls grouped by stage + agent, with metrics (registro de chamadas, D8).

Everything is aggregated in SQL over the per-call counters, so a year of calls is never loaded into memory.
Calls without a cost are measured in tokens only: their cost is never estimated.
"""

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, Select, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import UsageRecord, UsageSource, UsageState
from app.schemas.usage import AgentCallGroupList, AgentCallGroupRead, CandidateSignal, OriginTotals, SignatureCount, TokenTotals
from app.schemas.ws_messages import MAX_RUN_STEPS
from app.services import candidate_signals as limits
from app.services import triage as triage_service
from app.services.errors import ValidationFailed
from app.services.local_days import load_timezone, local_day_range
from app.services.usage import ORIGIN_SIDES, TOKEN_FIELDS, origin_since, origin_totals, parse_query

GroupKey = tuple[str | None, str | None, uuid.UUID | None, str | None]

INPUT_SIDE = UsageRecord.input_tokens + UsageRecord.cache_read_tokens + UsageRecord.cache_write_tokens
ALL_TOKENS = INPUT_SIDE + UsageRecord.output_tokens
# The agent is told apart by its id, or by its name once it was deleted.
DELETED_NAME = case((UsageRecord.agent_id.is_(None), UsageRecord.agent_name)).label("deleted_name")
GROUP_COLUMNS = (UsageRecord.stage_kind, UsageRecord.stage_key, UsageRecord.agent_id, DELETED_NAME)


def _period(date_from: date | None, date_to: date | None, tz_name: str) -> list[ColumnElement[bool]]:
    """The conditions of the optional period: whole local days, like the call list."""
    if date_from is None and date_to is None:
        if load_timezone(tz_name) is None:
            raise ValidationFailed(
                "Invalid usage query", errors=[{"loc": ["query", "tz"], "msg": "Unknown time zone"}]
            )
        return []
    if date_from is None or date_to is None:
        raise ValidationFailed(
            "Invalid usage query", errors=[{"loc": ["query", "from" if date_from is None else "to"], "msg": "`from` and `to` go together"}]
        )
    tz, _, _ = parse_query(date_from, date_to, tz_name, None)
    start, end = local_day_range(date_from, date_to, tz)
    return [UsageRecord.occurred_at >= start, UsageRecord.occurred_at < end]


def _signal_aggregates() -> list[Any]:
    """The inputs of the signals. Calls without usage (`none`) are out of every one of them, numerator and denominator (CA-10)."""
    live = UsageRecord.state != UsageState.NONE
    detailed = live & UsageRecord.steps_reported.is_(True) & (UsageRecord.steps_count > 0)
    predictable = (
        live
        & UsageRecord.output_kind.in_(limits.PREDICTABLE_OUTPUT_KINDS)
        & (INPUT_SIDE > 0)
        & (UsageRecord.output_tokens <= limits.PREDICTABLE_MAX_OUTPUT_RATIO * INPUT_SIDE)
    )
    wasted = live & (UsageRecord.run_status.in_(limits.WASTE_STATUSES) | UsageRecord.retry_of_run_id.is_not(None))
    return [
        func.count().filter(live).label("live_calls"),
        func.sum(UsageRecord.steps_count).filter(detailed).label("steps"),
        func.sum(UsageRecord.mechanical_steps).filter(detailed).label("mechanical_steps"),
        func.count().filter(live & UsageRecord.tool_signature.is_not(None)).label("signature_calls"),
        func.count().filter(predictable).label("predictable_calls"),
        func.sum(INPUT_SIDE).filter(detailed).label("step_input_tokens"),
        func.sum(UsageRecord.cache_read_tokens).filter(detailed).label("step_cache_read_tokens"),
        func.sum(ALL_TOKENS).filter(live).label("live_tokens"),
        func.sum(ALL_TOKENS).filter(wasted).label("wasted_tokens"),
    ]


def _origin_aggregates() -> list[Any]:
    """The per-origin sums of a group, over `usage_records` columns only (RNF-05).

    Platform calls and calls without usage data are in no bucket. A reported call counts through its per-origin
    counters; every other call counts through its own totals, as the unidentified bucket (D5, D15)."""
    eligible = (UsageRecord.source != UsageSource.BACKEND) & (UsageRecord.state != UsageState.NONE)
    reported = eligible & UsageRecord.origin_reported.is_(True)
    unidentified = eligible & UsageRecord.origin_reported.is_(False)
    columns: list[Any] = [
        func.count().filter(eligible).label("origin_eligible"),
        func.count().filter(reported).label("origin_reported_calls"),
        func.count().filter(unidentified).label("origin_unidentified_calls"),
        func.count().filter(eligible & (UsageRecord.steps_count >= MAX_RUN_STEPS)).label("origin_partial_calls"),
    ]
    for side in ORIGIN_SIDES:
        for name in TOKEN_FIELDS:
            columns.append(func.sum(getattr(UsageRecord, f"{side}_{name}")).filter(reported).label(f"{side}_{name}"))
    for name in TOKEN_FIELDS:
        columns.append(func.sum(getattr(UsageRecord, name)).filter(unidentified).label(f"unidentified_{name}"))
    return columns


def _origin_split(row: Any) -> OriginTotals | None:
    def sums(prefix: str) -> list[int]:
        return [int(getattr(row, f"{prefix}{name}") or 0) for name in TOKEN_FIELDS]

    return origin_totals(
        eligible=row.origin_eligible,
        reported=row.origin_reported_calls,
        main=sums("main_"),
        subagent=sums("subagent_"),
        unidentified=sums("unidentified_"),
        unidentified_calls=row.origin_unidentified_calls,
        partial_calls=row.origin_partial_calls,
    )


def _ratio(part: Any, whole: Any) -> float | None:
    return int(part or 0) / int(whole) if whole else None


def _signals(row: Any, signatures: list[SignatureCount]) -> list[CandidateSignal]:
    """The five signals of a group; each is on when its value passes its limit and the group has enough calls."""
    steps = int(row.steps or 0)
    top_signature = signatures[0].calls if signatures else 0
    values: dict[str, tuple[float | None, bool]] = {}

    mechanical = _ratio(row.mechanical_steps, row.steps)
    values["mechanical"] = (mechanical, mechanical is not None and steps >= limits.MECHANICAL_MIN_STEPS and mechanical >= limits.MECHANICAL_MIN_RATIO)
    repeated = _ratio(top_signature, row.signature_calls)
    values["repeated"] = (
        repeated,
        repeated is not None and row.signature_calls >= limits.MIN_CALLS and repeated >= limits.REPEATED_MIN_RATIO,
    )
    predictable = _ratio(row.predictable_calls, row.live_calls)
    values["predictable_output"] = (predictable, predictable is not None and predictable >= limits.PREDICTABLE_MIN_CALL_RATIO)
    tokens_per_step = _ratio(row.step_input_tokens, row.steps)
    cache_read = _ratio(row.step_cache_read_tokens, row.step_input_tokens)
    values["inflated_context"] = (
        tokens_per_step,
        tokens_per_step is not None
        and tokens_per_step >= limits.INFLATED_MIN_TOKENS_PER_STEP
        and cache_read is not None
        and cache_read <= limits.INFLATED_MAX_CACHE_READ_RATIO,
    )
    waste = _ratio(row.wasted_tokens, row.live_tokens)
    values["waste"] = (waste, waste is not None and int(row.wasted_tokens or 0) > 0 and waste >= limits.WASTE_MIN_RATIO)

    enough = row.live_calls >= limits.MIN_CALLS
    return [
        CandidateSignal(
            key=spec.key, label=spec.label, active=enough and values[spec.key][1], value=values[spec.key][0],
            threshold=spec.threshold, lever=spec.lever,
        )
        for spec in limits.SIGNALS
    ]


def _metrics_query(conditions: list[ColumnElement[bool]]) -> Select[Any]:
    return (
        select(
            *GROUP_COLUMNS,
            func.max(UsageRecord.stage_label).label("stage_label"),
            func.max(UsageRecord.agent_name).label("agent_name"),
            func.count().label("calls"),
            func.count(UsageRecord.cost_usd).label("calls_with_cost"),
            func.sum(UsageRecord.cost_usd).label("cost"),
            func.sum(UsageRecord.input_tokens).label("input"),
            func.sum(UsageRecord.output_tokens).label("output"),
            func.sum(UsageRecord.cache_read_tokens).label("cache_read"),
            func.sum(UsageRecord.cache_write_tokens).label("cache_write"),
            *_signal_aggregates(),
            *_origin_aggregates(),
        )
        .where(*conditions)
        .group_by(*GROUP_COLUMNS)
    )


async def _top_signatures(session: AsyncSession, conditions: list[ColumnElement[bool]]) -> dict[GroupKey, list[SignatureCount]]:
    """The most common tool signatures of each group (CA-08); calls without usage are left out."""
    calls = func.count()
    ranked = (
        select(
            *GROUP_COLUMNS,
            UsageRecord.tool_signature.label("signature"),
            calls.label("n"),
            func.row_number().over(partition_by=GROUP_COLUMNS, order_by=(calls.desc(), UsageRecord.tool_signature)).label("rank"),
        )
        .where(*conditions, UsageRecord.state != UsageState.NONE, UsageRecord.tool_signature.is_not(None))
        .group_by(*GROUP_COLUMNS, UsageRecord.tool_signature)
        .subquery()
    )
    rows = await session.execute(select(ranked).where(ranked.c.rank <= limits.TOP_SIGNATURES).order_by(ranked.c.rank))
    result: dict[GroupKey, list[SignatureCount]] = {}
    for stage_kind, stage_key, agent_id, deleted_name, signature, n, _rank in rows:
        result.setdefault((stage_kind, stage_key, agent_id, deleted_name), []).append(
            SignatureCount(tool_signature=signature, calls=n)
        )
    return result


async def _latest_versions(session: AsyncSession, project_id: uuid.UUID) -> dict[GroupKey, int | None]:
    """The agent version of each group's most recent call, whatever the period (D9)."""
    ranked = (
        select(
            *GROUP_COLUMNS,
            UsageRecord.agent_version.label("version"),
            func.row_number().over(partition_by=GROUP_COLUMNS, order_by=UsageRecord.occurred_at.desc()).label("rank"),
        )
        .where(UsageRecord.project_id == project_id)
        .subquery()
    )
    rows = await session.execute(select(ranked).where(ranked.c.rank == 1))
    return {(kind, key, agent_id, name): version for kind, key, agent_id, name, version, _rank in rows}


def _money(value: Decimal | None) -> float | None:
    return None if value is None else float(value)


def _group(row: Any, signatures: list[SignatureCount]) -> AgentCallGroupRead:
    tokens = [int(row.input or 0), int(row.output or 0), int(row.cache_read or 0), int(row.cache_write or 0)]
    with_cost = row.calls_with_cost
    cost = Decimal(row.cost) if row.cost is not None else None
    return AgentCallGroupRead(
        stage_kind=row.stage_kind,
        stage_key=row.stage_key,
        stage_label=row.stage_label,
        agent_id=row.agent_id,
        agent_name=row.agent_name,
        deleted=row.agent_id is None,
        calls=row.calls,
        cost_usd=_money(cost),
        avg_cost_usd=_money(cost / with_cost) if cost is not None and with_cost else None,
        calls_without_cost=row.calls - with_cost,
        tokens=TokenTotals(input=tokens[0], output=tokens[1], cache_read=tokens[2], cache_write=tokens[3], total=sum(tokens)),
        top_signatures=signatures,
        wasted_tokens=int(row.wasted_tokens or 0),
        signals=_signals(row, signatures),
        origin_split=_origin_split(row),
    )


async def list_groups(
    session: AsyncSession,
    project_id: uuid.UUID,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    tz_name: str = "UTC",
) -> AgentCallGroupList:
    """The project's calls grouped by stage + agent, the groups that cost the most first (RF-14)."""
    conditions = [UsageRecord.project_id == project_id, *_period(date_from, date_to, tz_name)]
    rows = (await session.execute(_metrics_query(conditions))).all()
    signatures = await _top_signatures(session, conditions)
    triages = await triage_service.read_all(session, project_id)
    versions = await _latest_versions(session, project_id)
    rollouts = await triage_service.rollout_versions(session, project_id)
    groups = []
    for row in rows:
        key: GroupKey = (row.stage_kind, row.stage_key, row.agent_id, row.deleted_name)
        group = _group(row, signatures.get(key, []))
        if row.stage_kind is not None and row.stage_key is not None:
            group.triage = triages.get(triage_service.triage_key(row.stage_kind, row.stage_key, row.agent_id, row.agent_name))
        # Unknown versions (older calls) never raise the warning.
        # A group whose agent is still on the rollout version (D9) changed even before a call ran on it (D17).
        decided = group.triage.agent_version if group.triage else None
        latest = triage_service.effective_version(versions.get(key), rollouts.get(row.agent_id))
        group.agent_changed = decided is not None and latest is not None and decided != latest
        groups.append(group)
    groups.sort(key=lambda g: (g.cost_usd is None, -(g.cost_usd or 0), -g.tokens.total, g.agent_name))
    return AgentCallGroupList(items=groups, origin_since=await origin_since(session, project_id))
