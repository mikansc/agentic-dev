import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator

from app.models.enums import StageStatus
from app.schemas.task_card import TaskCardRead


class DeliveryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=300)
    objective: str = ""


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

    # Must match the delivery title, so a direct API call cannot delete the wrong delivery.
    confirm_title: str


class StageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    phase: str
    status: StageStatus
    content: str
    artifacts: dict[str, Any]
    updated_at: datetime


class StageUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str | None = None
    artifacts: dict[str, Any] | None = None


class DeliverySummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    title: str
    objective: str
    phase: str
    # Name of `phase` in the project's configuration; filled by the routes (research R10).
    phase_name: str = ""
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


class DeliveryRead(DeliverySummary):
    stages: list[StageRead]
    cards: list[TaskCardRead] = Field(default_factory=list)
    # The discover idea this delivery was confirmed from (feature 019); needs `source_idea` loaded.
    source_idea_id: uuid.UUID | None = None
