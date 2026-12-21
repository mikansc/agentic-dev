"""Clone requests of a project on a machine and the last size measured of each clone (epic 3a00a718, D3, D4).

A request is active while `awaiting_confirmation`, `pending` or `cloning`; the partial unique index keeps one
active request per (project, machine), so two clicks on "Clonar" share the same request (RF-21).
"""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.enums import CloneStatus
from app.models.mixins import Timestamps, UUIDPrimaryKey
from app.models.types import str_enum

CLONE_PHASE_MAX = 60
CLONE_CATEGORY_MAX = 40
# The literal of ACTIVE_CLONE_STATUSES, as the index predicate needs it.
ACTIVE_CLONE = text("status IN ('awaiting_confirmation', 'pending', 'cloning')")


class CloneRequest(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "clone_requests"
    __table_args__ = (
        Index(
            "uq_clone_requests_active",
            "repository_id",
            "runner_id",
            unique=True,
            sqlite_where=ACTIVE_CLONE,
            postgresql_where=ACTIVE_CLONE,
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    repository_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("project_repositories.id", ondelete="CASCADE"), index=True
    )
    batch_id: Mapped[uuid.UUID | None] = mapped_column(default=None, index=True)
    runner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("runners.id", ondelete="CASCADE"), index=True)
    requested_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    status: Mapped[CloneStatus] = mapped_column(str_enum(CloneStatus), default=CloneStatus.PENDING)
    # Phase as git reports it (e.g. "Receiving objects") and its percentage, from CLONE_PROGRESS.
    phase: Mapped[str | None] = mapped_column(String(CLONE_PHASE_MAX), default=None)
    percent: Mapped[int | None] = mapped_column(Integer, default=None)
    # Why it failed (e.g. `destination_conflict`) and the runner's message; the classification is AD-154's.
    category: Mapped[str | None] = mapped_column(String(CLONE_CATEGORY_MAX), default=None)
    message: Mapped[str | None] = mapped_column(Text, default=None)
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    # Last progress written, for the write rate limit.
    progress_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)


class RunnerRepoStat(Base):
    """Last size measured of a repository's clone on a machine (REPO_STATS, D13). A failed measurement keeps it."""

    __tablename__ = "runner_repo_stats"

    runner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("runners.id", ondelete="CASCADE"), primary_key=True)
    repository_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("project_repositories.id", ondelete="CASCADE"), primary_key=True
    )
    size_bytes: Mapped[int | None] = mapped_column(BigInteger, default=None)
    # Share of the total taken by the project's worktrees (v11, epic 2866c246, D5); None from older runners
    # or when the runner could not read them.
    worktrees_size_bytes: Mapped[int | None] = mapped_column(BigInteger, default=None)
    measured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    # The clone's checkout at the last measurement (RF-29): local changes and branch (None when detached).
    # `dirty` None: the runner did not report it (older runner, or git could not read the clone).
    dirty: Mapped[bool | None] = mapped_column(Boolean, default=None)
    branch: Mapped[str | None] = mapped_column(String(255), default=None)
    # Real folder of the clone on the machine, as the runner measured it (REPO_STATS `path`, #256): it may
    # differ from `<root>/<repo>` when the user renamed the folder. None from older runners.
    clone_path: Mapped[str | None] = mapped_column(String(1000), default=None)
    # The clone was removed or invalidated outside the platform (D6): when it was noticed and why
    # (`missing`, `invalid_git`, `origin_mismatch`). Cleared when a new clone is recognised.
    removed_externally_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    removal_reason: Mapped[str | None] = mapped_column(String(40), default=None)
    # Last time a job used the clone (D7): set by the orchestrator when a job ends.
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
