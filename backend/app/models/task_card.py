import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import CardStatus, KanbanColumn, LogStream
from app.models.mixins import Timestamps, UUIDPrimaryKey, utcnow
from app.models.types import str_enum

if TYPE_CHECKING:
    from app.models.delivery import Delivery


class TaskCard(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "task_cards"

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    # None = standalone card, created straight on the board (feature 014).
    delivery_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("deliveries.id", ondelete="CASCADE"), index=True, default=None
    )
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    column: Mapped[KanbanColumn] = mapped_column(str_enum(KanbanColumn), default=KanbanColumn.BACKLOG)
    position: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[CardStatus] = mapped_column(str_enum(CardStatus), default=CardStatus.IDLE)
    branch_name: Mapped[str | None] = mapped_column(String(200), default=None)
    commit_hash: Mapped[str | None] = mapped_column(String(64), default=None)
    last_summary: Mapped[str | None] = mapped_column(Text, default=None)
    last_error: Mapped[str | None] = mapped_column(Text, default=None)
    # Identifies the in-flight job so stale JOB_FINISHED messages (from a cancelled run) are ignored.
    current_job_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    # Chain step a queued restart resumes from (feature 016); None = the whole chain.
    resume_step_index: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    delivery: Mapped["Delivery | None"] = relationship(back_populates="cards")
    logs: Mapped[list["AgentRunLog"]] = relationship(
        back_populates="card", cascade="all, delete-orphan", order_by="AgentRunLog.seq"
    )


class AgentRunLog(UUIDPrimaryKey, Base):
    """A chunk of streamed output for a card's agent run."""

    __tablename__ = "agent_run_logs"

    card_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("task_cards.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[uuid.UUID] = mapped_column(index=True)
    column: Mapped[KanbanColumn] = mapped_column(str_enum(KanbanColumn))
    seq: Mapped[int] = mapped_column(Integer, default=0)
    stream: Mapped[LogStream] = mapped_column(str_enum(LogStream), default=LogStream.STDOUT)
    chunk: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    card: Mapped[TaskCard] = relationship(back_populates="logs")
