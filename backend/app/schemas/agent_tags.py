"""Pydantic schemas of the global agent tag catalog (/api/v1/agent-tags, epic b88e5fc2, D1-D3)."""

import unicodedata
import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, field_validator

TAG_NAME_MAX = 40

# Fixed categorical palette shared with `theme.colors.agentTag` in the frontend (D2); the order breaks ties when
# the automatic color is chosen.
TAG_COLORS: tuple[str, ...] = ("slate", "violet", "indigo", "teal", "pink", "fuchsia", "coral", "lime")
TagColor = Literal["slate", "violet", "indigo", "teal", "pink", "fuchsia", "coral", "lime"]


def normalize_tag_name(value: str) -> str:
    """The unique key of a tag name: strip, NFD without combining marks (`Mn`), casefold."""
    decomposed = unicodedata.normalize("NFD", value.strip())
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn").casefold()


def _clean_name(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("must not be blank")
    if len(value) > TAG_NAME_MAX:
        raise ValueError(f"must have at most {TAG_NAME_MAX} characters")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ValueError("must not contain control characters")
    if len(normalize_tag_name(value)) > TAG_NAME_MAX:
        raise ValueError(f"normalized name must have at most {TAG_NAME_MAX} characters")
    return value


# 1 to 40 characters after strip; the normalized key must fit the `name_key` column too.
TagName = Annotated[str, AfterValidator(_clean_name)]


class AgentTagCreate(BaseModel):
    name: TagName
    # Omitted: the least used color of the palette.
    color: TagColor | None = None


class AgentTagUpdate(BaseModel):
    name: TagName | None = None
    color: TagColor | None = None

    @field_validator("name", "color")
    @classmethod
    def _not_null(cls, value: str | None) -> str | None:
        if value is None:
            raise ValueError("must not be null")
        return value


class AgentTagRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    color: str
    # Agents linked to the tag, how many of them are global and in how many projects it is visible: every
    # project of the instance when a global agent carries it, else the distinct projects of the local agents.
    agent_count: int = 0
    global_agent_count: int = 0
    project_count: int = 0
    created_at: datetime
    updated_at: datetime
