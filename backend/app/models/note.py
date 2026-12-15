"""Personal notes per user, optionally linked to a project (epic bc12fa44, D1)."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.enums import NoteStatus
from app.models.mixins import Timestamps, UUIDPrimaryKey
from app.models.types import str_enum

NOTE_TEXT_MAX = 20_000


class Note(UUIDPrimaryKey, Timestamps, Base):
    """Personal note owned by a single user; lifecycle is restricted to `active` and `archived`."""

    __tablename__ = "notes"
    __table_args__ = (
        Index("ix_notes_user_status_updated", "user_id", "status", "updated_at"),
        Index("ix_notes_user_project_updated", "user_id", "project_id", "updated_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, default=None
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[NoteStatus] = mapped_column(
        str_enum(NoteStatus),
        default=NoteStatus.ACTIVE,
        server_default=NoteStatus.ACTIVE.value,
        nullable=False,
    )
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, default=None)
