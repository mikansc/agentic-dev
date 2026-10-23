import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import Timestamps, UUIDPrimaryKey
from app.models.types import JSONType


class Runner(UUIDPrimaryKey, Timestamps, Base):
    """A Local Runner that has registered for a project (one row per runner name)."""

    __tablename__ = "runners"

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    system_info: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    online: Mapped[bool] = mapped_column(Boolean, default=False)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
