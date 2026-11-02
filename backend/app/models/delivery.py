import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import StageStatus
from app.models.mixins import Timestamps, UUIDPrimaryKey
from app.models.types import JSONType, str_enum

if TYPE_CHECKING:
    from app.models.delivery_archive import DeliveryArchiveEvent
    from app.models.discover import DiscoverIdea
    from app.models.project import Project
    from app.models.task_card import TaskCard


class Delivery(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "deliveries"
    __table_args__ = (
        CheckConstraint(
            "(archived_at IS NULL AND archived_by IS NULL AND archive_reason IS NULL)"
            " OR (archived_at IS NOT NULL AND archived_by IS NOT NULL AND archive_reason IS NOT NULL)",
            name="archive_fields_together",
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    objective: Mapped[str] = mapped_column(Text, default="")
    # Key of a phase in the project's configuration (DeliveryPhaseConfig.key); create_delivery
    # sets the first one.
    phase: Mapped[str] = mapped_column(String(32))
    # Set while the delivery is archived (read-only, out of the list and the board). Not to be
    # confused with TaskCard.is_archived, which marks cards that reached Production.
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, index=True)
    # Login shown as the author; archived_by_id is null on rows archived before user accounts (shown as legacy).
    archived_by: Mapped[str | None] = mapped_column(String(200), default=None)
    archived_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), default=None)
    archive_reason: Mapped[str | None] = mapped_column(Text, default=None)
    # Immutable audit copy of the report, written when archived (ADR-0005); the report of an
    # archived delivery is served from it.
    report_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONType, default=None)

    project: Mapped["Project"] = relationship(back_populates="deliveries")
    stages: Mapped[list["DeliveryStageData"]] = relationship(
        back_populates="delivery", cascade="all, delete-orphan", order_by="DeliveryStageData.created_at"
    )
    cards: Mapped[list["TaskCard"]] = relationship(back_populates="delivery", cascade="all, delete-orphan")
    archive_events: Mapped[list["DeliveryArchiveEvent"]] = relationship(
        cascade="all, delete-orphan", order_by="DeliveryArchiveEvent.created_at"
    )
    # The discover idea this delivery was confirmed from (feature 019); load it explicitly.
    source_idea: Mapped["DiscoverIdea | None"] = relationship(
        primaryjoin="Delivery.id == foreign(DiscoverIdea.delivery_id)", viewonly=True, uselist=False
    )

    @property
    def source_idea_id(self) -> uuid.UUID | None:
        """Id of `source_idea`, which must be loaded (deliveries.get_delivery does)."""
        return self.source_idea.id if self.source_idea is not None else None


class DeliveryStageData(UUIDPrimaryKey, Timestamps, Base):
    """Artifact produced in one refinement phase (discovery notes, studies, ADR, task list)."""

    __tablename__ = "delivery_stage_data"
    __table_args__ = (UniqueConstraint("delivery_id", "phase"),)

    delivery_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("deliveries.id", ondelete="CASCADE"), index=True)
    phase: Mapped[str] = mapped_column(String(32))
    status: Mapped[StageStatus] = mapped_column(str_enum(StageStatus), default=StageStatus.DRAFT)
    content: Mapped[str] = mapped_column(Text, default="")
    # Structured artifacts, e.g. {"tasks": [{"title", "description"}]} for the task breakdown.
    artifacts: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    # Set while the phase is `waiting_slot` (feature 028): orders the project's slot queue.
    queued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    delivery: Mapped[Delivery] = relationship(back_populates="stages")
