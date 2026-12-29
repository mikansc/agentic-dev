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
    """A project the machine serves: its repository is cloned under the runner's root folder (D17).

    `id` and `name` are the original contract; the rest is the consolidated disk and activity view of
    /runners/me (D7). Every new field has a default, so older consumers keep reading the response."""

    id: uuid.UUID
    name: str
    # `owner/repo` of the project's repository; None when the stored URL cannot be parsed.
    repo_name: str | None = None
    # The clone's real folder on the machine: the one last measured by the runner (REPO_STATS, #256) or
    # `<root>/<repo>` while no measurement carries it; None when it never reported its root folder.
    path: str | None = None
    # Last size measured of the clone (total, including worktrees when the runner reports it) and the
    # worktrees breakdown (v11, D5).
    size_bytes: int | None = None
    worktrees_size_bytes: int | None = None
    measured_at: datetime | None = None
    # Last job of the project finished on the machine; falls back to the project's own activity and then
    # to the last measurement (D7).
    last_activity_at: datetime | None = None
    # The clone's checkout at the last measurement (RF-29); None when the runner did not report it.
    dirty: bool | None = None
    branch: str | None = None
    off_default_branch: bool = False
    # Online, cloned and speaking protocol v11+: the clone may be deleted from the UI (D1, D7).
    can_delete: bool = False


class RunnerRemovedProject(BaseModel):
    """A project whose clone disappeared or became unusable outside the platform (D6, D7)."""

    id: uuid.UUID
    name: str
    path: str | None = None
    removed_externally_at: datetime
    # `missing`, `invalid_git` or `origin_mismatch` (D6); None on rows written before the classification.
    removal_reason: str | None = None


class RunnerCloneProject(BaseModel):
    """A project and repository link served by a physical clone on the machine (D15)."""

    id: uuid.UUID
    name: str
    repository_id: uuid.UUID
    label: str
    unlinked: bool = False
    off_default_branch: bool = False


class RunnerClone(BaseModel):
    """A physical repository clone on the machine, grouping all projects/links that share it (D15)."""

    repo_name: str
    path: str | None = None
    size_bytes: int | None = None
    worktrees_size_bytes: int | None = None
    measured_at: datetime | None = None
    last_activity_at: datetime | None = None
    dirty: bool | None = None
    branch: str | None = None
    off_default_branch: bool = False
    can_delete: bool = False
    projects: list[RunnerCloneProject] = Field(default_factory=list)


class RunnerRemovedClone(BaseModel):
    """A physical clone that disappeared or became unusable outside the platform (D15)."""

    repo_name: str
    path: str | None = None
    removed_externally_at: datetime
    removal_reason: str | None = None
    projects: list[RunnerCloneProject] = Field(default_factory=list)


class RunnerRead(BaseModel):
    """One machine of the current user, as the /runner page shows it (D12, D15)."""

    id: uuid.UUID
    name: str
    # Connected, with a message in the last heartbeat timeout (30 s by default, D14).
    online: bool
    version: str | None
    # Last message from the machine: live while connected, the moment it went offline otherwise.
    last_seen_at: datetime | None
    projects: list[RunnerProject]
    clones: list[RunnerClone] = Field(default_factory=list)
    max_parallel: int
    # Card and epic jobs running there now, the ones `max_parallel` limits.
    active_jobs: int
    harnesses: list[str] = Field(default_factory=list)
    # Space the clones of this machine occupy without double-counting shared physical clones (D15).
    total_size_bytes: int = 0
    # Protocol of the live session; None while the machine is offline (only a connection knows it).
    protocol_version: int | None = None
    # CLI tools with a catalog model that this live session is too old to run, e.g. `codex` below v23 (D7, D16).
    unsupported_harnesses: list[str] = Field(default_factory=list)
    # Clones that went away outside the platform: shown apart from the cloned projects (D6, D7).
    removed_projects: list[RunnerRemovedProject] = Field(default_factory=list)
    removed_clones: list[RunnerRemovedClone] = Field(default_factory=list)


class RunnersMe(BaseModel):
    runners: list[RunnerRead]


class RunnerUpdate(BaseModel):
    max_parallel: int = Field(ge=MIN_MAX_PARALLEL, le=MAX_MAX_PARALLEL)
