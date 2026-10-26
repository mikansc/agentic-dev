import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.enums import AuditEventType
from app.models.mixins import UUIDPrimaryKey, utcnow
from app.models.types import JSONType, str_enum


class AuditEvent(UUIDPrimaryKey, Base):
    """Append-only trail of logins and user management, shown to admins (FR-024a)."""

    __tablename__ = "audit_events"

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    type: Mapped[AuditEventType] = mapped_column(str_enum(AuditEventType))
    # None = the system (root creation) or an unknown person (refused login).
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), default=None)
    target_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), default=None)
    # The GitHub account that tried to sign in (refusals).
    github_login: Mapped[str | None] = mapped_column(String(100), default=None)
    # Refusal code, e.g. email_not_authorized.
    reason: Mapped[str | None] = mapped_column(String(50), default=None)
    details: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
