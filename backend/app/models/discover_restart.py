"""A restart of an agent conversation from one of its messages (recomeçar conversas, D1).

The message and everything after it are archived (`archived_at` / `restart_id`), never deleted:
this row is the audit of who restarted, when, from where and what it discarded.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import UUIDPrimaryKey, utcnow
from app.models.types import JSONType


class DiscoverRestart(UUIDPrimaryKey, Base):
    __tablename__ = "discover_restarts"

    idea_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("discover_ideas.id", ondelete="CASCADE"), index=True)
    # The message the conversation was restarted from (archived by this restart).
    message_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("discover_messages.id", ondelete="SET NULL"), default=None
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), default=None)
    # The impact shown in the preview, as applied: {"messages_count", "draft_discarded"}.
    impact: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
