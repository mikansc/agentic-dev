"""Kanban boards and their columns (feature 026, contracts/rest-api.md)."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import COLUMN_KEY_MAX, ColumnRole
from app.schemas.agents import StepRead, StepWrite
from app.schemas.pipeline import first_step_unchained


class BoardRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    prefix: str
    name: str
    description: str | None
    is_default: bool
    # Repository a new card targets when it names none (D7); an active link of the project, or null.
    default_repository_id: uuid.UUID | None = None
    # Non-archived cards on the board: explains why it cannot be deleted.
    active_cards: int = 0
    created_at: datetime


class BoardRef(BaseModel):
    """A board referenced by another resource, e.g. the target board of an epic."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    prefix: str
    name: str


class BoardCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Length and uniqueness are checked by the service, which reports them as field errors.
    name: str
    prefix: str
    description: str | None = None
    # An active link of the project (D7); omitted or null = no default.
    default_repository_id: uuid.UUID | None = None


class BoardUpdate(BaseModel):
    """Partial update; the prefix never changes, `is_default` only accepts true and `default_repository_id`
    accepts an active link of the project or null."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    description: str | None = None
    is_default: bool | None = None
    # An active link of the project, or null to clear the default (D7).
    default_repository_id: uuid.UUID | None = None


class BoardColumnRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    name: str
    description: str | None
    role: ColumnRole
    auto_advance: bool
    handoff_produces: bool = False
    handoff_consumes: bool = False
    active_cards: int = 0


class BoardColumnsRead(BaseModel):
    columns_version: int
    columns: list[BoardColumnRead]


class BoardColumnWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # None = a new column: the server gives it a `c_<8 hex>` key.
    key: str | None = Field(default=None, max_length=COLUMN_KEY_MAX)
    name: str
    description: str | None = None
    auto_advance: bool = False
    # Handoff between columns (feature 027): producing needs agents; the initial column takes neither.
    handoff_produces: bool = False
    handoff_consumes: bool = False


class BoardColumnsUpdate(BaseModel):
    """Replaces the board's active columns, in order; a key left out is removed."""

    model_config = ConfigDict(extra="forbid")

    expected_version: int
    columns: list[BoardColumnWrite]


class BoardPipelineRead(BaseModel):
    """Agents of each active column of the board, by column key."""

    columns: dict[str, list[StepRead]]


class BoardPipelineUpdate(BaseModel):
    """Partial update: only the columns present are replaced."""

    model_config = ConfigDict(extra="forbid")

    columns: dict[str, list[StepWrite]]

    @field_validator("columns")
    @classmethod
    def _columns_chain(cls, columns: dict[str, list[StepWrite]]) -> dict[str, Any]:
        for steps in columns.values():
            first_step_unchained(steps)
        return columns


class AutoAdvanceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    auto_advance: bool


class HandoffUpdate(BaseModel):
    """Handoff flags of one column (D5): only the flags sent change; at least one is required."""

    model_config = ConfigDict(extra="forbid")

    handoff_produces: bool | None = None
    handoff_consumes: bool | None = None

    @model_validator(mode="after")
    def _not_empty(self) -> "HandoffUpdate":
        if self.handoff_produces is None and self.handoff_consumes is None:
            raise ValueError("handoff_produces or handoff_consumes is required")
        return self
