import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.enums import EpicArchiveAction
from app.models.mixins import UUIDPrimaryKey, utcnow
from app.models.types import str_enum


class EpicArchiveEvent(UUIDPrimaryKey, Base):
    """One archive or unarchive of an epic; append-only history shown in the report."""

    __tablename__ = "epic_archive_events"

    epic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("epics.id", ondelete="CASCADE"), index=True)
    action: Mapped[EpicArchiveAction] = mapped_column(str_enum(EpicArchiveAction))
    reason: Mapped[str | None] = mapped_column(Text, default=None)
    actor: Mapped[str] = mapped_column(String(200))
    # Null on events recorded before user accounts (feature 012): `actor` is then a legacy name.
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), default=None)
    # Epic status when the event happened; the phase name on events migrated from deliveries.
    status: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class EpicDeletion(UUIDPrimaryKey, Base):
    """Trace of a permanently deleted epic. No FK to epics, so it outlives the row."""

    __tablename__ = "epic_deletions"

    epic_id: Mapped[uuid.UUID]
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    deleted_by: Mapped[str] = mapped_column(String(200))
    deleted_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), default=None)
    deleted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
