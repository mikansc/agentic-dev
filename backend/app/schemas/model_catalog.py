import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

IDENTIFIER_MAX = 200


# Not shared with app.schemas.agents, which imports this module.
def _strip_required(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("must not be blank")
    return value


def validate_identifier(value: str) -> str:
    """The identifier the runner passes to the CLI as is: trimmed, no whitespace or control characters, no leading `-`."""
    value = value.strip()
    if not value:
        raise ValueError("must not be blank")
    if len(value) > IDENTIFIER_MAX:
        raise ValueError(f"must have at most {IDENTIFIER_MAX} characters")
    if any(ch.isspace() or not ch.isprintable() for ch in value):
        raise ValueError("must not contain spaces or control characters")
    if value.startswith("-"):
        raise ValueError("must not start with '-'")
    return value


class ModelCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(max_length=200)
    identifier: str
    # `claude` is the only harness for now; it is stored but never sent to the runner.
    harness: Literal["claude"] = "claude"

    strip_title = field_validator("title")(_strip_required)
    check_identifier = field_validator("identifier")(validate_identifier)


class ModelUpdate(BaseModel):
    """Partial update: only the fields sent are changed. The identifier is validated only when sent."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=200)
    identifier: str | None = None
    harness: Literal["claude"] | None = None

    @field_validator("title")
    @classmethod
    def _title(cls, value: str | None) -> str | None:
        return None if value is None else _strip_required(value)

    @field_validator("identifier")
    @classmethod
    def _identifier(cls, value: str | None) -> str | None:
        return None if value is None else validate_identifier(value)


class ModelRef(BaseModel):
    """The model of an agent as its readers see it."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    identifier: str


class ModelRead(ModelRef):
    harness: str
    # Agents (of any project) linked to the model.
    usage_count: int = 0
    created_at: datetime
    updated_at: datetime


class ModelUsage(BaseModel):
    project_id: uuid.UUID
    project_name: str
    agent_id: uuid.UUID
    agent_name: str
