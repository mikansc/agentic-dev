"""Handoff between Kanban columns (feature 027, ADR-0017).

The runner validates the same content with stdlib (`agentic_runner/handoff.py`); both run the cases
in `tests/fixtures/handoff_cases.json`.
"""

import re
import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.models.enums import COLUMN_KEY_MAX, HandoffOrigin

NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
ColumnKeyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=COLUMN_KEY_MAX)]

# Last <handoff>…</handoff> block of an agent's answer (research R1).
HANDOFF_BLOCK = re.compile(r"<handoff>(.*?)</handoff>", re.S)


class HandoffContent(BaseModel):
    """The four required fields; lists may be empty, extra keys are dropped."""

    model_config = ConfigDict(extra="ignore", strict=True)

    summary: NonEmptyStr
    decisions: list[NonEmptyStr]
    pending: list[NonEmptyStr]
    risks: list[NonEmptyStr]


class DispatchHandoff(BaseModel):
    """The handoff a consuming column's job carries in JOB_DISPATCH."""

    column_key: ColumnKeyStr
    column_name: str
    version: int
    content: HandoffContent


class HandoffAuthor(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str | None
    github_login: str | None


class CardHandoffRead(BaseModel):
    id: uuid.UUID
    column_key: str
    column_name: str
    version: int
    origin: HandoffOrigin
    agent_run_id: uuid.UUID | None
    edited_by: HandoffAuthor | None
    created_at: datetime
    content: HandoffContent


class CardHandoffVersionItem(BaseModel):
    version: int
    origin: HandoffOrigin
    created_at: datetime


class CardHandoffColumnRead(BaseModel):
    column_key: str
    column_name: str
    latest: CardHandoffRead
    versions: list[CardHandoffVersionItem]


class HandoffProducer(BaseModel):
    key: str
    name: str


class CardHandoffsRead(BaseModel):
    # Active columns of the card's board that produce a handoff (targets of "Criar handoff").
    producers: list[HandoffProducer]
    # One entry per column with a version, most recent first.
    columns: list[CardHandoffColumnRead]


class CardHandoffCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    column_key: ColumnKeyStr
    content: HandoffContent
