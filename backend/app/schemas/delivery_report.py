"""One-page report of a delivery (built in services/delivery_report.py)."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from app.models.enums import (
    AgentRunStatus,
    CardStatus,
    DeliveryArchiveAction,
    DeliveryPhase,
    KanbanColumn,
    PipelineScope,
    StageStatus,
)
from app.schemas.agents import RunWarning
from app.schemas.delivery import DeliverySummary


class RunResult(BaseModel):
    """Latest result of one agent in a phase or a card's column."""

    agent_id: uuid.UUID | None
    agent_name: str
    scope: PipelineScope
    target: str
    step_index: int
    status: AgentRunStatus
    output: str
    error: str | None
    warnings: list[RunWarning]
    skills_called: list[str]
    started_at: datetime | None
    finished_at: datetime | None


class StageReport(BaseModel):
    phase: DeliveryPhase
    status: StageStatus | Literal["not_started"]
    content: str
    artifacts: dict[str, Any]
    latest_runs: list[RunResult]


class RunSummaryItem(BaseModel):
    scope: PipelineScope
    target: str
    total: int
    success: int
    failed: int
    cancelled: int
    skipped: int
    duration_seconds: float


class CardReport(BaseModel):
    id: uuid.UUID
    title: str
    column: KanbanColumn
    status: CardStatus
    branch_name: str | None
    commit_hash: str | None
    archived_at: datetime | None
    latest_runs: list[RunResult]


class ArchiveEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    action: DeliveryArchiveAction
    reason: str | None
    actor: str
    phase: DeliveryPhase
    created_at: datetime


class ProjectRef(BaseModel):
    id: uuid.UUID
    name: str


class DeliveryReport(BaseModel):
    delivery: DeliverySummary
    project: ProjectRef
    archive: ArchiveEventRead | None
    archive_history: list[ArchiveEventRead]
    stages: list[StageReport]
    run_summary: list[RunSummaryItem]
    cards: list[CardReport]
