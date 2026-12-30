import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    ValidationError,
    field_validator,
    model_serializer,
    model_validator,
)
from sqlalchemy import inspect as sa_inspect

from app.models.enums import AgentRunOutcome, AgentRunStatus, ModelHarness, PipelineScope
from app.schemas.context_manifest import ContextManifest
from app.schemas.context_validation import ManifestWarning
from app.schemas.handoff import STANDARD_FIELDS
from app.schemas.model_catalog import ModelRef
from app.schemas.usage import RunUsageRead
from app.services.fallback_errors import FallbackReasonCode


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


TAG_IDS_MAX = 20


def _unique_tag_ids(tag_ids: list[uuid.UUID]) -> list[uuid.UUID]:
    if len(set(tag_ids)) != len(tag_ids):
        raise ValueError("tag_ids must not repeat")
    if len(tag_ids) > TAG_IDS_MAX:
        raise ValueError(f"at most {TAG_IDS_MAX} tags per agent")
    return tag_ids


def _unique_actions(actions: list[str]) -> list[str]:
    """The selection as stored: trimmed, without repeats and in alphabetical order (epic 1cc2aba3, D9)."""
    return sorted({a.strip() for a in actions if a.strip()})


# ---------- catalog ----------


class AgentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=200)
    description: str = ""
    model_id: uuid.UUID | None = None
    prompt: str
    skills: list[str] = Field(default_factory=list)
    # Operations of the MCP catalog the agent may call; checked against the catalog by the service (D4).
    actions: list[str] = Field(default_factory=list)
    # Actions of a partial group switched off on purpose; the service drops unknown names and those in `actions` (D1).
    declined_actions: list[str] = Field(default_factory=list)
    command: str | None = None
    can_write: bool = False
    # One of the model's `available_efforts`; `None` means the agent runs without an explicit effort (D2).
    effort: str | None = None
    # Optional single fallback model (any CLI harness) and its reasoning effort (epic f80aaa16, D1).
    fallback_model_id: uuid.UUID | None = None
    fallback_effort: str | None = None
    # Omitted: the service applies the RF-02 default (epic 04edd5a0, D1).
    context_manifest: ContextManifest | None = None
    is_global: bool = False
    # Organizational tags of the global catalog; existence is checked by the service (epic b88e5fc2, D4).
    tag_ids: list[uuid.UUID] = Field(default_factory=list)

    strip_text = field_validator("name", "prompt")(_strip_required)
    clean_skills = field_validator("skills")(_unique_skills)
    clean_actions = field_validator("actions")(_unique_actions)
    clean_declined_actions = field_validator("declined_actions")(_unique_actions)
    check_tag_ids = field_validator("tag_ids")(_unique_tag_ids)
    normalize_command = field_validator("command")(_blank_to_none)


class AgentUpdate(BaseModel):
    """Partial update: only the fields sent are changed."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=200)
    description: str | None = None
    model_id: uuid.UUID | None = None
    prompt: str | None = None
    skills: list[str] | None = None
    actions: list[str] | None = None
    declined_actions: list[str] | None = None
    command: str | None = None
    can_write: bool | None = None
    # Accepted as null to clear the effort (D2).
    effort: str | None = None
    # Accepted as null to clear the fallback model or effort (epic f80aaa16, D1).
    fallback_model_id: uuid.UUID | None = None
    fallback_effort: str | None = None
    # Omitted keeps the current manifest; null is rejected.
    context_manifest: ContextManifest | None = None
    is_global: bool | None = None
    # Omitted keeps the current tags; a list replaces them (`[]` clears); null is rejected.
    tag_ids: list[uuid.UUID] | None = None

    @field_validator("tag_ids")
    @classmethod
    def _tag_ids(cls, value: list[uuid.UUID] | None) -> list[uuid.UUID]:
        if value is None:
            raise ValueError("must not be null")
        return _unique_tag_ids(value)

    @field_validator("context_manifest")
    @classmethod
    def _manifest(cls, value: ContextManifest | None) -> ContextManifest:
        if value is None:
            raise ValueError("must not be null")
        return value

    @field_validator("name", "prompt")
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        return None if value is None else _strip_required(value)

    @field_validator("skills")
    @classmethod
    def _skills(cls, value: list[str] | None) -> list[str] | None:
        return None if value is None else _unique_skills(value)

    @field_validator("actions")
    @classmethod
    def _actions(cls, value: list[str] | None) -> list[str] | None:
        return None if value is None else _unique_actions(value)

    @field_validator("declined_actions")
    @classmethod
    def _declined_actions(cls, value: list[str] | None) -> list[str] | None:
        return None if value is None else _unique_actions(value)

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


class AgentTagRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    color: str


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
    actions: list[str]
    declined_actions: list[str]
    command: str | None
    can_write: bool
    effort: str | None
    fallback_model_id: uuid.UUID | None
    fallback_model: ModelRef | None
    fallback_effort: str | None
    # Read only: written by the rollout, never by the API (epic 1cc2aba3, D12).
    rollout_summary: dict[str, Any] | None = None
    # NULL for agents saved before migration 0067. Returned as stored, not revalidated: a manifest saved under
    # looser limits must not turn listing and detail into a 500 if the contract tightens; strictness is on input.
    context_manifest: dict[str, Any] | None = None
    tags: list[AgentTagRef] = Field(default_factory=list)
    version: int
    usage_count: int = 0
    created_at: datetime
    updated_at: datetime


class AgentDetail(AgentRead):
    usages: list[Usage] = Field(default_factory=list)
    # Skills the agent's latest run of the current version in the project reported as `skill_not_found`; empty
    # once that run no longer warns of them (epic 1cc2aba3, D11).
    skills_not_found: list[str] = Field(default_factory=list)
    # Non-blocking manifest alerts (epic 04edd5a0, D20).
    warnings: list[ManifestWarning] = Field(default_factory=list)


# ---------- pipeline steps ----------


class AgentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    model: ModelRef | None
    skills: list[str]
    actions: list[str] = Field(default_factory=list)
    can_write: bool
    is_global: bool = False
    context_manifest: dict[str, Any] | None = None


class StepWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id: uuid.UUID
    # Accepted (and ignored) so clients can send back what they read.
    agent: dict[str, Any] | None = None
    # Same for the read-only manifest alerts (epic 04edd5a0, D20).
    warnings: list[Any] | None = None


class StepRead(BaseModel):
    agent_id: uuid.UUID
    agent: AgentSummary
    # Non-blocking manifest alerts of this step (epic 04edd5a0, D20).
    warnings: list[ManifestWarning] = Field(default_factory=list)


class FallbackSpec(BaseModel):
    """The agent's fallback model as dispatched with a card step (protocol v17, epic f80aaa16, D2).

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
    # v23 (epic 04edd5a0, D5, D10): the run this step becomes (set when the dispatch creates its runs), the agent's
    # context manifest and whether the step delivers a handoff (its manifest has a `produce`, or it closes a producing
    # column); the Runner builds the delivery instruction from them. Card jobs only.
    agent_run_id: uuid.UUID | None = None
    context_manifest: dict[str, Any] | None = None
    produces: bool = False
    # Provider credentials resolved at send time (perfis de provedor, D4): never part of the persisted
    # `agent_snapshot` (`Agent.snapshot()` does not carry it), hidden from repr and omitted from the wire when unset.
    agent_env: dict[str, str] | None = Field(default=None, repr=False)
    # Protocol v17 (epic f80aaa16, D2): only card jobs carry it (`step_specs(..., include_fallback=True)` in
    # `_send_card_job`); epic, discover and card generation steps never do. Omitted from the wire when unset.
    fallback: FallbackSpec | None = None
    # Protocol v19 (epic 1cc2aba3, D5, D12): only card jobs carry them (`step_specs(..., restrict=True)`). `actions`
    # is what the agent selected (the runner reads it to tell an empty selection); `denied_actions` is the catalog
    # minus it, blocked operations included. All three are omitted from the wire when `restricted` is false.
    restricted: bool = False
    actions: list[str] = Field(default_factory=list)
    denied_actions: list[str] = Field(default_factory=list)

    @model_serializer(mode="wrap")
    def _omit_unset_agent_env(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if data.get("agent_env") is None:
            data.pop("agent_env", None)
        if data.get("fallback") is None:
            data.pop("fallback", None)
        if not data.get("restricted"):
            for key in ("restricted", "actions", "denied_actions"):
                data.pop(key, None)
        return data


# ---------- runs ----------


class RunWarning(BaseModel):
    # `skill_not_found`: a skill listed in the agent's registration exists nowhere the runner looked; `detail`
    # is its name. The step does not fail (epic 1cc2aba3, D7). `tool_flags_missing`: the runner's command has no
    # `{tool_flags}`, so the actions and skills were not applied (D11).
    # The Literal lists exactly contracts/run-warning-codes.json (tests/test_run_warning_contract.py); `| str`
    # keeps the warnings stored before a code existed readable.
    code: Literal[
        "write_attempt", "chain_input_truncated", "permission_denied", "handoff_truncated", "handoff_retried",
        "handoff_unparsed", "handoff_normalized", "handoff_system_refs_failed", "handoff_refs_discarded",
        "handoff_note_truncated", "handoff_extra_truncated", "handoff_extra_ignored", "envelope_normalized",
        "skill_not_found", "tool_flags_missing", "effort_ignored", "agent_status_invalid",
    ] | str
    detail: str = ""
    # v19: why the warning was raised, when the runner says so. Omitted from the dump when absent, so the
    # warnings stored and sent before v19 keep their exact shape.
    reason: str | None = None

    @model_serializer(mode="wrap")
    def _omit_empty_reason(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if data.get("reason") is None:
            data.pop("reason", None)
        return data


class ConsumedHandoffRead(BaseModel):
    """The handoff version a run received (feature 027)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    column_key: str
    version: int


FallbackStatus = Literal[
    "success", "failed", "cancelled", "unavailable_harness", "profile_unavailable", "outdated_runner"
]


class FallbackInfo(BaseModel):
    """`agent_runs.fallback_info` (epic f80aaa16, D5/D10): what the step's single fallback did and why the primary
    failed, in fixed enums so operational queries can group on them. `primary_usage_record_id` is the primary
    attempt's call (attempt 1); the primary's logs live apart in `fallback_primary_logs`, read on demand."""

    model_config = ConfigDict(extra="ignore")

    status: FallbackStatus
    reason_code: FallbackReasonCode | None = None
    reason_summary: str | None = None
    # The fallback model, as dispatched.
    model: str | None = None
    title: str | None = None
    harness: str | None = None
    effort: str | None = None
    error: str | None = None
    # The primary model, as it failed.
    primary_model: str | None = None
    primary_harness: str | None = None
    primary_effort: str | None = None
    primary_error: str | None = None
    primary_usage_record_id: uuid.UUID | None = None
    # Whether `GET /cards/{card_id}/runs/{run_id}/fallback-logs` has the primary's logs, and if they were cut.
    primary_logs_available: bool = False
    primary_logs_truncated: bool = False


class AgentRunFallbackRead(FallbackInfo):
    """The fallback of a run as shown with it; `primary_usage` only when the query loaded the run's usages."""

    primary_usage: RunUsageRead | None = None


class FallbackLogsRead(BaseModel):
    """On-demand logs of a run's failed primary attempt (epic f80aaa16, D5)."""

    logs: str
    truncated: bool = False


class RunContextSourceRead(BaseModel):
    """A handoff version the run's context drew from (epic 04edd5a0, D9)."""

    model_config = ConfigDict(extra="ignore")

    handoff_id: uuid.UUID | None = None
    agent_name: str | None = None
    agent_version: int | None = None
    seq: int | None = None
    column_key: str | None = None


class RunContextFieldsReport(BaseModel):
    """Fields of the variable context: received, missing (expected by the manifest, or not) and cut."""

    received: list[str] = []
    # Sections the consumer's manifest expected and the composition lacked (`context_section_missing`).
    missing: list[str] = []
    # Standard sections neither received nor expected: absent without the manifest asking for them.
    missing_unexpected: list[str] = []
    # Whether the composition was cut to fit the cap; the detail is in the `context_truncated` warning.
    truncated: bool = False


class RunContextWarningRead(BaseModel):
    model_config = ConfigDict(extra="ignore")

    code: str
    detail: str = ""
    section: str | None = None


class RunContextSummaryRead(BaseModel):
    """What a run received, without the text (listing): origins, fields, size and warnings (D9)."""

    consumed: list[RunContextSourceRead] = []
    fields_report: RunContextFieldsReport = RunContextFieldsReport()
    warnings: list[RunContextWarningRead] = []
    total_chars: int = 0
    recorded_at: datetime | None = None

    @classmethod
    def from_record(cls, record: Any) -> "RunContextSummaryRead":
        """Reads an `AgentRunContext` row; its `text` is never touched, so a deferred one stays unloaded."""
        raw = record.fields if isinstance(record.fields, dict) else {}
        received = [str(name) for name in raw.get("received") or []]
        missing = [str(name) for name in raw.get("missing") or []]
        standard = [name for name in STANDARD_FIELDS if name not in received and name not in missing]
        return cls(
            consumed=[RunContextSourceRead.model_validate(s) for s in record.sources or [] if isinstance(s, dict)],
            fields_report=RunContextFieldsReport(
                received=received,
                missing=missing,
                missing_unexpected=standard,
                truncated=bool(raw.get("truncated")),
            ),
            warnings=[RunContextWarningRead.model_validate(w) for w in record.warnings or [] if isinstance(w, dict)],
            total_chars=record.chars or 0,
            recorded_at=record.created_at,
        )


class RunContextRead(RunContextSummaryRead):
    """The detail of a run's context: the summary plus the exact text of the variable context."""

    context_text: str = ""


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
    # Usage of the effective attempt (feature 020; the fallback's when it ran, epic f80aaa16 D5): only when the
    # query loaded the run's usages, else None.
    usage: RunUsageRead | None = None
    # The call recorded for this run (registro de chamadas, D7); derived from `usage`, so None when it is not loaded.
    usage_record_id: uuid.UUID | None = None
    # Feature 027: only when the query loaded it, else None.
    consumed_handoff: ConsumedHandoffRead | None = None
    # Epic f80aaa16 (D5): only for a step whose fallback was triggered. Never carries the primary's logs.
    fallback: AgentRunFallbackRead | None = None
    # Epic 04edd5a0 (D9): the context the run received, without its text; only when the query loaded it, and None for
    # runs without a registry. The text comes from `GET /cards/{card_id}/runs/{run_id}/context`.
    context: RunContextSummaryRead | None = None

    @model_validator(mode="before")
    @classmethod
    def _usage_if_loaded(cls, data: Any) -> Any:
        """`AgentRun.usages`/`consumed_handoff` never load implicitly (lazy="raise") and `board` is joined by the
        queries: read each one only when already loaded, so a plain validation never triggers a lazy load."""
        if isinstance(data, dict) or not hasattr(data, "__mapper__"):
            return data
        unloaded = sa_inspect(data).unloaded
        derived = ("usage", "usage_record_id", "board_prefix", "board_name", "fallback", "context")
        values = {
            name: None if name in unloaded else getattr(data, name) for name in cls.model_fields if name not in derived
        }
        usages = [] if "usages" in unloaded else list(data.usages)
        effective = usages[-1] if usages else None
        values["usage"] = effective
        values["usage_record_id"] = None if effective is None else effective.id
        info = None if "fallback_info" in unloaded else data.fallback_info
        record = None if "context" in unloaded else data.context
        values["context"] = None if record is None else RunContextSummaryRead.from_record(record)
        values["fallback"] = _fallback_read(info, None if "usages" in unloaded else usages)
        # The board's readable identity (D8): derived from the joined relation, never from the card's current board.
        board = None if "board" in unloaded else data.board
        values["board_prefix"] = board.prefix if board is not None else None
        values["board_name"] = board.name if board is not None else None
        return values


def _fallback_read(info: Any, usages: list[Any] | None) -> AgentRunFallbackRead | None:
    """The run's `fallback_info` as read, with the primary attempt's usage when `usages` were loaded.

    A malformed row is shown as no fallback rather than failing the whole listing."""
    if not isinstance(info, dict):
        return None
    try:
        fallback = AgentRunFallbackRead.model_validate(info)
    except ValidationError:
        return None
    if usages is not None and fallback.primary_usage_record_id is not None:
        primary = next((u for u in usages if u.id == fallback.primary_usage_record_id), None)
        if primary is not None:
            fallback.primary_usage = RunUsageRead.model_validate(primary)
    return fallback
