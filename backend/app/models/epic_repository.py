import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import AdrCommentStatus, FeaturePrState, PrepareAction, PrepareStatus
from app.models.mixins import Timestamps, UUIDPrimaryKey
from app.models.project_repository import ProjectRepository
from app.models.types import str_enum


class EpicRepository(UUIDPrimaryKey, Timestamps, Base):
    """A repository affected by an approved epic (epic 1e9a218d, D11, D12, D13): its preparation state, its
    feature PR and its place in the sequential preparation. Created or updated by the approval; a repository
    that leaves the affected set keeps its row (and its branch and PR) untouched."""

    __tablename__ = "epic_repositories"
    __table_args__ = (Index("uq_epic_repositories_epic_repository", "epic_id", "repository_id", unique=True),)

    epic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("epics.id", ondelete="CASCADE"), index=True)
    repository_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("project_repositories.id", ondelete="CASCADE"), index=True
    )
    # Order of the sequential preparation: the link's position when the approval selected it.
    position: Mapped[int] = mapped_column(Integer, default=0)
    prepare_status: Mapped[PrepareStatus] = mapped_column(str_enum(PrepareStatus), default=PrepareStatus.PENDING)
    prepare_action: Mapped[PrepareAction] = mapped_column(str_enum(PrepareAction), default=PrepareAction.PREPARE)
    prepare_error: Mapped[str | None] = mapped_column(Text, default=None)
    # approved_revision whose ADRs the feature branch holds; set once the branch exists in the repository.
    prepared_revision: Mapped[int | None] = mapped_column(Integer, default=None)
    feature_pr_url: Mapped[str | None] = mapped_column(Text, default=None)
    feature_pr_state: Mapped[FeaturePrState | None] = mapped_column(str_enum(FeaturePrState), default=None)
    # Single ADR comment state on the feature PR when `epics.write_adrs` is false (epic 3d2480e6, D1).
    adr_comment_status: Mapped[AdrCommentStatus | None] = mapped_column(str_enum(AdrCommentStatus), default=None)
    adr_comment_error: Mapped[str | None] = mapped_column(Text, default=None)
    adr_comment_id: Mapped[int | None] = mapped_column(BigInteger, default=None)
    adr_comment_url: Mapped[str | None] = mapped_column(Text, default=None)
    # Dispatches of this repository's job, and how many of them failed.
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    failures: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    repository: Mapped[ProjectRepository] = relationship(lazy="raise")

    @property
    def has_branch(self) -> bool:
        """The epic's feature branch exists in this repository (D13)."""
        return self.prepared_revision is not None
