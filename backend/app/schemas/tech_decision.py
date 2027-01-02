"""Technical epic read models (feature 029, contracts/rest-api.md)."""

import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.models.enums import DecisionReviewState, TechRoundKind


class DecisionRepositoryRead(BaseModel):
    id: uuid.UUID
    label: str
    unlinked: bool = False


class TechDecisionVersionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    version: int
    round_id: uuid.UUID
    title: str
    description: str
    requirement_refs: list[str]
    repositories: list[DecisionRepositoryRead] = Field(default_factory=list)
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
    # Added after the approval and not confirmed yet (a version from a round past `approved_revision`).
    pending: bool = False


class TechRoundRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: TechRoundKind
    seq: int
    scope: list[dict[str, Any]]
    changed_outside_scope: list[str]
    started_at: datetime
    closed_at: datetime | None
    objective: str | None = None
    cancelled_at: datetime | None = None


COMPLEMENT_OBJECTIVE_MAX = 2000


class ComplementRequest(BaseModel):
    """Opens a complement round (POST technical/complement); the objective is mandatory."""

    model_config = ConfigDict(extra="forbid")

    objective: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=COMPLEMENT_OBJECTIVE_MAX)]


class ReviewItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10)]
    comment: str | None = Field(default=None, max_length=5000)


class ReviewRequest(BaseModel):
    """Sends decisions back to the technical agent (POST technical/review)."""

    model_config = ConfigDict(extra="forbid")

    # The technical_revision the user reviewed; a stale one is refused (conflito/technical_changed).
    revision: int
    items: list[ReviewItem] = Field(min_length=1)


class ApproveRequest(BaseModel):
    """Approves the technical epic (POST approve); `board_id` is where its cards will be created."""

    model_config = ConfigDict(extra="forbid")

    revision: int
    board_id: uuid.UUID


class ConfirmChangesRequest(BaseModel):
    """Confirms the additive novelties (POST technical/confirm) at the revision the user saw."""

    model_config = ConfigDict(extra="forbid")

    revision: int
