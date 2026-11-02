"""Technical epic read models (feature 029, contracts/rest-api.md)."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.models.enums import DecisionReviewState, TechRoundKind


class TechDecisionVersionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    version: int
    round_id: uuid.UUID
    title: str
    description: str
    requirement_refs: list[str]
    cross_cutting: bool
    tradeoffs: str
    impacts: str
    adr: str | None
    created_at: datetime


class TechDecisionRead(BaseModel):
    key: str
    position: int
    review_state: DecisionReviewState
    review_comment: str | None
    changed_in_round_seq: int | None
    current: TechDecisionVersionRead
    # The version before `current`, for the diff of a decision changed in the last round.
    previous: TechDecisionVersionRead | None
    versions_count: int


class TechRoundRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: TechRoundKind
    seq: int
    scope: list[dict[str, Any]]
    changed_outside_scope: list[str]
    started_at: datetime
    closed_at: datetime | None
