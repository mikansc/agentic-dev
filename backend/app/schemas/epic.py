import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator

from app.models.enums import EpicStatus, FeaturePrState
from app.schemas.task_card import TaskCardRead, _clean_title
from app.schemas.tech_decision import TechDecisionRead, TechRoundRead


class EpicCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=300)
    objective: str = ""
    prd: str = ""
    board_id: uuid.UUID | None = None

    @field_validator("title")
    @classmethod
    def _title(cls, title: str) -> str:
        return _clean_title(title)


class EpicUpdate(BaseModel):
    """Partial edit; the PRD only while the epic is being planned."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=300)
    objective: str | None = None
    prd: str | None = None

    @field_validator("title")
    @classmethod
    def _title(cls, title: str | None) -> str | None:
        return None if title is None else _clean_title(title)


class ArchiveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str

    @field_validator("reason")
    @classmethod
    def _reason_length(cls, value: str) -> str:
        value = value.strip()
        if not 1 <= len(value) <= 1000:
            raise ValueError("reason must have between 1 and 1000 characters")
        return value


class DeleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Must match the epic title, so a direct API call cannot delete the wrong epic.
    confirm_title: str


class EpicSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    title: str
    objective: str
    status: EpicStatus
    approved_at: datetime | None = None
    feature_pr_url: str | None = None
    feature_pr_state: FeaturePrState | None = None
    # Cards of the epic, all and archived (done); filled by the routes.
    cards_total: int = 0
    cards_done: int = 0
    # The product conversation is reopened: technical actions and archiving wait for a new PRD (D6).
    product_in_review: bool = False
    archived_at: datetime | None = None
    archived_by: str | None = None
    # Null when archived before user accounts (feature 012): `archived_by` is then a legacy name.
    archived_by_id: uuid.UUID | None = None
    archive_reason: str | None = None
    created_at: datetime
    updated_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def archived_by_legacy(self) -> bool:
        return self.archived_by is not None and self.archived_by_id is None


class EpicRead(EpicSummary):
    prd: str
    prd_approved_at: datetime | None
    prd_approved_by_id: uuid.UUID | None
    # Login of `prd_approved_by_id`; filled by the routes.
    prd_approved_by: str | None = None
    technical_summary: str | None
    technical_revision: int
    approved_by_id: uuid.UUID | None
    approved_by: str | None = None
    approved_revision: int | None
    target_board_id: uuid.UUID | None
    feature_branch: str | None
    cards_generated_revision: int | None
    prepare_error: str | None
    # The epic job queued (waiting for a runner, a slot or the project's clone) or running (US4, D2).
    job_action: Literal["prepare", "update_adrs", "generate_cards"] | None = None
    job_state: Literal["queued", "waiting_clone", "running"] | None = None
    completed_at: datetime | None
    # The discover idea this epic was confirmed from (feature 019).
    source_idea_id: uuid.UUID | None = None
    # The technical conversation (a `technical` discover idea) and its open round, if any.
    technical_conversation_id: uuid.UUID | None = None
    open_round: TechRoundRead | None = None
    # The most recently closed round: decisions changed in it get the "alterada nesta rodada" badge and a diff.
    last_round: TechRoundRead | None = None
    decisions: list[TechDecisionRead] = Field(default_factory=list)
    cards: list[TaskCardRead] = Field(default_factory=list)


class ColumnCount(BaseModel):
    board_id: uuid.UUID
    board_name: str
    column: str
    column_name: str
    count: int


class EpicProgress(BaseModel):
    """How far the epic's cards went: total, archived (done) and active cards per board column."""

    total: int
    done: int
    by_column: list[ColumnCount]
