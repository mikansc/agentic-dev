"""One-page report of a delivery (built in services/delivery_report.py)."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, computed_field

from app.models.enums import (
    AgentRunStatus,
    CardStatus,
    DeliveryArchiveAction,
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
    # Phase name, or the column value for card runs; the report carries names so it reads the
    # same after the project's phases change (research R6).
    target_name: str
    step_index: int
    status: AgentRunStatus
    output: str
    error: str | None
    warnings: list[RunWarning]
    skills_called: list[str]
    started_at: datetime | None
    finished_at: datetime | None


class StageReport(BaseModel):
    phase: str
    name: str
    position: int
    status: StageStatus | Literal["not_started"]
    content: str
    artifacts: dict[str, Any]
    latest_runs: list[RunResult]


class RunSummaryItem(BaseModel):
    scope: PipelineScope
    target: str
    target_name: str
    total: int
    success: int
    failed: int
    cancelled: int
    skipped: int
    duration_seconds: float


class CardReport(BaseModel):
    id: uuid.UUID
    title: str
    column: str
    # Display name of `column` on the card's board (feature 026); None in snapshots archived before it.
    column_name: str | None = None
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
    # Null on events recorded before user accounts (feature 012): `actor` is then a legacy name.
    actor_id: uuid.UUID | None = None
    phase: str
    phase_name: str = ""
    created_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def actor_legacy(self) -> bool:
        return self.actor_id is None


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


# How to read each `schema_version` of `deliveries.report_snapshot`; stored JSON is never
# rewritten, so a new format adds an entry (with an adapter) instead of migrating (research R6).
SNAPSHOT_SCHEMAS: dict[int, type[DeliveryReport]] = {1: DeliveryReport}
