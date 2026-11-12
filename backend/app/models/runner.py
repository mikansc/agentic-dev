import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import Timestamps, UUIDPrimaryKey
from app.models.types import JSONType


class Runner(UUIDPrimaryKey, Timestamps, Base):
    """A Local Runner machine of a user, authenticated by that user's runner-scoped token (AD-134)."""

    __tablename__ = "runners"
    __table_args__ = (CheckConstraint("max_parallel BETWEEN 1 AND 8", name="max_parallel_range"),)

    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # One runner per token: revoking a token does not delete the machine (AD-135 owns that lifecycle).
    token_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("personal_access_tokens.id", ondelete="CASCADE"), unique=True, index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    # Card and epic jobs this machine runs at once (1..8); AD-137 applies it at dispatch.
    max_parallel: Mapped[int] = mapped_column(Integer, default=2, server_default="2")
    version: Mapped[str | None] = mapped_column(String(50), default=None)
    system_info: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    online: Mapped[bool] = mapped_column(Boolean, default=False)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
