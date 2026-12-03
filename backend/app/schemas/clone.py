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
    # `<root>/<repo>` on that machine; None when the machine never reported its root folder.
    path: str | None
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


class ProjectClonesRead(BaseModel):
    machines: list[MachineCloneRead]


# ---------- confirmation of a clone a dispatch asked for (RF-06, RF-07, D9, D11) ----------


class CloneMachineOption(BaseModel):
    """One of the requester's machines online that may clone the project, with its occupation."""

    runner_id: uuid.UUID
    runner_name: str
    # `<root>/<repo>` on that machine; None when it never reported its root folder.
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
