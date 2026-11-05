"""Candidates for token savings: the project's calls grouped by stage + agent, with metrics (registro de chamadas, D8).

Everything is aggregated in SQL over the per-call counters, so a year of calls is never loaded into memory.
Calls without a cost are measured in tokens only: their cost is never estimated.
"""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, Select, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import UsageRecord, UsageState
from app.schemas.usage import AgentCallGroupList, AgentCallGroupRead, SignatureCount, TokenTotals
from app.services import candidate_signals as limits
from app.services.errors import ValidationFailed
from app.services.usage import parse_query

GroupKey = tuple[str | None, str | None, uuid.UUID | None, str | None]

INPUT_SIDE = UsageRecord.input_tokens + UsageRecord.cache_read_tokens + UsageRecord.cache_write_tokens
ALL_TOKENS = INPUT_SIDE + UsageRecord.output_tokens
# The agent is told apart by its id, or by its name once it was deleted.
DELETED_NAME = case((UsageRecord.agent_id.is_(None), UsageRecord.agent_name)).label("deleted_name")
GROUP_COLUMNS = (UsageRecord.stage_kind, UsageRecord.stage_key, UsageRecord.agent_id, DELETED_NAME)


def _period(date_from: date | None, date_to: date | None, tz_name: str) -> list[ColumnElement[bool]]:
    """The conditions of the optional period: whole local days, like the call list."""
    if date_from is None and date_to is None:
        parse_query(date.min, date.min, tz_name, None)  # only validates the time zone
        return []
    if date_from is None or date_to is None:
        raise ValidationFailed(
            "Invalid usage query", errors=[{"loc": ["query", "from" if date_from is None else "to"], "msg": "`from` and `to` go together"}]
        )
    tz, _ = parse_query(date_from, date_to, tz_name, None)
    start = datetime.combine(date_from, time.min, tz).astimezone(UTC)
    end = datetime.combine(date_to + timedelta(days=1), time.min, tz).astimezone(UTC)
    return [UsageRecord.occurred_at >= start, UsageRecord.occurred_at < end]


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
        wasted_tokens=0,
        signals=[],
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
    groups = [_group(row, signatures.get((row.stage_kind, row.stage_key, row.agent_id, row.deleted_name), [])) for row in rows]
    groups.sort(key=lambda g: (g.cost_usd is None, -(g.cost_usd or 0), -g.tokens.total, g.agent_name))
    return AgentCallGroupList(items=groups)
