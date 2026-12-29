"""Claude usage of executions: recording what the runner reports and aggregating it (feature 020, ADR-0013)."""

import logging
import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any, Final, Literal
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, and_, func, select
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import MECHANICAL_MAX_TEXT_CHARS, MECHANICAL_TOOLS
from app.models import (
    Agent,
    AgentRun,
    BoardColumn,
    DiscoverIdea,
    DiscoverTurn,
    DiscoverTurnStatus,
    IdeaKind,
    ModelCatalogEntry,
    ModelHarness,
    PipelineScope,
    Project,
    ProjectRepository,
    TaskCard,
    UsageRecord,
    UsageRecordModel,
    UsageRecordPromptParts,
    UsageRecordStep,
    UsageSource,
    UsageState,
)
from app.models.mixins import utcnow
from app.schemas.usage import (
    AgentCallDetail,
    AgentCallPage,
    AgentCallRead,
    AgentCallStepRead,
    AgentCallStepTool,
    CallSort,
    EpicUsageRead,
    Granularity,
    OriginBucket,
    OriginSplit,
    OriginTotals,
    RunModelUsageRead,
    SortOrder,
    TokenTotals,
    UsageAgentOption,
    UsageAgentRow,
    UsageAgentVersion,
    UsageBucket,
    UsageModelRow,
    UsageRange,
    UsageRepositoryRow,
    UsageSeries,
    UsageSummaryRead,
    UsageTotals,
)
from app.schemas.ws_messages import MAX_RUN_STEPS, RunUsage
from app.services.errors import NotFoundError, ValidationFailed
from app.services.local_days import load_timezone, local_day_range

logger = logging.getLogger(__name__)

TOKEN_FIELDS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")


def _decimal(value: float | None) -> Decimal | None:
    return None if value is None else Decimal(str(value))


COST_CALCULATED: Final = "calculated"
COST_CLI: Final = "cli"
TOKENS_PER_PRICE_UNIT: Final = Decimal(1_000_000)


def calculate_cost(
    input_tokens: int, output_tokens: int, input_price_per_mtok: Decimal, output_price_per_mtok: Decimal
) -> Decimal:
    """USD cost of a model's tokens at the catalog prices (per million tokens); cache tokens are not charged (D7), except Codex callers that include `cache_read_tokens` in `input_tokens` (D10)."""
    return (
        Decimal(input_tokens) * input_price_per_mtok / TOKENS_PER_PRICE_UNIT
        + Decimal(output_tokens) * output_price_per_mtok / TOKENS_PER_PRICE_UNIT
    )


@dataclass(frozen=True)
class Stage:
    """Where a call happened, kept as text so it stays readable after the board or column is gone (D2)."""

    kind: str
    key: str
    label: str


CARD_GENERATION_STAGE = Stage("card_generation", "card_generation", "Geração de cards")
DISCOVER_STAGE = Stage("discover", "discover", "Discover")
TECHNICAL_STAGE = Stage("technical", "technical", "Refinamento técnico")
BACKEND_FALLBACK_STAGE = Stage("structured_fallback", "structured_fallback", "Normalização estruturada")


@dataclass(frozen=True)
class BackendCallUsage:
    """Token and cost metrics of a direct platform LLM call (feature 034, FR-014)."""

    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    provider_cost_usd: float | None = None
    duration_ms: int | None = None
    output_chars: int | None = None
    output_kind: str | None = "json"


async def run_stage(session: AsyncSession, run: AgentRun) -> Stage:
    """The stage of an agent run: its column (named as the column is now, or by its key), or its project-level scope."""
    if run.scope == PipelineScope.COLUMN:
        name = None
        if run.board_id is not None:
            name = await session.scalar(
                select(BoardColumn.name).where(BoardColumn.board_id == run.board_id, BoardColumn.key == run.target)
            )
        return Stage("column", run.target[:100], (name or run.target)[:200])
    if run.scope == PipelineScope.CARD_GENERATION:
        return CARD_GENERATION_STAGE
    if run.scope == PipelineScope.TECHNICAL:
        return TECHNICAL_STAGE
    if run.scope == PipelineScope.DISCOVER:
        return DISCOVER_STAGE
    return Stage(run.scope.value, run.target[:100], run.target[:200])


def turn_stage(idea_kind: IdeaKind) -> Stage:
    """The stage of a conversation turn. Closing the conversation (`close`, `tech_close`) stays in its stage."""
    return TECHNICAL_STAGE if idea_kind == IdeaKind.TECHNICAL else DISCOVER_STAGE


def _origin_counters(steps: Sequence[Any] | None, truncated: bool = False) -> dict[str, Any]:
    """The per-origin columns of a call (epic f8e061c6, D4, D20): steps and tokens made by the main agent and by subagents.

    Reported only for a call that has steps and whose every step has an origin: one step of unknown origin makes the
    whole call unidentified, since its share could not be told. So does a call whose steps the runner cut at its cap
    (`truncated` with `MAX_RUN_STEPS` steps): the dropped steps' origin is unknown. Then `origin_reported` is false and
    the counters stay NULL. Computed once, when the call is recorded: the steps are never edited afterwards."""
    if not steps or any(step.origin is None for step in steps):
        return {"origin_reported": False}
    if truncated and len(steps) >= MAX_RUN_STEPS:
        return {"origin_reported": False}
    counters: dict[str, Any] = {"origin_reported": True}
    for side in ("main", "subagent"):
        own = [step for step in steps if step.origin == side]
        counters[f"{side}_steps"] = len(own)
        for name in TOKEN_FIELDS:
            counters[f"{side}_{name}"] = sum(getattr(step, name) for step in own)
    return counters


def _origin_counters_safely(steps: Sequence[Any] | None, truncated: bool = False) -> dict[str, Any]:
    """`_origin_counters`, but a failure only leaves the call unidentified: it never loses the call (ADR D10, D21)."""
    try:
        return _origin_counters(steps, truncated)
    except Exception:
        logger.warning("Could not compute the origin of the steps of a call", exc_info=True)
        return {"origin_reported": False}


def _is_mechanical(step: Any) -> bool:
    names = {tool.name for tool in step.tools}
    return bool(names) and names <= MECHANICAL_TOOLS and step.text_chars <= MECHANICAL_MAX_TEXT_CHARS


async def _epic_of(session: AsyncSession, run: AgentRun | None, turn: DiscoverTurn | None) -> uuid.UUID | None:
    """The epic a run or turn belongs to: the run's, else its card's, else its idea's; None if standalone."""
    if run is not None:
        if run.epic_id is not None or run.card_id is None:
            return run.epic_id
        return await session.scalar(select(TaskCard.epic_id).where(TaskCard.id == run.card_id))
    assert turn is not None
    return await session.scalar(select(DiscoverIdea.epic_id).where(DiscoverIdea.id == turn.idea_id))


async def _repository_of(session: AsyncSession, run: AgentRun | None) -> uuid.UUID | None:
    """The repository a call is charged to: its card's for a card execution, None for the project level (D18)."""
    if run is None or run.card_id is None:
        return None
    return await session.scalar(select(TaskCard.repository_id).where(TaskCard.id == run.card_id))


_TURN_RUN_STATUS: Final = {
    DiscoverTurnStatus.SUCCEEDED: "success",
    DiscoverTurnStatus.FAILED: "failed",
    DiscoverTurnStatus.CANCELLED: "cancelled",
}


def turn_run_status(turn: DiscoverTurn) -> str:
    """`run_status` of a finished turn's call: its persisted final status, in the vocabulary of runs.

    Not what the runner reported: `finish_turn` may fail a turn the runner called a success (issue #467)."""
    assert turn.status in _TURN_RUN_STATUS, f"turn {turn.id} is not finished: {turn.status}"
    return _TURN_RUN_STATUS[turn.status]


async def record_usage(
    session: AsyncSession,
    *,
    run_status: str,
    usage: RunUsage | None,
    run: AgentRun | None = None,
    turn: DiscoverTurn | None = None,
    project_id: uuid.UUID | None = None,
    idea_kind: IdeaKind | None = None,
    attempt_index: int = 1,
    harness_override: str | None = None,
) -> UsageRecord | None:
    """Adds the call of a finished run or turn (once): its stage, totals and steps. Returns None if it already had one.

    A run with nothing reported is still recorded (`none`), so the dashboard can count it. `idea_kind`
    is the kind of the conversation of a turn. A run whose fallback was triggered has one call per attempt
    (epic f80aaa16, D5): `attempt_index` 1 is the primary, 2 the fallback, each priced on its own harness
    (`harness_override`, else the snapshot's)."""
    assert (run is None) != (turn is None)
    if run is not None:
        existing = select(UsageRecord.id).where(
            UsageRecord.agent_run_id == run.id, UsageRecord.attempt_index == attempt_index
        )
        source = UsageSource.CARD if run.card_id is not None else UsageSource.EPIC
        owner_project, agent_id, snapshot = run.project_id, run.agent_id, run.agent_snapshot
        started: datetime | None = run.started_at or run.finished_at
        retry_of = run.retry_of_run_id
        stage = await run_stage(session, run)
    else:
        assert turn is not None and project_id is not None
        existing = select(UsageRecord.id).where(
            UsageRecord.discover_turn_id == turn.id, UsageRecord.attempt_index == attempt_index
        )
        source = UsageSource.DISCOVER
        owner_project, agent_id, snapshot = project_id, turn.agent_id, turn.agent_snapshot
        started = turn.started_at or turn.finished_at
        retry_of = None
        assert idea_kind is not None
        stage = turn_stage(idea_kind)
    if await session.scalar(existing) is not None:
        return None

    reported_state = UsageState(usage.state) if usage is not None else UsageState.NONE
    cost = usage.cost_usd if usage is not None else None
    if reported_state != UsageState.COMPLETE:
        cost = None
    version = snapshot.get("version")
    steps = usage.steps if usage is not None else None
    record = UsageRecord(
        id=uuid.uuid4(),
        agent_run_id=run.id if run is not None else None,
        attempt_index=attempt_index,
        retry_of_run_id=retry_of,
        discover_turn_id=turn.id if turn is not None else None,
        project_id=owner_project,
        epic_id=await _epic_of(session, run, turn),
        repository_id=await _repository_of(session, run),
        source=source,
        agent_id=agent_id,
        agent_name=str(snapshot.get("name") or "?")[:200],
        agent_version=version if isinstance(version, int) else None,
        run_status=run_status,
        occurred_at=started or utcnow(),
        state=reported_state,
        cost_usd=_decimal(cost),
        duration_ms=usage.duration_ms if usage is not None else None,
        num_turns=usage.num_turns if usage is not None else None,
        stage_kind=stage.kind,
        stage_key=stage.key,
        stage_label=stage.label,
        output_chars=usage.output_chars if usage is not None else None,
        output_kind=usage.output_kind if usage is not None else None,
        tool_signature=",".join(usage.tool_signature)[:200] if usage is not None and usage.tool_signature else None,
        # Older runners send totals only: the call is kept without per-step detail (CA-06).
        steps_reported=steps is not None,
        steps_count=len(steps) if steps is not None else None,
        mechanical_steps=sum(_is_mechanical(step) for step in steps) if steps is not None else None,
        tool_call_count=sum(len(step.tools) for step in steps) if steps is not None else None,
        **_origin_counters_safely(steps, usage is not None and usage.truncated),
        **{field: getattr(usage, field) if usage is not None else 0 for field in TOKEN_FIELDS},
    )
    if usage is not None:
        effective_harness = harness_override or _snapshot_harness(snapshot)
        prices = await _catalog_prices(
            session,
            {model.model for model in usage.models},
            harness=effective_harness,
        )
        seen: set[str] = set()
        for model in usage.models:
            if model.model in seen:
                continue
            seen.add(model.model)
            price = prices.get(model.model)
            if price is not None:
                # Priced in the catalog: the cost is computed now, at today's price, and never recalculated (D7).
                # Codex separates cached input tokens from `input_tokens`; charge them at the input rate (D10).
                billable_input = (
                    model.input_tokens + model.cache_read_tokens
                    if effective_harness == ModelHarness.CODEX.value
                    else model.input_tokens
                )
                line_cost: Decimal | None = calculate_cost(billable_input, model.output_tokens, *price)
                line_source = COST_CALCULATED
            else:
                line_cost = _decimal(model.cost_usd) if reported_state == UsageState.COMPLETE else None
                line_source = COST_CLI
            record.models.append(
                UsageRecordModel(
                    model=model.model,
                    cost_usd=line_cost,
                    cost_source=line_source,
                    **{field: getattr(model, field) for field in TOKEN_FIELDS},
                )
            )
        # Codex reports no cost: a model without a catalog price would count as 0 and understate the total (RF-25).
        codex_has_unpriced = effective_harness == ModelHarness.CODEX.value and any(
            line.cost_source != COST_CALCULATED for line in record.models
        )
        if (
            any(line.cost_source == COST_CALCULATED for line in record.models)
            and reported_state == UsageState.COMPLETE
            and not codex_has_unpriced
        ):
            # The record's own cost is only allowed when complete (`cost_only_when_complete`); then it is the lines' sum.
            record.cost_usd = sum((line.cost_usd or Decimal(0) for line in record.models), Decimal(0))
            record.cost_source = COST_CALCULATED
    # A complete run without a valid cost (neither CLI-reported nor catalog-calculated) cannot be told apart from a partial one.
    # Mixed priced/unpriced Codex models also land here: no total is claimed, priced lines keep their calculated cost.
    if record.state == UsageState.COMPLETE and record.cost_usd is None:
        record.state = UsageState.PARTIAL
        for line in record.models:
            if line.cost_source != COST_CALCULATED:
                line.cost_usd = None
    for position, step in enumerate(steps or [], start=1):
        # Numbered here: the runner's own numbers may be missing or repeat, and (call, position) is unique.
        session.add(
            UsageRecordStep(
                usage_record_id=record.id,
                position=position,
                model=step.model,
                text_chars=step.text_chars,
                origin=step.origin,
                tools=[tool.model_dump() for tool in step.tools],
                **{field: getattr(step, field) for field in TOKEN_FIELDS},
            )
        )
    session.add(record)
    if source == UsageSource.CARD and usage is not None and usage.prompt_parts is not None:
        # The sizes of the card prompt (epic f8e061c6, D8), in the call's own savepoint; no row without them. The row has no
        # relationship to the call, so the call is flushed first to keep the INSERT order under a foreign key.
        parts = usage.prompt_parts
        await session.flush()
        session.add(
            UsageRecordPromptParts(
                usage_record_id=record.id,
                scheme=parts.scheme,
                agent_chars=parts.agent,
                card_chars=parts.card,
                epic_chars=parts.epic,
                instructions_chars=parts.instructions,
                handoff_chars=parts.handoff if parts.handoff is not None else 0,
                chained_chars=parts.chained if parts.chained is not None else 0,
                context_chars=parts.context,
                platform_notices_chars=parts.platform_notices,
            )
        )
    return record


def _snapshot_harness(snapshot: Any) -> str:
    """Extracts the normalized execution harness from an `agent_snapshot`, defaulting legacy entries to `claude`."""
    raw = snapshot.get("harness") if isinstance(snapshot, dict) else None
    if isinstance(raw, ModelHarness):
        return raw.value
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    return ModelHarness.CLAUDE.value


async def _catalog_prices(
    session: AsyncSession,
    identifiers: set[str],
    *,
    harness: str | None = None,
) -> dict[str, tuple[Decimal, Decimal]]:
    """Input and output price per million tokens of catalog models that have both (0 is a valid price).

    Qualifies lookups by `(harness, identifier)` when `harness` is known, and falls back to a unique
    `identifier` match only when unambiguous across harnesses.
    """
    if not identifiers:
        return {}
    rows = (
        await session.execute(
            select(
                ModelCatalogEntry.harness,
                ModelCatalogEntry.identifier,
                ModelCatalogEntry.input_price_per_mtok,
                ModelCatalogEntry.output_price_per_mtok,
            ).where(ModelCatalogEntry.identifier.in_(identifiers))
        )
    ).all()

    by_identifier: dict[str, list[tuple[str, Decimal | None, Decimal | None]]] = defaultdict(list)
    for row_harness, ident, pin, pout in rows:
        normalized_harness = row_harness.value if isinstance(row_harness, ModelHarness) else str(row_harness)
        by_identifier[ident].append((normalized_harness, pin, pout))

    prices: dict[str, tuple[Decimal, Decimal]] = {}
    for ident, entries in by_identifier.items():
        chosen: tuple[str, Decimal | None, Decimal | None] | None = None
        if harness is not None:
            chosen = next((entry for entry in entries if entry[0] == harness), None)
        if chosen is None and len(entries) == 1:
            chosen = entries[0]
        if chosen is not None:
            _, pin, pout = chosen
            if pin is not None and pout is not None:
                prices[ident] = (pin, pout)
    return prices


async def record_usage_safely(session: AsyncSession, **kwargs: object) -> UsageRecord | None:
    """`record_usage` in a savepoint: a usage problem is logged and never fails the run (FR-005)."""
    try:
        async with session.begin_nested():
            return await record_usage(session, **kwargs)  # type: ignore[arg-type]
    except Exception:
        logger.exception("Could not record usage")
        return None


async def record_backend_usage(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    usage: BackendCallUsage,
    epic_id: uuid.UUID | None = None,
    run_status: str = "success",
    stage: Stage = BACKEND_FALLBACK_STAGE,
    occurred_at: datetime | None = None,
) -> UsageRecord:
    """Records a direct platform LLM call (`UsageSource.BACKEND`, e.g. structured output normalization, FR-014)."""
    model_name = (usage.model or "?")[:200]
    tokens = {name: max(0, int(getattr(usage, name))) for name in TOKEN_FIELDS}
    provider_cost = (
        usage.provider_cost_usd
        if usage.provider_cost_usd is not None and usage.provider_cost_usd >= 0
        else None
    )
    duration_ms = usage.duration_ms if usage.duration_ms is not None and usage.duration_ms >= 0 else None
    output_chars = usage.output_chars if usage.output_chars is not None and usage.output_chars >= 0 else None
    output_kind = usage.output_kind if usage.output_kind in ("json", "markdown", "text") else None

    prices = await _catalog_prices(session, {model_name})
    price = prices.get(model_name)
    if price is not None:
        line_cost: Decimal | None = calculate_cost(tokens["input_tokens"], tokens["output_tokens"], *price)
        cost_source = COST_CALCULATED
        state = UsageState.COMPLETE
    elif provider_cost is not None:
        line_cost = _decimal(provider_cost)
        cost_source = COST_CLI
        state = UsageState.COMPLETE
    else:
        line_cost = None
        cost_source = COST_CLI
        state = UsageState.PARTIAL

    record = UsageRecord(
        id=uuid.uuid4(),
        agent_run_id=None,
        retry_of_run_id=None,
        discover_turn_id=None,
        project_id=project_id,
        epic_id=epic_id,
        source=UsageSource.BACKEND,
        agent_id=None,
        agent_name=stage.label[:200],
        agent_version=None,
        run_status=run_status[:20],
        occurred_at=occurred_at or utcnow(),
        state=state,
        cost_usd=line_cost,
        cost_source=cost_source,
        duration_ms=duration_ms,
        num_turns=1,
        stage_kind=stage.kind[:32],
        stage_key=stage.key[:100],
        stage_label=stage.label[:200],
        output_chars=output_chars,
        output_kind=output_kind,
        tool_signature=None,
        steps_reported=True,
        steps_count=1,
        mechanical_steps=0,
        tool_call_count=0,
        # A platform call has no agent steps to attribute (D22).
        origin_reported=False,
        **tokens,
    )
    record.models.append(
        UsageRecordModel(
            model=model_name,
            cost_usd=line_cost,
            cost_source=cost_source,
            **tokens,
        )
    )
    session.add(record)
    await session.flush()
    session.add(
        UsageRecordStep(
            usage_record_id=record.id,
            position=1,
            model=model_name,
            text_chars=output_chars,
            tools=[],
            **tokens,
        )
    )
    await session.flush()
    return record


async def record_backend_usage_safely(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    usage: BackendCallUsage,
    epic_id: uuid.UUID | None = None,
    run_status: str = "success",
    stage: Stage = BACKEND_FALLBACK_STAGE,
    occurred_at: datetime | None = None,
) -> UsageRecord | None:
    """`record_backend_usage` in a savepoint: a usage problem is logged and never fails the caller (FR-014)."""
    try:
        async with session.begin_nested():
            return await record_backend_usage(
                session,
                project_id=project_id,
                usage=usage,
                epic_id=epic_id,
                run_status=run_status,
                stage=stage,
                occurred_at=occurred_at,
            )
    except Exception:
        logger.exception("Could not record backend usage")
        return None


# ---------- dashboard (contracts/usage-api.md) ----------

MAX_RANGE_DAYS = 731
TOP_SERIES = 5
OTHERS = "others"
DELETED_PREFIX = "deleted:"
BACKEND_PREFIX = "backend:"


NO_EPIC: Final = "none"


def parse_query(
    date_from: date, date_to: date, tz_name: str, agent: str | None, epic_id: str | None = None
) -> "tuple[ZoneInfo, AgentKey | None, uuid.UUID | Literal['none'] | None]":
    errors: list[dict[str, Any]] = []
    tz = load_timezone(tz_name)
    if tz is None:
        errors.append({"loc": ["query", "tz"], "msg": "Unknown time zone"})
    if date_from > date_to:
        errors.append({"loc": ["query", "from"], "msg": "`from` is after `to`"})
    elif (date_to - date_from).days + 1 > MAX_RANGE_DAYS:
        errors.append({"loc": ["query", "to"], "msg": f"Range longer than {MAX_RANGE_DAYS} days"})
    key = None
    if agent is not None:
        key = AgentKey.parse(agent)
        if key is None:
            errors.append({"loc": ["query", "agent"], "msg": "Invalid agent key"})
    epic: uuid.UUID | Literal["none"] | None = None
    if epic_id == NO_EPIC:
        epic = NO_EPIC
    elif epic_id is not None:
        try:
            epic = uuid.UUID(epic_id)
        except ValueError:
            errors.append({"loc": ["query", "epic_id"], "msg": "Must be an epic id or `none`"})
    if errors or tz is None:
        raise ValidationFailed("Invalid usage query", errors=errors)
    local_day_range(date_from, date_to, tz)
    return tz, key, epic


NO_REPOSITORY: Final = "none"
RepositoryFilter = uuid.UUID | Literal["none"] | None


def parse_repository(repository_id: str | None) -> RepositoryFilter:
    """The `repository_id` filter (D18): a link id, `none` for the project level (planning), or None for all."""
    if repository_id is None:
        return None
    if repository_id == NO_REPOSITORY:
        return NO_REPOSITORY
    try:
        return uuid.UUID(repository_id)
    except ValueError:
        raise ValidationFailed(
            "Invalid usage query",
            errors=[{"loc": ["query", "repository_id"], "msg": "Must be a repository id or `none`"}],
        ) from None


def _repository_condition(repository: RepositoryFilter) -> ColumnElement[bool] | None:
    if repository == NO_REPOSITORY:
        return UsageRecord.repository_id.is_(None)
    if repository is not None:
        return UsageRecord.repository_id == repository
    return None


@dataclass(frozen=True)
class AgentKey:
    """An agent of the dashboard: its id, a platform backend service, or project + name once deleted (research R6, R11)."""

    agent_id: uuid.UUID | None
    project_id: uuid.UUID | None = None
    name: str | None = None
    backend: bool = False

    @staticmethod
    def parse(text: str) -> "AgentKey | None":
        for prefix, is_backend in ((DELETED_PREFIX, False), (BACKEND_PREFIX, True)):
            if text.startswith(prefix):
                project, _, name = text.removeprefix(prefix).partition(":")
                try:
                    return AgentKey(None, uuid.UUID(project), name, backend=is_backend) if name else None
                except ValueError:
                    return None
        try:
            return AgentKey(uuid.UUID(text))
        except ValueError:
            return None

    @staticmethod
    def of(
        agent_id: uuid.UUID | None,
        project_id: uuid.UUID,
        name: str,
        source: UsageSource | str | None = None,
    ) -> str:
        if agent_id is not None:
            return str(agent_id)
        prefix = BACKEND_PREFIX if source == UsageSource.BACKEND else DELETED_PREFIX
        return f"{prefix}{project_id}:{name}"

    def condition(self) -> ColumnElement[bool]:
        if self.agent_id is not None:
            return UsageRecord.agent_id == self.agent_id
        source_cond = (
            UsageRecord.source == UsageSource.BACKEND
            if self.backend
            else UsageRecord.source != UsageSource.BACKEND
        )
        return and_(
            UsageRecord.agent_id.is_(None),
            source_cond,
            UsageRecord.project_id == self.project_id,
            UsageRecord.agent_name == self.name,
        )


def granularity_of(date_from: date, date_to: date) -> Granularity:
    days = (date_to - date_from).days + 1
    return "day" if days <= 90 else "week" if days <= 366 else "month"


def bucket_start(day: date, granularity: Granularity) -> date:
    if granularity == "week":
        return day - timedelta(days=day.weekday())
    if granularity == "month":
        return day.replace(day=1)
    return day


def _next_bucket(start: date, granularity: Granularity) -> date:
    if granularity == "day":
        return start + timedelta(days=1)
    if granularity == "week":
        return start + timedelta(days=7)
    return (start.replace(day=28) + timedelta(days=4)).replace(day=1)


def _utc(value: datetime) -> datetime:
    """SQLite hands back naive datetimes; they are stored in UTC."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _money(value: Decimal | None) -> float | None:
    return None if value is None else round(float(value), 6)


def _ratio(cost: Decimal | None, count: int) -> float | None:
    return None if cost is None or count == 0 else round(float(cost / count), 6)


def _cost_source(sources: set[str]) -> Literal["cli", "calculated", "mixed"] | None:
    """The shared source of the costed lines, `mixed` when both appear, None when no line has a cost."""
    if not sources:
        return None
    if len(sources) > 1:
        return "mixed"
    return COST_CALCULATED if COST_CALCULATED in sources else COST_CLI


@dataclass
class UsageAcc:
    """Running sums of a group of usage records."""

    cost: Decimal | None = None
    tokens: list[int] = field(default_factory=lambda: [0, 0, 0, 0])
    runs: int = 0
    with_cost: int = 0
    no_data: int = 0
    duration: list[int] = field(default_factory=list)
    turns: list[int] = field(default_factory=list)

    def add(self, row: Any) -> None:
        if row.state == UsageState.NONE:
            self.no_data += 1
            return
        self.runs += 1
        for i, name in enumerate(TOKEN_FIELDS):
            self.tokens[i] += getattr(row, name)
        if row.cost_usd is not None:
            self.with_cost += 1
            self.cost = (self.cost or Decimal(0)) + row.cost_usd
        if row.duration_ms is not None:
            self.duration.append(row.duration_ms)
        if row.num_turns is not None:
            self.turns.append(row.num_turns)

    def token_totals(self) -> TokenTotals:
        return _token_totals(self.tokens)

    @property
    def cost_usd(self) -> float | None:
        return _money(self.cost)

    @property
    def total_tokens(self) -> int:
        return sum(self.tokens)


def _token_totals(tokens: Sequence[int]) -> TokenTotals:
    i, o, r, w = tokens
    return TokenTotals(input=i, output=o, cache_read=r, cache_write=w, total=i + o + r + w)


def splits_by_origin(source: UsageSource, state: UsageState) -> bool:
    """Whether a call can be split by origin: the platform's own calls and calls without usage data are in no bucket."""
    return source != UsageSource.BACKEND and state != UsageState.NONE


def origin_totals(
    *,
    eligible: int,
    reported: int,
    main: Sequence[int],
    subagent: Sequence[int],
    unidentified: Sequence[int],
    unidentified_calls: int,
    partial_calls: int,
) -> OriginTotals | None:
    """The one place that builds the per-origin split of a row or group (epic f8e061c6, D5, D11, D15).

    `eligible` counts the calls that can be split (see `splits_by_origin`) and `reported` those among them whose every
    step has an origin. Null without an eligible call; `main`/`subagent` are null without a reported one, since a zero
    is real data only when there is a call to say it. Token lists are input, output, cache read and cache write."""
    if not eligible:
        return None
    return OriginTotals(
        main=_token_totals(main) if reported else None,
        subagent=_token_totals(subagent) if reported else None,
        unidentified=_token_totals(unidentified),
        unidentified_calls=unidentified_calls,
        partial_calls=partial_calls,
    )


ORIGIN_SIDES = ("main", "subagent")


@dataclass
class OriginAcc:
    """Running per-origin sums of the calls of one agent row (the Python counterpart of the SQL in `candidates`)."""

    eligible: int = 0
    reported: int = 0
    main: list[int] = field(default_factory=lambda: [0, 0, 0, 0])
    subagent: list[int] = field(default_factory=lambda: [0, 0, 0, 0])
    unidentified: list[int] = field(default_factory=lambda: [0, 0, 0, 0])
    unidentified_calls: int = 0
    partial_calls: int = 0

    def add(self, row: Any) -> None:
        if not splits_by_origin(row.source, row.state):
            return
        self.eligible += 1
        if (row.steps_count or 0) >= MAX_RUN_STEPS:
            self.partial_calls += 1
        if row.origin_reported:
            self.reported += 1
            for side in ORIGIN_SIDES:
                bucket = getattr(self, side)
                for i, name in enumerate(TOKEN_FIELDS):
                    bucket[i] += getattr(row, f"{side}_{name}") or 0
            return
        self.unidentified_calls += 1
        for i, name in enumerate(TOKEN_FIELDS):
            self.unidentified[i] += getattr(row, name)

    def totals(self) -> OriginTotals | None:
        return origin_totals(
            eligible=self.eligible,
            reported=self.reported,
            main=self.main,
            subagent=self.subagent,
            unidentified=self.unidentified,
            unidentified_calls=self.unidentified_calls,
            partial_calls=self.partial_calls,
        )


async def origin_since(session: AsyncSession, project_id: uuid.UUID | None = None) -> datetime | None:
    """Earliest `occurred_at` of a call with the per-origin split; the period and the filters never move it (D13).

    Scoped to the project when there is one, like `steps_since`; otherwise it looks at every project."""
    query = select(func.min(UsageRecord.occurred_at)).where(UsageRecord.origin_reported.is_(True))
    if project_id is not None:
        query = query.where(UsageRecord.project_id == project_id)
    since = await session.scalar(query)
    return _utc(since) if since is not None else None


def _filters(
    start: datetime, end: datetime, project_id: uuid.UUID | None, agent: AgentKey | None,
    source: UsageSource | None, statuses: Sequence[str] | None, epic: uuid.UUID | Literal["none"] | None = None,
    repository: RepositoryFilter = None,
) -> list[ColumnElement[bool]]:
    conditions = [UsageRecord.occurred_at >= start, UsageRecord.occurred_at < end]
    if project_id is not None:
        conditions.append(UsageRecord.project_id == project_id)
    if agent is not None:
        conditions.append(agent.condition())
    if source is not None:
        conditions.append(UsageRecord.source == source)
    if statuses:
        conditions.append(UsageRecord.run_status.in_(statuses))
    if epic == NO_EPIC:
        conditions.append(UsageRecord.epic_id.is_(None))
    elif epic is not None:
        conditions.append(UsageRecord.epic_id == epic)
    if (repository_condition := _repository_condition(repository)) is not None:
        conditions.append(repository_condition)
    return conditions


async def _repository_rows(
    session: AsyncSession, by_repository: dict[uuid.UUID | None, UsageAcc], projects_of: dict[uuid.UUID, uuid.UUID]
) -> list[UsageRepositoryRow]:
    """The usage per repository link, in each project's link order, and the project level (planning) last (D18).

    The label is the link's current one; `projects_of` maps each link to its project."""
    links = {
        link.id: link
        for link in await session.scalars(
            select(ProjectRepository).where(ProjectRepository.id.in_([key for key in by_repository if key is not None]))
        )
    }
    project_names = dict(
        (await session.execute(select(Project.id, Project.name).where(Project.id.in_(set(projects_of.values()))))).all()
    )
    rows: list[tuple[tuple[Any, ...], UsageRepositoryRow]] = []
    for repository_id, acc in by_repository.items():
        link = links.get(repository_id) if repository_id is not None else None
        project_id = link.project_id if link is not None else None
        project_name = project_names.get(project_id) if project_id is not None else None
        order = (
            (1, "", 0, "") if link is None
            else (0, (project_name or "").lower(), link.position, str(link.id))
        )
        rows.append((
            order,
            UsageRepositoryRow(
                repository_id=repository_id if link is not None else None,
                label=link.label if link is not None else None,
                project_id=project_id,
                project_name=project_name,
                unlinked=link is not None and link.unlinked_at is not None,
                cost_usd=_money(acc.cost),
                tokens=acc.token_totals(),
                runs=acc.runs,
                no_data_runs=acc.no_data,
            ),
        ))
    rows.sort(key=lambda item: item[0])
    return [row for _, row in rows]


async def _names(session: AsyncSession, project_ids: set[uuid.UUID], agent_ids: set[uuid.UUID]) -> tuple[
    dict[uuid.UUID, str], dict[uuid.UUID, tuple[str, bool]]
]:
    projects = dict((await session.execute(select(Project.id, Project.name).where(Project.id.in_(project_ids)))).all())
    agent_rows = (await session.execute(select(Agent.id, Agent.name, Agent.project_id).where(Agent.id.in_(agent_ids)))).all()
    agents = {aid: (aname, apid is None) for aid, aname, apid in agent_rows}
    return projects, agents


def _resolve_agent_identity(
    agent_id: uuid.UUID | None,
    pid: uuid.UUID,
    fallback_name: str,
    projects: dict[uuid.UUID, str],
    agents: dict[uuid.UUID, tuple[str, bool]],
    filter_project_id: uuid.UUID | None,
) -> tuple[str, uuid.UUID | None, str | None, bool]:
    """Resolve display name, project scope, and global flag for a usage agent row or option."""
    info = agents.get(agent_id) if agent_id is not None else None
    resolved_name = info[0] if info is not None else fallback_name
    is_global = info is not None and info[1]
    if is_global and filter_project_id is None:
        return resolved_name, None, None, True
    return resolved_name, pid, projects.get(pid, "?"), is_global


async def summarize(
    session: AsyncSession,
    *,
    date_from: date,
    date_to: date,
    tz_name: str,
    project_id: uuid.UUID | None = None,
    agent: str | None = None,
    source: UsageSource | None = None,
    statuses: Sequence[str] | None = None,
    epic_id: str | None = None,
    repository_id: str | None = None,
) -> UsageSummaryRead:
    """Aggregates the usage records of the range in Python, by local day of `tz_name` (research R5)."""
    tz, agent_key, epic = parse_query(date_from, date_to, tz_name, agent, epic_id)
    repository = parse_repository(repository_id)
    start, end = local_day_range(date_from, date_to, tz)
    conditions = _filters(start, end, project_id, agent_key, source, statuses, epic, repository)
    rows = (
        await session.execute(
            select(
                UsageRecord.project_id, UsageRecord.repository_id, UsageRecord.agent_id, UsageRecord.agent_name, UsageRecord.agent_version,
                UsageRecord.source, UsageRecord.occurred_at, UsageRecord.state, UsageRecord.cost_usd,
                UsageRecord.duration_ms, UsageRecord.num_turns, *(getattr(UsageRecord, name) for name in TOKEN_FIELDS),
                UsageRecord.steps_count, UsageRecord.origin_reported,
                *(getattr(UsageRecord, f"{side}_{name}") for side in ORIGIN_SIDES for name in TOKEN_FIELDS),
            ).where(*conditions)
        )
    ).all()
    model_rows = (
        await session.execute(
            select(
                UsageRecordModel.model, UsageRecordModel.cost_usd, UsageRecordModel.cost_source,
                *(getattr(UsageRecordModel, n) for n in TOKEN_FIELDS),
            )
            .join(UsageRecord, UsageRecord.id == UsageRecordModel.usage_record_id)
            .where(*conditions)
        )
    ).all()
    data_since = await session.scalar(select(func.min(UsageRecord.occurred_at)).where(UsageRecord.state != UsageState.NONE))

    granularity = granularity_of(date_from, date_to)
    totals = UsageAcc()
    by_agent: dict[str, UsageAcc] = defaultdict(UsageAcc)
    by_version: dict[str, dict[int | None, UsageAcc]] = defaultdict(lambda: defaultdict(UsageAcc))
    by_origin: dict[str, OriginAcc] = defaultdict(OriginAcc)
    by_bucket: dict[date, dict[str, UsageAcc]] = defaultdict(lambda: defaultdict(UsageAcc))
    by_repository: dict[uuid.UUID | None, UsageAcc] = defaultdict(UsageAcc)
    repository_projects: dict[uuid.UUID, uuid.UUID] = {}
    identity: dict[str, tuple[uuid.UUID | None, uuid.UUID, str, bool]] = {}
    for row in rows:
        key = AgentKey.of(row.agent_id, row.project_id, row.agent_name, row.source)
        is_deleted = row.agent_id is None and row.source != UsageSource.BACKEND
        identity.setdefault(key, (row.agent_id, row.project_id, row.agent_name, is_deleted))
        totals.add(row)
        by_repository[row.repository_id].add(row)
        if row.repository_id is not None:
            repository_projects[row.repository_id] = row.project_id
        by_agent[key].add(row)
        by_origin[key].add(row)
        by_version[key][row.agent_version].add(row)
        local_day = _utc(row.occurred_at).astimezone(tz).date()
        by_bucket[bucket_start(local_day, granularity)][key].add(row)

    projects, agent_info = await _names(
        session, {p for _, p, _, _ in identity.values()}, {a for a, _, _, _ in identity.values() if a is not None}
    )
    agents: list[UsageAgentRow] = []
    for key, acc in by_agent.items():
        agent_id, pid, name, deleted = identity[key]
        resolved_name, resolved_pid, resolved_pname, is_global = _resolve_agent_identity(
            agent_id, pid, name, projects, agent_info, project_id
        )
        agents.append(
            UsageAgentRow(
                key=key,
                agent_id=agent_id,
                name=resolved_name,
                project_id=resolved_pid,
                project_name=resolved_pname,
                is_global=is_global,
                deleted=deleted,
                cost_usd=_money(acc.cost),
                tokens=acc.token_totals(),
                runs=acc.runs,
                avg_cost_per_run=_ratio(acc.cost, acc.with_cost),
                avg_duration_ms=round(sum(acc.duration) / len(acc.duration)) if acc.duration else None,
                avg_num_turns=round(sum(acc.turns) / len(acc.turns), 1) if acc.turns else None,
                no_data_runs=acc.no_data,
                versions=[
                    UsageAgentVersion(version=version, runs=v.runs, avg_cost_per_run=_ratio(v.cost, v.with_cost))
                    for version, v in sorted(by_version[key].items(), key=lambda item: -(item[0] or 0))
                    if v.runs
                ],
                origin_split=by_origin[key].totals(),
            )
        )
    agents.sort(key=lambda r: (r.cost_usd is None, -(r.cost_usd or 0), -r.tokens.total, r.name))

    ranked = [r.key for r in agents if r.runs]
    if not any(r.cost_usd for r in agents):
        ranked.sort(key=lambda k: -by_agent[k].total_tokens)
    top = ranked[:TOP_SERIES]
    series_keys = top + ([OTHERS] if len(ranked) > TOP_SERIES else [])
    buckets: list[UsageBucket] = []
    current = bucket_start(date_from, granularity)
    while current <= date_to:
        costs: dict[str, Decimal] = defaultdict(Decimal)
        tokens: dict[str, int] = defaultdict(int)
        for key, acc in by_bucket.get(current, {}).items():
            if not acc.runs:
                continue
            series = key if key in top else OTHERS
            if acc.cost is not None:
                costs[series] += acc.cost
            tokens[series] += acc.total_tokens
        buckets.append(
            UsageBucket(start=current, cost_usd={k: round(float(v), 6) for k, v in costs.items()}, tokens=dict(tokens))
        )
        current = _next_bucket(current, granularity)

    models: dict[str, list[Any]] = {}
    all_sources: set[str] = set()
    for m in model_rows:
        entry = models.setdefault(m.model, [None, [0, 0, 0, 0], set()])
        if m.cost_usd is not None:
            entry[0] = (entry[0] or Decimal(0)) + m.cost_usd
            entry[2].add(m.cost_source)
            all_sources.add(m.cost_source)
        for i, name in enumerate(TOKEN_FIELDS):
            entry[1][i] += getattr(m, name)
    model_list = [
        UsageModelRow(model=name, cost_usd=_money(cost), tokens=_token_totals(tokens), cost_source=_cost_source(sources))
        for name, (cost, tokens, sources) in models.items()
    ]
    model_list.sort(key=lambda r: (r.cost_usd is None, -(r.cost_usd or 0), -r.tokens.total, r.model))

    return UsageSummaryRead(
        data_since=_utc(data_since) if data_since is not None else None,
        range=UsageRange(from_=date_from, to=date_to, tz=tz_name, granularity=granularity),
        totals=UsageTotals(
            cost_usd=_money(totals.cost),
            tokens=totals.token_totals(),
            runs=totals.runs,
            runs_with_cost=totals.with_cost,
            avg_cost_per_run=_ratio(totals.cost, totals.with_cost),
            no_data_runs=totals.no_data,
            mixed_cost_sources={COST_CLI, COST_CALCULATED} <= all_sources,
        ),
        series=UsageSeries(series_keys=series_keys, buckets=buckets),
        agents=agents,
        models=model_list,
        by_repository=await _repository_rows(session, by_repository, repository_projects),
        origin_since=await origin_since(session, project_id),
    )


@dataclass
class EpicUsageGroups:
    """An epic's usage summed per repository link (None: the project level) and in total."""

    total: UsageAcc
    by_repository: dict[uuid.UUID | None, UsageAcc]
    projects_of: dict[uuid.UUID, uuid.UUID]


async def epic_usage_groups(
    session: AsyncSession, epic_id: uuid.UUID, repository: RepositoryFilter = None
) -> EpicUsageGroups:
    """One aggregate query: the epic's records per repository. Every record counts as a run (none included), and
    `no_data` counts those without a cost; their tokens are summed, their US$ is not."""
    conditions = [UsageRecord.epic_id == epic_id]
    if (repository_condition := _repository_condition(repository)) is not None:
        conditions.append(repository_condition)
    sums = [func.coalesce(func.sum(getattr(UsageRecord, name)), 0) for name in TOKEN_FIELDS]
    grouped = (
        await session.execute(
            select(
                UsageRecord.repository_id,
                UsageRecord.project_id,
                func.count(UsageRecord.id),
                func.count(UsageRecord.id).filter(UsageRecord.cost_usd.is_(None)),
                func.sum(UsageRecord.cost_usd),
                *sums,
            )
            .where(*conditions)
            .group_by(UsageRecord.repository_id, UsageRecord.project_id)
        )
    ).all()
    groups = EpicUsageGroups(total=UsageAcc(), by_repository=defaultdict(UsageAcc), projects_of={})
    for repo_id, project_id, runs, no_data, cost, *tokens in grouped:
        amount = None if cost is None else Decimal(str(cost))
        for acc in (groups.total, groups.by_repository[repo_id]):
            acc.runs += runs
            acc.no_data += no_data
            if amount is not None:
                acc.cost = (acc.cost or Decimal(0)) + amount
            for i, value in enumerate(tokens):
                acc.tokens[i] += int(value)
        if repo_id is not None:
            groups.projects_of[repo_id] = project_id
    return groups


async def epic_usage(session: AsyncSession, epic_id: uuid.UUID, repository_id: str | None = None) -> EpicUsageRead:
    """Total consumption of an epic over its whole history, and its share per repository (D18).

    `repository_id` narrows it to one link or to the project level (`none`). `no_data_runs` counts the records
    without a cost (no data or partial): their tokens are summed, their US$ is not."""
    groups = await epic_usage_groups(session, epic_id, parse_repository(repository_id))
    return EpicUsageRead(
        cost_usd=_money(groups.total.cost) or 0.0,
        tokens=groups.total.token_totals(),
        runs=groups.total.runs,
        no_data_runs=groups.total.no_data,
        by_repository=await _repository_rows(session, groups.by_repository, groups.projects_of),
    )


async def list_agent_options(session: AsyncSession, project_id: uuid.UUID | None = None) -> list[UsageAgentOption]:
    """Agents with any usage record, of all time: the dashboard's agent filter."""
    query = select(UsageRecord.agent_id, UsageRecord.project_id, UsageRecord.agent_name, UsageRecord.source).distinct()
    if project_id is not None:
        query = query.where(UsageRecord.project_id == project_id)
    seen: dict[str, tuple[uuid.UUID | None, uuid.UUID, str, bool]] = {}
    for agent_id, pid, name, source in (await session.execute(query)).all():
        is_deleted = agent_id is None and source != UsageSource.BACKEND
        seen.setdefault(AgentKey.of(agent_id, pid, name, source), (agent_id, pid, name, is_deleted))
    projects, agent_info = await _names(
        session, {p for _, p, _, _ in seen.values()}, {a for a, _, _, _ in seen.values() if a is not None}
    )
    options: list[UsageAgentOption] = []
    for key, (agent_id, pid, name, deleted) in seen.items():
        resolved_name, resolved_pid, resolved_pname, is_global = _resolve_agent_identity(
            agent_id, pid, name, projects, agent_info, project_id
        )
        options.append(
            UsageAgentOption(
                key=key,
                name=resolved_name,
                project_id=resolved_pid,
                project_name=resolved_pname,
                is_global=is_global,
                deleted=deleted,
            )
        )
    return sorted(options, key=lambda o: (o.project_name is not None, (o.project_name or "").lower(), o.name.lower(), o.key))


# ---------- agent calls of a project (registro de chamadas, D7) ----------


def _call_read(record: UsageRecord) -> dict[str, Any]:
    data = {name: getattr(record, name) for name in AgentCallRead.model_fields if name not in ("tokens", "cost_usd")}
    data["tokens"] = _token_totals([getattr(record, name) for name in TOKEN_FIELDS])
    data["cost_usd"] = _money(record.cost_usd)
    data["occurred_at"] = _utc(record.occurred_at)
    return data


def _call_order(sort: CallSort, order: SortOrder) -> list[Any]:
    """Calls without a value (no cost, no steps) come last in both directions; ties fall to date, then id."""
    expression: Any = {
        "cost": UsageRecord.cost_usd,
        "tokens": UsageRecord.input_tokens + UsageRecord.output_tokens + UsageRecord.cache_read_tokens
        + UsageRecord.cache_write_tokens,
        "steps": UsageRecord.steps_count,
        "date": UsageRecord.occurred_at,
    }[sort]
    primary = expression.asc() if order == "asc" else expression.desc()
    return [primary.nulls_last(), UsageRecord.occurred_at.desc(), UsageRecord.id]


async def list_calls(
    session: AsyncSession,
    project_id: uuid.UUID,
    *,
    date_from: date,
    date_to: date,
    tz_name: str,
    agent: str | None = None,
    stage_kind: str | None = None,
    stage_key: str | None = None,
    statuses: Sequence[str] | None = None,
    states: Sequence[UsageState] | None = None,
    repository_id: str | None = None,
    sort: CallSort = "cost",
    order: SortOrder = "desc",
    limit: int = 50,
    offset: int = 0,
) -> AgentCallPage:
    """The project's calls in a range of local days, filtered, sorted and paged (CA-01, CA-02).

    `steps_since` looks at the whole project: filters and paging do not move it."""
    tz, agent_key, _ = parse_query(date_from, date_to, tz_name, agent)
    repository = parse_repository(repository_id)
    start, end = local_day_range(date_from, date_to, tz)
    conditions = _filters(start, end, project_id, agent_key, None, statuses, repository=repository)
    if stage_kind is not None:
        conditions.append(UsageRecord.stage_kind == stage_kind)
    if stage_key is not None:
        conditions.append(UsageRecord.stage_key == stage_key)
    if states:
        conditions.append(UsageRecord.state.in_(states))
    total = await session.scalar(select(func.count()).select_from(UsageRecord).where(*conditions)) or 0
    records = await session.scalars(
        select(UsageRecord).where(*conditions).order_by(*_call_order(sort, order)).limit(limit).offset(offset)
    )
    steps_since = await session.scalar(
        select(func.min(UsageRecord.occurred_at)).where(
            UsageRecord.project_id == project_id, UsageRecord.steps_reported.is_(True)
        )
    )
    return AgentCallPage(
        items=[AgentCallRead.model_validate(_call_read(record)) for record in records],
        total=total,
        limit=limit,
        offset=offset,
        steps_since=_utc(steps_since) if steps_since is not None else None,
    )


async def get_call(session: AsyncSession, project_id: uuid.UUID, call_id: uuid.UUID) -> AgentCallDetail:
    """One call with its steps in order; a call of another project is a 404."""
    record = await session.scalar(
        select(UsageRecord)
        .where(UsageRecord.id == call_id, UsageRecord.project_id == project_id)
        .options(selectinload(UsageRecord.models))
    )
    if record is None:
        raise NotFoundError("Call not found")
    steps = list(
        await session.scalars(
            select(UsageRecordStep)
            .where(UsageRecordStep.usage_record_id == record.id)
            .order_by(UsageRecordStep.position)
        )
    )
    return AgentCallDetail(
        **_call_read(record),
        models=[RunModelUsageRead.model_validate(model) for model in record.models],
        steps=[
            AgentCallStepRead(
                position=step.position,
                model=step.model,
                tokens=_token_totals([getattr(step, name) for name in TOKEN_FIELDS]),
                text_chars=step.text_chars,
                tools=[AgentCallStepTool(name=tool["name"], target=tool.get("target")) for tool in step.tools],
                # A call whose origin was not reported is unidentified as a whole, whatever its steps hold (D13).
                origin=step.origin if record.origin_reported else None,
                tokens_reported=any(getattr(step, name) > 0 for name in TOKEN_FIELDS),
            )
            for step in steps
        ],
        origin_split=_origin_split(record, steps),
    )


def _origin_split(record: UsageRecord, steps: Sequence[UsageRecordStep]) -> OriginSplit | None:
    """The per-origin summary of a call (epic f8e061c6, D5): null without per-step detail or without steps (D12).

    A reported call reads the counters stored when it was recorded; an unreported one sums its steps into the
    unidentified bucket, which may not add up to the call's total (the steps can be capped)."""
    if not record.steps_reported or not steps:
        return None
    partial = (record.steps_count or 0) >= MAX_RUN_STEPS
    if record.origin_reported:
        return OriginSplit(
            reported=True,
            partial=partial,
            main=_origin_bucket(record, "main"),
            subagent=_origin_bucket(record, "subagent"),
            unidentified=None,
        )
    return OriginSplit(
        reported=False,
        partial=partial,
        main=None,
        subagent=None,
        unidentified=OriginBucket(
            steps=len(steps),
            tokens=_token_totals([sum(getattr(step, name) for step in steps) for name in TOKEN_FIELDS]),
        ),
    )


def _origin_bucket(record: UsageRecord, side: str) -> OriginBucket:
    return OriginBucket(
        steps=getattr(record, f"{side}_steps") or 0,
        tokens=_token_totals([getattr(record, f"{side}_{name}") or 0 for name in TOKEN_FIELDS]),
    )
