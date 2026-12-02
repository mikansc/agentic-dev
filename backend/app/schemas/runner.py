import uuid
from datetime import datetime

from pydantic import BaseModel, Field

# Range of a machine's `max_parallel`, as the `runners` check constraint holds it (D6).
MIN_MAX_PARALLEL = 1
MAX_MAX_PARALLEL = 8


class RunnerWhoami(BaseModel):
    """Who a runner token belongs to; `setup` shows it before saving the token (D8)."""

    user_id: uuid.UUID
    github_login: str
    name: str | None
    token_name: str
    token_prefix: str
    scope: str
    expires_at: datetime | None


class RunnerProject(BaseModel):
    """A project the machine serves: its repository is cloned under the runner's root folder (D17)."""

    id: uuid.UUID
    name: str


class RunnerRead(BaseModel):
    """One machine of the current user, as the /runner page shows it (D12)."""

    id: uuid.UUID
    name: str
    # Connected, with a message in the last heartbeat timeout (30 s by default, D14).
    online: bool
    version: str | None
    # Last message from the machine: live while connected, the moment it went offline otherwise.
    last_seen_at: datetime | None
    projects: list[RunnerProject]
    max_parallel: int
    # Card and epic jobs running there now, the ones `max_parallel` limits.
    active_jobs: int
    harnesses: list[str] = Field(default_factory=list)


class RunnersMe(BaseModel):
    runners: list[RunnerRead]


class RunnerUpdate(BaseModel):
    max_parallel: int = Field(ge=MIN_MAX_PARALLEL, le=MAX_MAX_PARALLEL)
