import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.enums import DeliveryArchiveAction, DeliveryPhase
from app.models.mixins import UUIDPrimaryKey, utcnow
from app.models.types import str_enum


class DeliveryArchiveEvent(UUIDPrimaryKey, Base):
    """One archive or unarchive of a delivery; append-only history shown in the report."""

    __tablename__ = "delivery_archive_events"

    delivery_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("deliveries.id", ondelete="CASCADE"), index=True)
    action: Mapped[DeliveryArchiveAction] = mapped_column(str_enum(DeliveryArchiveAction))
    reason: Mapped[str | None] = mapped_column(Text, default=None)
    actor: Mapped[str] = mapped_column(String(200))
    phase: Mapped[DeliveryPhase] = mapped_column(str_enum(DeliveryPhase))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DeliveryDeletion(UUIDPrimaryKey, Base):
    """Trace of a permanently deleted delivery. No FK to deliveries, so it outlives the row."""

    __tablename__ = "delivery_deletions"

    delivery_id: Mapped[uuid.UUID]
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    deleted_by: Mapped[str] = mapped_column(String(200))
    deleted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
