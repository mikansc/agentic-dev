"""Clone of a project on the user's machines, as the project settings show it (epic 3a00a718, D11, D12)."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.enums import CloneStatus


class CloneRequestRead(BaseModel):
    """The last clone request of the project on the machine."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: CloneStatus
    phase: str | None
    percent: int | None
    category: str | None
    message: str | None
    attempt: int
    created_at: datetime
    finished_at: datetime | None


class MachineCloneRead(BaseModel):
    """One machine of the current user and the project's clone there (one row of the settings, D12)."""

    runner_id: uuid.UUID
    runner_name: str
    online: bool
    # The clone's real folder on that machine: the one last measured by the runner (REPO_STATS, #256) or
    # `<root>/<repo>` while no measurement carries it; None when the machine never reported its root folder.
    path: str | None
    # The repository folder name (`<repo>` of `<root>/<repo>`), which the user types to confirm a forced
    # deletion (epic 2866c246, D3); None when the project's URL is unusable.
    repo_name: str | None
    # The machine reported the clone under its root folder (RUNNER_REPOS).
    cloned: bool
    clone: CloneRequestRead | None
    # Last size measured (REPO_STATS, D13), and the worktrees of the project's jobs (D5).
    size_bytes: int | None
    worktrees_size_bytes: int | None
    measured_at: datetime | None
    # The clone was removed or invalidated outside the platform (D6): when and why. None when it is in place
    # or was never reported missing.
    removed_externally_at: datetime | None = None
    removal_reason: str | None = None
    # The clone's checkout at the last measurement (RF-29): local changes and branch (None when detached or
    # unknown). Informative only: jobs run in their own worktrees.
    dirty: bool | None
    branch: str | None
    # On another branch than the project's default (or detached), as of the last measurement.
    off_default_branch: bool
    # Online, not cloned and no active request: "Clonar" is enabled (RF-10, RF-11).
    can_clone: bool
    # Cloned on an online machine that speaks protocol v11+: the deletion button is enabled (epic 2866c246,
    # D1, D7).
    can_delete: bool


class ProjectClonesRead(BaseModel):
    machines: list[MachineCloneRead]


# ---------- confirmation of a clone a dispatch asked for (RF-06, RF-07, D9, D11) ----------


class CloneMachineOption(BaseModel):
    """One of the requester's machines online that may clone the project, with its occupation."""

    runner_id: uuid.UUID
    runner_name: str
    # The clone's real folder on that machine: the one last measured by the runner (REPO_STATS, #256) or
    # `<root>/<repo>` while no measurement carries it; None when it never reported its root folder.
    path: str | None
    slot_jobs: int
    max_parallel: int


class CloneConfirmationRead(BaseModel):
    """A clone request waiting for its requester's confirmation: what the modal shows (D12)."""

    request_id: uuid.UUID
    project_id: uuid.UUID
    project_name: str
    # `owner/repo` of the project's repository.
    repo: str
    # The machines that may clone it; with more than one the modal lists them (RF-06), with one it only
    # confirms (RF-07).
    machines: list[CloneMachineOption]
    # The least busy of `machines`, pre-selected (by slot jobs over `max_parallel`); None without machines.
    runner_id: uuid.UUID | None
    created_at: datetime


class PendingCloneRead(BaseModel):
    """GET of the project's request waiting for the current user's confirmation; None when there is none."""

    request: CloneConfirmationRead | None


class CloneConfirmBody(BaseModel):
    """The machine chosen in the modal; None confirms on the pre-selected one."""

    runner_id: uuid.UUID | None = None


class CloneDeleteBody(BaseModel):
    """DELETE of a clone: `force` skips the git safety check, and only then must `confirm_name` repeat the
    repository folder name (epic 2866c246, D2, D3)."""

    force: bool = False
    confirm_name: str | None = None
