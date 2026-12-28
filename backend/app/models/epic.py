import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import EpicStatus
from app.models.mixins import Timestamps, UUIDPrimaryKey
from app.models.types import JSONType, str_enum

if TYPE_CHECKING:
    from app.models.epic_archive import EpicArchiveEvent
    from app.models.epic_repository import EpicRepository
    from app.models.project import Project
    from app.models.task_card import TaskCard
    from app.models.tech_decision import TechDecision, TechRound


class Epic(UUIDPrimaryKey, Timestamps, Base):
    """The work of one idea: PRD, technical epic, cards, progress and report (feature 029, ADR-0019)."""

    __tablename__ = "epics"
    __table_args__ = (
        CheckConstraint(
            "(archived_at IS NULL AND archived_by IS NULL AND archive_reason IS NULL)"
            " OR (archived_at IS NOT NULL AND archived_by IS NOT NULL AND archive_reason IS NOT NULL)",
            name="archive_fields_together",
        ),
        # The project's slot queue reads epic jobs by queue time (US4).
        Index("ix_epics_project_job_queued", "project_id", "job_queued_at"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    objective: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[EpicStatus] = mapped_column(str_enum(EpicStatus), default=EpicStatus.PLANNING)
    # Who asked for the epic's work; filled at dispatch (AD-137). Null on legacy rows.
    requested_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    # The first gate: confirming the idea (or creating the epic) approves the PRD.
    prd: Mapped[str] = mapped_column(Text, default="")
    prd_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    prd_approved_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    # Set while the product conversation is reopened: technical actions and approval wait for a new PRD.
    product_review_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    # Architectural summary of the technical epic; on migrated epics, the text of the old phases.
    technical_summary: Mapped[str | None] = mapped_column(Text, default=None)
    # Bumped every time a technical round closes; approval and review requests must send it.
    technical_revision: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # The second gate (the technical epic); cleared when decisions are sent back to review.
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    approved_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    approved_revision: Mapped[int | None] = mapped_column(Integer, default=None)
    # Frozen from `project.write_adrs` on the first approval; NULL until then and never cleared (epic 3d2480e6, D1).
    write_adrs: Mapped[bool | None] = mapped_column(Boolean, default=None)
    target_board_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("kanban_boards.id", ondelete="SET NULL"), default=None
    )
    # The feature branch's name, the same in every affected repository (epic 1e9a218d, D13); each repository's
    # preparation state and feature PR live in `epic_repositories` (D11).
    feature_branch: Mapped[str | None] = mapped_column(String(200), default=None)
    # technical_revision the cards were last generated from.
    cards_generated_revision: Mapped[int | None] = mapped_column(Integer, default=None)
    prepare_error: Mapped[str | None] = mapped_column(Text, default=None)
    # The epic job queued or running on a runner (prepare, update_adrs, generate_cards), its card
    # generation scope ("all" | "changed"), the dispatched job and its place in the slot queue (US4).
    job_action: Mapped[str | None] = mapped_column(String(20), default=None)
    job_scope: Mapped[str | None] = mapped_column(String(10), default=None)
    job_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    # The repository the queued or running prepare/update_adrs job works on (D12); null for card generation.
    job_repository_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("project_repositories.id", ondelete="SET NULL"), default=None
    )
    job_queued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    # Set while the queued job waits for the project's clone: it stays out of the slot queue without losing
    # its place in the FIFO, which `job_queued_at` keeps (epic 3a00a718, D2, D15).
    waiting_clone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    # Set while the epic is archived (read-only, out of the list and the board). Not to be
    # confused with TaskCard.is_archived, which marks cards that reached Production.
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, index=True)
    # Login shown as the author; archived_by_id is null on rows archived before user accounts (shown as legacy).
    archived_by: Mapped[str | None] = mapped_column(String(200), default=None)
    archived_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), default=None)
    archive_reason: Mapped[str | None] = mapped_column(Text, default=None)
    # Immutable audit copy of the report, written when archived (ADR-0005); the report of an
    # archived epic is served from it.
    report_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONType, default=None)

    project: Mapped["Project"] = relationship(back_populates="epics")
    cards: Mapped[list["TaskCard"]] = relationship(back_populates="epic", cascade="all, delete-orphan")
    archive_events: Mapped[list["EpicArchiveEvent"]] = relationship(
        cascade="all, delete-orphan", order_by="EpicArchiveEvent.created_at"
    )
    decisions: Mapped[list["TechDecision"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="TechDecision.position", lazy="raise"
    )
    repositories: Mapped[list["EpicRepository"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="EpicRepository.position", lazy="raise"
    )
    rounds: Mapped[list["TechRound"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="TechRound.seq", lazy="raise"
    )
