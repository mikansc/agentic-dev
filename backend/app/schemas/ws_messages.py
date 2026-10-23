"""Message contracts of the reverse WebSocket protocol.

Runner -> Cloud messages are parsed through `RunnerMessage` (discriminated on `type`).
Cloud -> Runner and Cloud -> browser messages are built from the remaining models.
"""

import uuid
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from app.models.enums import CardStatus, DeliveryPhase, KanbanColumn, LogStream
from app.schemas.agents import AgentSpec


class _Msg(BaseModel):
    model_config = ConfigDict(extra="ignore")


# ---------- Runner -> Cloud ----------


class RunnerRegister(_Msg):
    type: Literal["RUNNER_REGISTER"]
    token: str
    runner_name: str = Field(min_length=1, max_length=200)
    system_info: dict[str, Any] = Field(default_factory=dict)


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
    phase: DeliveryPhase | None = None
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
    phase: DeliveryPhase
    status: Literal["success", "failed", "cancelled"]
    output: str = ""
    error: str | None = None


RunnerMessage = Annotated[
    RunnerRegister | Heartbeat | JobStarted | LogStreamMsg | JobFinished | StageFinished,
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
    delivery_id: uuid.UUID
    column: KanbanColumn
    branch_name: str
    base_branch: str
    title: str
    description: str
    agents: list[AgentSpec]
    # Column-specific built-in actions the runner performs before the agents (e.g. ensure a PR exists).
    actions: list[str] = Field(default_factory=list)


class JobCancel(_Msg):
    type: Literal["JOB_CANCEL"] = "JOB_CANCEL"
    task_id: uuid.UUID
    job_id: uuid.UUID | None


class StageDispatch(_Msg):
    type: Literal["STAGE_DISPATCH"] = "STAGE_DISPATCH"
    job_id: uuid.UUID
    delivery_id: uuid.UUID
    phase: DeliveryPhase
    title: str
    objective: str
    # Approved artifacts of earlier phases, keyed by phase, so agents build on prior work.
    context: dict[str, str]
    agents: list[AgentSpec]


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


class CardLogEvent(_Msg):
    type: Literal["LOG_STREAM"] = "LOG_STREAM"
    task_id: uuid.UUID
    job_id: uuid.UUID | None
    stream: LogStream
    chunk: str


class StageLogEvent(_Msg):
    type: Literal["STAGE_LOG"] = "STAGE_LOG"
    delivery_id: uuid.UUID
    phase: DeliveryPhase
    stream: LogStream
    chunk: str


class DeliveryEvent(_Msg):
    type: Literal["DELIVERY_UPDATED"] = "DELIVERY_UPDATED"
    delivery_id: uuid.UUID
    phase: DeliveryPhase


class JobStatusEvent(_Msg):
    type: Literal["JOB_STATUS"] = "JOB_STATUS"
    task_id: uuid.UUID
    status: CardStatus
