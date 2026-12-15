"""Pydantic schemas for personal notes (/api/v1/notes, epic bc12fa44, D2, D3)."""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, model_validator

from app.models.enums import NoteStatus
from app.models.note import NOTE_TEXT_MAX


def _stripped(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("must not be blank")
    return value


def _within_text_limit(value: str) -> str:
    if len(value) > NOTE_TEXT_MAX:
        raise ValueError(f"must have at most {NOTE_TEXT_MAX} characters")
    return value


# 1 to 20,000 characters after strip.
NoteText = Annotated[str, AfterValidator(_stripped), AfterValidator(_within_text_limit)]


class NoteCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: NoteText
    project_id: uuid.UUID | None = None


class NoteUpdate(BaseModel):
    """Partial edit: absent fields stay untouched; `project_id: null` unlinks the project."""

    model_config = ConfigDict(extra="forbid")

    text: NoteText | None = None
    project_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _not_empty(self) -> "NoteUpdate":
        if not self.model_fields_set:
            raise ValueError("at least one field is required")
        if "text" in self.model_fields_set and self.text is None:
            raise ValueError("text cannot be null")
        return self


class NoteRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    project_id: uuid.UUID | None
    text: str
    status: NoteStatus
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None


class NotePage(BaseModel):
    items: list[NoteRead]
    next_offset: int | None
