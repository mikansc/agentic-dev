"""Usage dashboard and per-run usage (feature 020, contracts/usage-api.md)."""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import UsageState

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


class EpicUsageRead(BaseModel):
    """All the consumption of one epic, over its whole history (Discover, card generation and cards)."""

    cost_usd: float
    tokens: TokenTotals
    runs: int
    no_data_runs: int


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


class UsageAgentRow(BaseModel):
    key: str
    agent_id: uuid.UUID | None
    name: str
    project_id: uuid.UUID
    project_name: str
    deleted: bool
    cost_usd: float | None
    tokens: TokenTotals
    runs: int
    avg_cost_per_run: float | None
    avg_duration_ms: int | None
    avg_num_turns: float | None
    no_data_runs: int
    versions: list[UsageAgentVersion]


class UsageModelRow(BaseModel):
    model: str
    cost_usd: float | None
    tokens: TokenTotals


class UsageSummaryRead(BaseModel):
    data_since: datetime | None
    range: UsageRange
    totals: UsageTotals
    series: UsageSeries
    agents: list[UsageAgentRow]
    models: list[UsageModelRow]


class UsageAgentOption(BaseModel):
    key: str
    name: str
    project_id: uuid.UUID
    project_name: str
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
