import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    field_validator,
    model_serializer,
    model_validator,
)
from sqlalchemy import inspect as sa_inspect

from app.models.enums import AgentRunOutcome, AgentRunStatus, ModelHarness, PipelineScope
from app.schemas.model_catalog import ModelRef
from app.schemas.usage import RunUsageRead


def _strip_required(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("must not be blank")
    return value


def _blank_to_none(value: str | None) -> str | None:
    if value is None:
        return None
    return value if value.strip() else None


def _unique_skills(skills: list[str]) -> list[str]:
    cleaned = [s.strip() for s in skills if s.strip()]
    if len(set(cleaned)) != len(cleaned):
        raise ValueError("skills must not repeat")
    if any(len(s) > 200 for s in cleaned):
        raise ValueError("skill names are limited to 200 characters")
    return cleaned


# ---------- catalog ----------


class AgentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=200)
    description: str = ""
    model_id: uuid.UUID | None = None
    prompt: str
    skills: list[str] = Field(default_factory=list)
    command: str | None = None
    can_write: bool = False
    # One of the model's `available_efforts`; `None` means the agent runs without an explicit effort (D2).
    effort: str | None = None
    # Optional single fallback model (any CLI harness) and its reasoning effort (epic f80aaa16, D1).
    fallback_model_id: uuid.UUID | None = None
    fallback_effort: str | None = None
    is_global: bool = False

    strip_text = field_validator("name", "prompt")(_strip_required)
    clean_skills = field_validator("skills")(_unique_skills)
    normalize_command = field_validator("command")(_blank_to_none)


class AgentUpdate(BaseModel):
    """Partial update: only the fields sent are changed."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=200)
    description: str | None = None
    model_id: uuid.UUID | None = None
    prompt: str | None = None
    skills: list[str] | None = None
    command: str | None = None
    can_write: bool | None = None
    # Accepted as null to clear the effort (D2).
    effort: str | None = None
    # Accepted as null to clear the fallback model or effort (epic f80aaa16, D1).
    fallback_model_id: uuid.UUID | None = None
    fallback_effort: str | None = None
    is_global: bool | None = None

    @field_validator("name", "prompt")
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        return None if value is None else _strip_required(value)

    @field_validator("skills")
    @classmethod
    def _skills(cls, value: list[str] | None) -> list[str] | None:
        return None if value is None else _unique_skills(value)

    normalize_command = field_validator("command")(_blank_to_none)


class Usage(BaseModel):
    project_id: uuid.UUID
    project_name: str
    scope: PipelineScope
    target: str
    # Column name for column pipelines, the scope's label for project-level ones.
    target_name: str
    position: int
    # Board of a column usage (feature 026); None for the project-level scopes.
    board_id: uuid.UUID | None = None
    board_prefix: str | None = None
    board_name: str | None = None


class AgentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID | None
    is_global: bool
    name: str
    description: str
    model_id: uuid.UUID | None
    model: ModelRef | None
    prompt: str
    skills: list[str]
    command: str | None
    can_write: bool
    effort: str | None
    fallback_model_id: uuid.UUID | None
    fallback_model: ModelRef | None
    fallback_effort: str | None
    version: int
    usage_count: int = 0
    created_at: datetime
    updated_at: datetime


class AgentDetail(AgentRead):
    usages: list[Usage] = Field(default_factory=list)


# ---------- pipeline steps ----------


class AgentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    model: ModelRef | None
    skills: list[str]
    can_write: bool
    is_global: bool = False


class StepWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id: uuid.UUID
    chain_previous: bool = False
    # Accepted (and ignored) so clients can send back what they read.
    agent: dict[str, Any] | None = None


class StepRead(BaseModel):
    agent_id: uuid.UUID
    chain_previous: bool
    agent: AgentSummary


class FallbackSpec(BaseModel):
    """The agent's fallback model as dispatched with a card step (protocol v16, epic f80aaa16, D2).

    The runner tries it once, in the same slot and job, only when the primary attempt fails for an eligible
    reason (D3). `profile_unavailable` marks a fallback whose provider profile could not be decrypted at send
    time: the card still starts, and the step only fails on it if the primary fails for an eligible reason.
    """

    model: str
    title: str | None = None
    harness: str = ModelHarness.CLAUDE.value
    effort: str | None = None
    profile_unavailable: bool = False
    # Same rules as `StepSpec.agent_env`: never persisted, hidden from repr and omitted from the wire when unset.
    agent_env: dict[str, str] | None = Field(default=None, repr=False)

    @model_serializer(mode="wrap")
    def _omit_unset_agent_env(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if data.get("agent_env") is None:
            data.pop("agent_env", None)
        return data


class StepSpec(BaseModel):
    """A resolved pipeline step as dispatched to the runner: a snapshot of the agent at dispatch time."""

    step_index: int
    agent_id: uuid.UUID
    version: int
    name: str
    model: str | None = None
    harness: str = ModelHarness.CLAUDE.value
    prompt: str
    skills: list[str] = Field(default_factory=list)
    command: str | None = None
    can_write: bool = False
    # Reasoning effort snapshot (epic f075e931, D7): null when the agent uses no explicit level.
    # Additive in protocol v12: runners 9 to 11 ignore the key and run with the CLI default.
    effort: str | None = None
    chain_previous: bool = False
    # Provider credentials resolved at send time (perfis de provedor, D4): never part of the persisted
    # `agent_snapshot` (`Agent.snapshot()` does not carry it), hidden from repr and omitted from the wire when unset.
    agent_env: dict[str, str] | None = Field(default=None, repr=False)
    # Protocol v16 (epic f80aaa16, D2): only card jobs carry it (`step_specs(..., include_fallback=True)` in
    # `_send_card_job`); epic, discover and card generation steps never do. Omitted from the wire when unset.
    fallback: FallbackSpec | None = None

    @model_serializer(mode="wrap")
    def _omit_unset_agent_env(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if data.get("agent_env") is None:
            data.pop("agent_env", None)
        if data.get("fallback") is None:
            data.pop("fallback", None)
        return data


# ---------- runs ----------


class RunWarning(BaseModel):
    code: Literal[
        "write_attempt", "chain_input_truncated", "permission_denied", "handoff_truncated", "effort_ignored"
    ] | str
    detail: str = ""


class ConsumedHandoffRead(BaseModel):
    """The handoff version a run's first agent received (feature 027)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    column_key: str
    version: int


class AgentRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    job_id: uuid.UUID
    card_id: uuid.UUID | None
    epic_id: uuid.UUID | None
    # Board the run happened in (D8); all three are None for epic runs or a deleted board.
    board_id: uuid.UUID | None = None
    board_prefix: str | None = None
    board_name: str | None = None
    scope: PipelineScope
    target: str
    step_index: int
    agent_id: uuid.UUID | None
    agent_snapshot: dict[str, Any]
    chained_input: str | None
    output: str
    skills_called: list[str]
    warnings: list[RunWarning]
    status: AgentRunStatus
    isolated: bool = False
    error: str | None
    # Feature 039: the platform's outcome/reason for the run (declared verdict or derived); NULL for
    # skipped/cancelled runs and rows created before migration 0039.
    outcome: AgentRunOutcome | None = None
    outcome_reason: str | None = None
    started_at: datetime | None
    finished_at: datetime | None
    # Claude usage (feature 020): only when the query loaded it, else None.
    usage: RunUsageRead | None = None
    # The call recorded for this run (registro de chamadas, D7); derived from `usage`, so None when it is not loaded.
    usage_record_id: uuid.UUID | None = None
    # Feature 027: only when the query loaded it, else None.
    consumed_handoff: ConsumedHandoffRead | None = None

    @model_validator(mode="before")
    @classmethod
    def _usage_if_loaded(cls, data: Any) -> Any:
        """`AgentRun.usage`/`consumed_handoff` never load implicitly (lazy="raise") and `board` is joined by the
        queries: read each one only when already loaded, so a plain validation never triggers a lazy load."""
        if isinstance(data, dict) or not hasattr(data, "__mapper__"):
            return data
        unloaded = sa_inspect(data).unloaded
        values = {
            name: None if name in unloaded else getattr(data, name)
            for name in cls.model_fields
            if name not in ("usage_record_id", "board_prefix", "board_name")
        }
        values["usage_record_id"] = None if values["usage"] is None else values["usage"].id
        # The board's readable identity (D8): derived from the joined relation, never from the card's current board.
        board = None if "board" in unloaded else data.board
        values["board_prefix"] = board.prefix if board is not None else None
        values["board_name"] = board.name if board is not None else None
        return values
