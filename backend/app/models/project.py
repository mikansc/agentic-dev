import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.mixins import Timestamps, UUIDPrimaryKey

if TYPE_CHECKING:
    from app.models.agent import Agent, PipelineStep
    from app.models.board import KanbanBoard
    from app.models.delivery import Delivery
    from app.models.delivery_phase import DeliveryPhaseConfig


class Project(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "projects"
    __table_args__ = (CheckConstraint("max_parallel BETWEEN 1 AND 8", name="max_parallel_range"),)

    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text, default=None)
    repo_url: Mapped[str] = mapped_column(String(500))
    default_branch: Mapped[str] = mapped_column(String(200), default="main")
    # Bumped on every save of the phase configuration; PUT /phases must send the current value.
    phases_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Card and phase jobs each runner of the project runs at once (feature 028, 1..8).
    max_parallel: Mapped[int] = mapped_column(Integer, default=2, server_default="2")
    # Run inside every new job worktree before the agents; None = no setup.
    worktree_setup_command: Mapped[str | None] = mapped_column(Text, default=None)

    runner_tokens: Mapped[list["RunnerToken"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    agents: Mapped[list["Agent"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    pipeline_steps: Mapped[list["PipelineStep"]] = relationship(cascade="all, delete-orphan")
    boards: Mapped[list["KanbanBoard"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    deliveries: Mapped[list["Delivery"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    phases: Mapped[list["DeliveryPhaseConfig"]] = relationship(
        cascade="all, delete-orphan", order_by="DeliveryPhaseConfig.position"
    )


class RunnerToken(UUIDPrimaryKey, Timestamps, Base):
    """Project-scoped secret the Local Runner presents in RUNNER_REGISTER.

    Only a SHA-256 hash is stored; the plaintext is returned once, at creation.
    """

    __tablename__ = "runner_tokens"

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    token_prefix: Mapped[str] = mapped_column(String(32))
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    project: Mapped[Project] = relationship(back_populates="runner_tokens")
