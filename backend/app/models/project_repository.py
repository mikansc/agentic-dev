import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.mixins import Timestamps, UUIDPrimaryKey

if TYPE_CHECKING:
    from app.models.project import Project


class ProjectRepository(UUIDPrimaryKey, Timestamps, Base):
    """A repository linked to a project (D1): the projects' single repository moved to a list."""

    __tablename__ = "project_repositories"
    __table_args__ = (
        Index(
            "uq_project_repositories_project_slug",
            "project_id",
            "repo_slug",
            unique=True,
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    # Canonical https://github.com/<owner>/<repo>, validated against GitHub at creation.
    repo_url: Mapped[str] = mapped_column(String(500))
    # Lower-case owner/repo; the unique key of the repository inside the project.
    repo_slug: Mapped[str] = mapped_column(String(500))
    alias: Mapped[str | None] = mapped_column(String(200), default=None)
    default_branch: Mapped[str] = mapped_column(String(200), default="main")
    worktree_setup_command: Mapped[str | None] = mapped_column(Text, default=None)
    adr_dir: Mapped[str] = mapped_column(String(200), default="docs/adr", server_default="docs/adr")
    position: Mapped[int] = mapped_column(Integer, default=0)
    unlinked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    unlinked_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )

    project: Mapped["Project"] = relationship(back_populates="repositories")

    @property
    def active(self) -> bool:
        return self.unlinked_at is None

    @property
    def label(self) -> str:
        """How the link is named in messages and screens: its alias, or owner/repo."""
        return self.alias or self.repo_slug



Index(
    "uq_project_repositories_active_alias",
    ProjectRepository.project_id,
    func.lower(ProjectRepository.alias),
    unique=True,
    sqlite_where=text("unlinked_at IS NULL AND alias IS NOT NULL"),
    postgresql_where=text("unlinked_at IS NULL AND alias IS NOT NULL"),
)
