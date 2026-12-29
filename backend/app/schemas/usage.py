"""Usage dashboard and per-run usage (feature 020, contracts/usage-api.md)."""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import UsageSource, UsageState, UsageTriageDecision
from app.schemas.user import UserRef

Granularity = Literal["day", "week", "month"]


class TokenTotals(BaseModel):
    input: int = 0
    output: int = 0
    cache_read: int = 0
    cache_write: int = 0
    total: int = 0


class UsageRange(BaseModel):
    from_: date = Field(serialization_alias="from")
    to: date
    tz: str
    granularity: Granularity


class UsageTotals(BaseModel):
    cost_usd: float | None
    tokens: TokenTotals
    runs: int
    runs_with_cost: int
    avg_cost_per_run: float | None
    no_data_runs: int
    # True when the summed cost mixes the CLI's estimate with prices calculated from the catalog (D8).
    mixed_cost_sources: bool = False


class UsageRepositoryRow(BaseModel):
    """The usage charged to one repository link, or to the project level (planning) when `repository_id` is null (D18).

    `label` is the link's current label; `unlinked` says the link was unlinked since."""

    repository_id: uuid.UUID | None
    label: str | None
    project_id: uuid.UUID | None
    project_name: str | None
    unlinked: bool = False
    cost_usd: float | None
    tokens: TokenTotals
    runs: int
    no_data_runs: int


class EpicUsageRead(BaseModel):
    """All the consumption of one epic, over its whole history (Discover, card generation and cards)."""

    cost_usd: float
    tokens: TokenTotals
    runs: int
    no_data_runs: int
    # Per repository of the cards, and the project level (planning) as the row without a repository (D18).
    by_repository: list[UsageRepositoryRow] = Field(default_factory=list)


class UsageBucket(BaseModel):
    start: date
    cost_usd: dict[str, float]
    tokens: dict[str, int]


class UsageSeries(BaseModel):
    series_keys: list[str]
    buckets: list[UsageBucket]


class UsageAgentVersion(BaseModel):
    version: int | None
    runs: int
    avg_cost_per_run: float | None


class OriginTotals(BaseModel):
    """The tokens of a group of calls told apart by who made them (epic f8e061c6, D5, D10).

    `main` and `subagent` sum the steps of the calls whose every step has an origin: null when the group has no such
    call (zero is real data only when there is one). `unidentified` sums the *totals* of the other calls, not their
    steps, so it may differ from what their steps add up to. Calls of the platform (`source = backend`) and calls
    without usage data are in no bucket. `partial_calls` counts the calls cut at the runner's step cap."""

    main: TokenTotals | None
    subagent: TokenTotals | None
    unidentified: TokenTotals
    unidentified_calls: int
    partial_calls: int


class UsageAgentRow(BaseModel):
    key: str
    agent_id: uuid.UUID | None
    name: str
    project_id: uuid.UUID | None
    project_name: str | None
    is_global: bool = False
    deleted: bool
    cost_usd: float | None
    tokens: TokenTotals
    runs: int
    avg_cost_per_run: float | None
    avg_duration_ms: int | None
    avg_num_turns: float | None
    no_data_runs: int
    versions: list[UsageAgentVersion]
    # Null when the row has no call that can be split: only platform calls or calls without usage data (D11).
    origin_split: OriginTotals | None = None


CostSource = Literal["cli", "calculated", "mixed"]


class UsageModelRow(BaseModel):
    model: str
    cost_usd: float | None
    tokens: TokenTotals
    # Where the cost came from; `mixed` when the range has both kinds for the model, None without a cost (D8).
    cost_source: CostSource | None = None


class UsageSummaryRead(BaseModel):
    data_since: datetime | None
    range: UsageRange
    totals: UsageTotals
    series: UsageSeries
    agents: list[UsageAgentRow]
    models: list[UsageModelRow]
    by_repository: list[UsageRepositoryRow] = Field(default_factory=list)
    # Earliest `occurred_at` among the calls with the per-origin split; None if there is none. Like `steps_since`, it
    # looks at the whole project (or every project, without a project filter): period and filters do not move it (D13).
    origin_since: datetime | None = None


class UsageAgentOption(BaseModel):
    key: str
    name: str
    project_id: uuid.UUID | None
    project_name: str | None
    is_global: bool = False
    deleted: bool


class RunModelUsageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    model: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    cost_usd: float | None


class RunUsageRead(BaseModel):
    """Usage of one agent run, shown in the card (US3)."""

    model_config = ConfigDict(from_attributes=True)

    state: UsageState
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    cost_usd: float | None
    duration_ms: int | None
    num_turns: int | None
    models: list[RunModelUsageRead]


# ---------- agent calls of a project (registro de chamadas, D7) ----------

CallSort = Literal["cost", "tokens", "steps", "date"]
SortOrder = Literal["asc", "desc"]


class AgentCallRead(BaseModel):
    """One call (usage record) in the project list."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    agent_run_id: uuid.UUID | None
    discover_turn_id: uuid.UUID | None
    retry_of_run_id: uuid.UUID | None
    source: UsageSource
    # The card's repository link; null for the project level (D18).
    repository_id: uuid.UUID | None = None
    agent_id: uuid.UUID | None
    agent_name: str
    agent_version: int | None
    stage_kind: str | None
    stage_key: str | None
    stage_label: str | None
    run_status: str
    occurred_at: datetime
    state: UsageState
    tokens: TokenTotals
    cost_usd: float | None
    duration_ms: int | None
    num_turns: int | None
    output_chars: int | None
    output_kind: str | None
    tool_signature: str | None
    # False when the call has totals only: the client shows "sem detalhe por passo".
    steps_reported: bool
    steps_count: int | None
    mechanical_steps: int | None
    tool_call_count: int | None


class AgentCallPage(BaseModel):
    items: list[AgentCallRead]
    total: int
    limit: int
    offset: int
    # Earliest `occurred_at` among the project's calls with per-step detail; None if there is none.
    steps_since: datetime | None


class AgentCallStepTool(BaseModel):
    name: str
    target: str | None = None


# Declared here, not imported from ws_messages: that module imports this one's neighbours and would close a cycle.
CallStepOrigin = Literal["main", "subagent"]


class AgentCallStepRead(BaseModel):
    position: int
    model: str | None
    tokens: TokenTotals
    text_chars: int | None
    tools: list[AgentCallStepTool]
    # Null when the origin is unknown: the whole call is then "unidentified" (epic f8e061c6, D13).
    origin: CallStepOrigin | None = None
    # False when the provider gave no counter at all (the four are zero); computed on read (epic f8e061c6, D6).
    tokens_reported: bool = True


class OriginBucket(BaseModel):
    """The steps one origin made in a call and their tokens."""

    steps: int
    tokens: TokenTotals


class OriginSplit(BaseModel):
    """Who made the steps of a call (epic f8e061c6, D5).

    `reported` is true when every step has an origin: then `main` and `subagent` are set (zero is real data) and
    `unidentified` is null. Otherwise `unidentified` holds every step and `main`/`subagent` are null. `partial` means
    the call hit the runner's step cap, so the split covers only the steps it kept."""

    reported: bool
    partial: bool
    main: OriginBucket | None
    subagent: OriginBucket | None
    unidentified: OriginBucket | None


class AgentCallDetail(AgentCallRead):
    models: list[RunModelUsageRead]
    steps: list[AgentCallStepRead]
    # Null when the call has no per-step detail.
    origin_split: OriginSplit | None = None


# ---------- candidates for savings (registro de chamadas, D8) ----------


class CandidateSignal(BaseModel):
    """One of the five savings signals of a group, with the lever it suggests."""

    key: str
    label: str
    active: bool
    # The measured value (a ratio; tokens per step for the inflated context) and the limit that turns it on.
    value: float | None
    threshold: float
    lever: str


class SignatureCount(BaseModel):
    tool_signature: str
    calls: int


class AgentCallTriageRead(BaseModel):
    """The current decision of a group: only the last one is kept (D9)."""

    decision: UsageTriageDecision
    note: str | None
    decided_by: UserRef | None
    decided_at: datetime
    # Version of the agent when the decision was made.
    agent_version: int | None


TRIAGE_NOTE_MAX = 280
# `none` ("sem decisão") is not stored: saving it removes the group's triage.
TriageDecisionInput = Literal["script", "smaller_model", "cache", "keep", "none"]


class AgentCallTriageWrite(BaseModel):
    """Identifies the group (stage + agent: by id, or by name when the agent was deleted) and its decision."""

    stage_kind: str = Field(min_length=1, max_length=32)
    stage_key: str = Field(min_length=1, max_length=100)
    agent_id: uuid.UUID | None = None
    agent_name: str = Field(min_length=1, max_length=200)
    decision: TriageDecisionInput = "none"
    note: str | None = Field(default=None, max_length=TRIAGE_NOTE_MAX)


class AgentCallGroupRead(BaseModel):
    """Calls of one agent in one stage, with their metrics and signals."""

    stage_kind: str | None
    stage_key: str | None
    stage_label: str | None
    agent_id: uuid.UUID | None
    agent_name: str
    deleted: bool
    calls: int
    # Sum of the known costs only; None when no call has a cost.
    cost_usd: float | None
    # Average over the calls that have a cost.
    avg_cost_usd: float | None
    calls_without_cost: int
    tokens: TokenTotals
    top_signatures: list[SignatureCount]
    wasted_tokens: int
    signals: list[CandidateSignal]
    triage: AgentCallTriageRead | None = None
    # The agent's version in the group's latest call differs from the one the decision was made on.
    agent_changed: bool = False
    # Null when the group has no call that can be split (D11).
    origin_split: OriginTotals | None = None


class AgentCallGroupList(BaseModel):
    items: list[AgentCallGroupRead]
    # Earliest `occurred_at` among the project's calls with the per-origin split; None if there is none (D13).
    origin_since: datetime | None = None


# ---------- handoff metrics (epic 3d19367b, D9/D10) ----------


class HandoffAgentVersions(BaseModel):
    """Handoff versions one agent recorded in a column; `agent_id` is None for human edits."""

    agent_id: uuid.UUID | None
    agent_name: str | None
    versions: int


class HandoffDiscardReason(BaseModel):
    reason: str
    count: int


class HandoffChars(BaseModel):
    """Size in characters of the handoff consumed by the runs (one sample per run, every step receives the handoff); null values without samples."""

    samples: int
    median: float | None
    p90: int | None
    max: int | None


class HandoffStepAgent(BaseModel):
    """Agent executions recorded at a `(board, column, step_index)` slot (groups copies separately)."""

    agent_id: uuid.UUID | None
    agent_name: str | None
    agent_version: int | None
    runs: int


class HandoffConsumedVersion(BaseModel):
    """A handoff version consumed by runs at a `(board, column, step_index)` slot."""

    handoff_id: str
    agent_name: str | None
    agent_version: int | None
    seq: int | None
    column_key: str | None
    count: int


class HandoffStepMetrics(BaseModel):
    """Metrics grouped by `(board_id, column_key, step_index)` for pre/post rollout comparison (epic 04edd5a0, D15)."""

    board_id: uuid.UUID | None
    column_key: str
    column_name: str
    step_index: int
    executions: int
    failures: int
    failures_per_100: float | None
    rework: int
    rework_per_card: float | None
    agents: list[HandoffStepAgent] = Field(default_factory=list)
    consumed_versions: list[HandoffConsumedVersion] = Field(default_factory=list)
    pre_rollout_chars: HandoffChars
    post_rollout_chars: HandoffChars
    missing_input_warnings: int = 0
    extras_truncated: int = 0
    handoff_invalid: int = 0
    handoff_recoveries: int = 0


class HandoffColumnMetrics(BaseModel):
    board_id: uuid.UUID | None
    column_key: str
    column_name: str
    executions: int
    failures: int
    failures_per_100: float | None
    rework: int
    rework_per_card: float | None
    versions: int
    versions_by_agent: list[HandoffAgentVersions]
    accepted_pct: float | None
    files_read_pct: float | None
    discards_by_reason: list[HandoffDiscardReason]
    retries: int
    unrecoverable: int
    consumed_chars: HandoffChars
    pre_rollout_chars: HandoffChars = Field(default_factory=lambda: HandoffChars(samples=0, median=None, p90=None, max=None))
    post_rollout_chars: HandoffChars = Field(default_factory=lambda: HandoffChars(samples=0, median=None, p90=None, max=None))
    missing_input_warnings: int = 0
    extras_truncated: int = 0
    handoff_invalid: int = 0
    handoff_recoveries: int = 0


class HandoffMetricsRead(BaseModel):
    range: UsageRange
    columns: list[HandoffColumnMetrics]
    steps: list[HandoffStepMetrics] = Field(default_factory=list)
