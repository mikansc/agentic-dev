"""Message contracts of the reverse WebSocket protocol.

Runner -> Cloud messages are parsed through `RunnerMessage` (discriminated on `type`).
Cloud -> Runner and Cloud -> browser messages are built from the remaining models.
"""

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, TypeAdapter

from app.models.enums import COLUMN_KEY_MAX, PHASE_KEY_MAX, CardStatus, LogStream
from app.schemas.agents import AgentRunRead, RunWarning, StepSpec
from app.schemas.handoff import DispatchHandoff

# Key of a phase in the project's configuration (DeliveryPhaseConfig.key).
PhaseKey = Annotated[str, Field(min_length=1, max_length=PHASE_KEY_MAX)]
ColumnKey = Annotated[str, Field(min_length=1, max_length=COLUMN_KEY_MAX)]

# Runners speaking an older protocol are refused at registration: v1 would ignore `steps`,
# v2 would ignore `previous_output` of a restarted chain (feature 016), v3 would run a
# DISCOVER_DISPATCH as a stage job (feature 019, ADR-0012), v4 would ignore the column handoff
# (feature 027, ADR-0017).
RUNNER_PROTOCOL_VERSION = 5


class _Msg(BaseModel):
    model_config = ConfigDict(extra="ignore")


# ---------- Runner -> Cloud ----------


# Usage numbers come from the agent's own output: anything invalid is dropped, never fails the run.
def _count(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
        return None
    return int(value)


def _cost(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
        return None
    return float(value)


TokenCount = Annotated[int, BeforeValidator(lambda v: _count(v) or 0)]
OptionalCount = Annotated[int | None, BeforeValidator(_count)]
CostUsd = Annotated[float | None, BeforeValidator(_cost)]


class RunModelUsage(BaseModel):
    model_config = ConfigDict(extra="ignore")

    model: str = Field(min_length=1, max_length=200)
    input_tokens: TokenCount = 0
    output_tokens: TokenCount = 0
    cache_read_tokens: TokenCount = 0
    cache_write_tokens: TokenCount = 0
    cost_usd: CostUsd = None


class RunUsage(BaseModel):
    """Claude usage of one execution, as the runner normalizes it (feature 020, contracts/runner-protocol.md).

    Absent from a FINISHED message when the agent reported nothing (custom command, older runner)."""

    model_config = ConfigDict(extra="ignore")

    state: Literal["complete", "partial"]
    input_tokens: TokenCount = 0
    output_tokens: TokenCount = 0
    cache_read_tokens: TokenCount = 0
    cache_write_tokens: TokenCount = 0
    cost_usd: CostUsd = None
    duration_ms: OptionalCount = None
    num_turns: OptionalCount = None
    models: list[RunModelUsage] = Field(default_factory=list)


class RunnerRegister(_Msg):
    type: Literal["RUNNER_REGISTER"]
    token: str
    runner_name: str = Field(min_length=1, max_length=200)
    system_info: dict[str, Any] = Field(default_factory=dict)
    protocol_version: int = 1


class Heartbeat(_Msg):
    type: Literal["HEARTBEAT"]


class JobStarted(_Msg):
    type: Literal["JOB_STARTED"]
    task_id: uuid.UUID
    job_id: uuid.UUID | None = None


class LogStreamMsg(_Msg):
    type: Literal["LOG_STREAM"]
    task_id: uuid.UUID | None = None
    job_id: uuid.UUID | None = None
    delivery_id: uuid.UUID | None = None
    phase: PhaseKey | None = None
    # Activity of a discover turn (with `job_id`), relayed to browsers as DISCOVER_LOG.
    idea_id: uuid.UUID | None = None
    stream: LogStream = LogStream.STDOUT
    chunk: str


class JobFinished(_Msg):
    type: Literal["JOB_FINISHED"]
    task_id: uuid.UUID
    job_id: uuid.UUID | None = None
    status: Literal["success", "failed", "cancelled"]
    commit_hash: str | None = None
    summary: str | None = None
    error: str | None = None


class StageFinished(_Msg):
    type: Literal["STAGE_FINISHED"]
    job_id: uuid.UUID | None = None
    delivery_id: uuid.UUID
    phase: PhaseKey
    status: Literal["success", "failed", "cancelled"]
    output: str = ""
    error: str | None = None


class DiscoverFinished(_Msg):
    type: Literal["DISCOVER_FINISHED"]
    job_id: uuid.UUID
    idea_id: uuid.UUID
    turn_id: uuid.UUID
    status: Literal["success", "failed", "cancelled"]
    # The agent's final answer, uninterpreted: the cloud parses the envelope.
    output: str = ""
    error: str | None = None
    # From the `system/init` event of the run that produced `output`; None if it never started.
    session_id: str | None = None
    # The session could not be resumed and the turn was replayed from the transcript (R3).
    session_reset: bool = False
    usage: RunUsage | None = None


class AgentRunStarted(_Msg):
    type: Literal["AGENT_RUN_STARTED"]
    job_id: uuid.UUID
    step_index: int
    started_at: datetime | None = None


class AgentRunFinished(_Msg):
    type: Literal["AGENT_RUN_FINISHED"]
    job_id: uuid.UUID
    step_index: int
    status: Literal["success", "failed", "cancelled"]
    output: str = ""
    skills_called: list[str] = Field(default_factory=list)
    warnings: list[RunWarning] = Field(default_factory=list)
    chained_input: str | None = None
    error: str | None = None
    finished_at: datetime | None = None
    usage: RunUsage | None = None
    # Feature 027: only on the last step of a producing column, status "success" — the block the runner
    # extracted and validated; the cloud validates it again before keeping it.
    handoff: dict[str, Any] | None = None


RunnerMessage = Annotated[
    RunnerRegister
    | Heartbeat
    | JobStarted
    | LogStreamMsg
    | JobFinished
    | StageFinished
    | DiscoverFinished
    | AgentRunStarted
    | AgentRunFinished,
    Field(discriminator="type"),
]
runner_message_adapter: TypeAdapter[RunnerMessage] = TypeAdapter(RunnerMessage)


# ---------- Cloud -> Runner ----------


class RunnerRegistered(_Msg):
    type: Literal["RUNNER_REGISTERED"] = "RUNNER_REGISTERED"
    runner_id: uuid.UUID
    project_id: uuid.UUID
    heartbeat_interval_seconds: float


class JobDispatch(_Msg):
    type: Literal["JOB_DISPATCH"] = "JOB_DISPATCH"
    task_id: uuid.UUID
    job_id: uuid.UUID
    # None for standalone cards; the runner does not read it for card jobs.
    delivery_id: uuid.UUID | None = None
    # Key of the card's column on its board; the names are optional for the runner, which
    # falls back to the key (feature 026, contracts/runner-protocol.md).
    column: ColumnKey
    column_name: str | None = None
    board_name: str | None = None
    branch_name: str
    base_branch: str
    title: str
    description: str
    steps: list[StepSpec]
    # Column-specific built-in actions the runner performs before the agents (e.g. ensure a PR exists).
    actions: list[str] = Field(default_factory=list)
    # Restarts from step N > 0: output of the last successful run of step N-1, the chain's
    # initial input (feature 016). `steps` then starts at that step's original index.
    previous_output: str | None = None
    # Feature 027: the last step must end with a valid <handoff> block (the runner adds the instruction).
    produce_handoff: bool = False
    # Newest handoff of the last other column that produced one; the runner shows it to step 0 only.
    handoff: DispatchHandoff | None = None


class JobCancel(_Msg):
    type: Literal["JOB_CANCEL"] = "JOB_CANCEL"
    # None for jobs without a card (discover turns): the runner cancels by `job_id`.
    task_id: uuid.UUID | None
    job_id: uuid.UUID | None


class StageDispatch(_Msg):
    type: Literal["STAGE_DISPATCH"] = "STAGE_DISPATCH"
    job_id: uuid.UUID
    delivery_id: uuid.UUID
    phase: PhaseKey
    # Display name of `phase`; optional for the runner, which falls back to the key.
    phase_name: str | None = None
    title: str
    objective: str
    # Approved artifacts of earlier phases, keyed by phase name in the project's order, so agents build on prior work.
    context: dict[str, str]
    steps: list[StepSpec]


class DiscoverDispatch(_Msg):
    type: Literal["DISCOVER_DISPATCH"] = "DISCOVER_DISPATCH"
    job_id: uuid.UUID
    idea_id: uuid.UUID
    turn_id: uuid.UUID
    kind: Literal["chat", "close"]
    project_name: str
    base_branch: str
    # Resumed with `--resume` when set (R3).
    session_id: str | None = None
    # chat: the user's text or the rendered answers; close: DISCOVER_CLOSE_INSTRUCTION.
    message: str
    # The history without `message`, only used when the session cannot be resumed.
    transcript: str
    step: StepSpec


class ErrorMsg(_Msg):
    type: Literal["ERROR"] = "ERROR"
    detail: str


# ---------- Cloud -> Browser ----------


class RunnerStatusEvent(_Msg):
    type: Literal["RUNNER_STATUS"] = "RUNNER_STATUS"
    project_id: uuid.UUID
    online: bool
    runners: list[str]


class CardEvent(_Msg):
    type: Literal["CARD_UPDATED"] = "CARD_UPDATED"
    card: dict[str, Any]


class CardDeletedEvent(_Msg):
    type: Literal["CARD_DELETED"] = "CARD_DELETED"
    card_id: uuid.UUID
    delivery_id: uuid.UUID | None


class CardLogEvent(_Msg):
    type: Literal["LOG_STREAM"] = "LOG_STREAM"
    task_id: uuid.UUID
    job_id: uuid.UUID | None
    stream: LogStream
    chunk: str


class StageLogEvent(_Msg):
    type: Literal["STAGE_LOG"] = "STAGE_LOG"
    delivery_id: uuid.UUID
    phase: PhaseKey
    stream: LogStream
    chunk: str


class DeliveryEvent(_Msg):
    type: Literal["DELIVERY_UPDATED"] = "DELIVERY_UPDATED"
    delivery_id: uuid.UUID
    phase: PhaseKey
    archived: bool = False


class PhasesUpdatedEvent(_Msg):
    """The project's phase configuration was saved; clients refetch it."""

    type: Literal["PHASES_UPDATED"] = "PHASES_UPDATED"
    project_id: uuid.UUID
    version: int


class DeliveryDeletedEvent(_Msg):
    type: Literal["DELIVERY_DELETED"] = "DELIVERY_DELETED"
    delivery_id: uuid.UUID


class JobStatusEvent(_Msg):
    type: Literal["JOB_STATUS"] = "JOB_STATUS"
    task_id: uuid.UUID
    status: CardStatus


class AgentRunUpdated(_Msg):
    type: Literal["AGENT_RUN_UPDATED"] = "AGENT_RUN_UPDATED"
    run: AgentRunRead


class AgentsChanged(_Msg):
    type: Literal["AGENTS_CHANGED"] = "AGENTS_CHANGED"
    project_id: uuid.UUID


class BoardsUpdatedEvent(_Msg):
    """A board of the project was created, edited, made default or deleted, or its columns changed."""

    type: Literal["BOARDS_UPDATED"] = "BOARDS_UPDATED"
    project_id: uuid.UUID


class CardHandoffEvent(_Msg):
    """A new handoff version was saved for a card (feature 027); clients refetch its handoffs."""

    type: Literal["CARD_HANDOFF"] = "CARD_HANDOFF"
    card_id: uuid.UUID
    column_key: str
    version: int


class DiscoverUpdatedEvent(_Msg):
    """An idea, its messages or its turns changed; clients refetch it (R12)."""

    type: Literal["DISCOVER_UPDATED"] = "DISCOVER_UPDATED"
    idea_id: uuid.UUID


class DiscoverLogEvent(_Msg):
    type: Literal["DISCOVER_LOG"] = "DISCOVER_LOG"
    idea_id: uuid.UUID
    turn_id: uuid.UUID | None
    chunk: str
