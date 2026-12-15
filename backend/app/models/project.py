import uuid
from typing import TYPE_CHECKING

from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.mixins import Timestamps, UUIDPrimaryKey

if TYPE_CHECKING:
    from app.models.agent import Agent, PipelineStep
    from app.models.board import KanbanBoard
    from app.models.epic import Epic


class Project(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "projects"

    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text, default=None)
    repo_url: Mapped[str] = mapped_column(String(500))
    default_branch: Mapped[str] = mapped_column(String(200), default="main")
    # Run inside every new job worktree before the agents; None = no setup.
    worktree_setup_command: Mapped[str | None] = mapped_column(Text, default=None)
    # Where an approved epic writes its ADRs, relative to the repository root (feature 029).
    adr_dir: Mapped[str] = mapped_column(String(200), default="docs/adr", server_default="docs/adr")

    # `delete-orphan` is omitted so promoting an agent to global (`project_id = None`) does not delete it (D12).
    agents: Mapped[list["Agent"]] = relationship(back_populates="project", cascade="all")
    pipeline_steps: Mapped[list["PipelineStep"]] = relationship(cascade="all, delete-orphan")
    boards: Mapped[list["KanbanBoard"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    epics: Mapped[list["Epic"]] = relationship(back_populates="project", cascade="all, delete-orphan")
