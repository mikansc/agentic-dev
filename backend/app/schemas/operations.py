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


class MultiRepoProjects(BaseModel):
    """Projects with 2+ active linked repositories (D19)."""

    active_total: int = 0
    active_multi_repo: int = 0
    active_multi_repo_pct: float = 0.0
    created_total: int = 0
    created_multi_repo: int = 0
    created_multi_repo_pct: float = 0.0


class MultiRepoEpics(BaseModel):
    """Epics completed in the period with 2+ linked repositories (D19)."""

    completed_total: int = 0
    completed_multi_repo: int = 0
    completed_multi_repo_pct: float = 0.0


class MultiRepoPreparation(BaseModel):
    """Epic preparation partial failures and recoveries in the period (D19)."""

    partial_failures: int = 0
    recoveries: int = 0


class MultiRepoClones(BaseModel):
    """Clone waits and failures across planning (Discover) and cards in the period (D19)."""

    planning_waiting: int = 0
    planning_failed: int = 0
    cards_waiting: int = 0
    cards_failed: int = 0


class MultiRepoCostSplit(BaseModel):
    """Cost share between project-level planning (no repository) and repository card runs (D19)."""

    planning_cost_usd: float = 0.0
    repositories_cost_usd: float = 0.0
    total_cost_usd: float = 0.0
    planning_pct: float = 0.0
    repositories_pct: float = 0.0


class MultiRepoOperationsRead(BaseModel):
    """Multi-repository operational indicators over the last `days` days (D19, RF-23, RNF-03)."""

    days: int
    since: datetime
    until: datetime
    projects: MultiRepoProjects
    epics: MultiRepoEpics
    preparation: MultiRepoPreparation
    clones: MultiRepoClones
    dispatch_access_denied: int = 0
    cost_split: MultiRepoCostSplit
