"""Operational summary of the shell: jobs running/queued/failed, tokens today and recent activity (feature 037)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class OperationsCounts(BaseModel):
    running: int = 0
    queued: int = 0
    failed: int = 0


class ProjectOperations(BaseModel):
    """Per-project job counts for the home cards (feature 038); a subset of the instance counts."""

    project_id: str
    running: int = 0
    queued: int = 0
    failed: int = 0


class TokensToday(BaseModel):
    total: int = 0
    cost_usd: float = 0.0


ActivityState = Literal["running", "queued", "failed", "ready_for_review", "success", "cancelled"]


class ActivityItem(BaseModel):
    id: str
    project_id: str
    project_name: str
    kind: Literal["card", "epic"]
    state: ActivityState
    title: str
    updated_at: datetime


class OperationsSummaryRead(BaseModel):
    counts: OperationsCounts
    tokens_today: TokensToday
    recent: list[ActivityItem]
    projects: list[ProjectOperations] = []
