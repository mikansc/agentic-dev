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
    # Last size measured (REPO_STATS, D13).
    size_bytes: int | None
    measured_at: datetime | None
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
