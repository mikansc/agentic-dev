import uuid
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, String, Text, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.mixins import Timestamps, UUIDPrimaryKey

if TYPE_CHECKING:
    from app.models.agent import Agent, PipelineStep
    from app.models.board import KanbanBoard
    from app.models.epic import Epic
    from app.models.project_repository import ProjectRepository


class Project(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "projects"

    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text, default=None)
    # Whether approved epics write ADR files into repositories (epic 3d2480e6, D1).
    write_adrs: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())

    # `delete-orphan` is omitted so promoting an agent to global (`project_id = None`) does not delete it (D12).
    agents: Mapped[list["Agent"]] = relationship(back_populates="project", cascade="all")
    pipeline_steps: Mapped[list["PipelineStep"]] = relationship(cascade="all, delete-orphan")
    boards: Mapped[list["KanbanBoard"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    epics: Mapped[list["Epic"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    repositories: Mapped[list["ProjectRepository"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        order_by="ProjectRepository.position",
    )
