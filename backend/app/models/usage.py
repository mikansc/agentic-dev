"""Claude usage of each execution run by the runner (feature 020, ADR-0013).

One `UsageRecord` per finished agent run (card or epic step) or discover turn, created when the
runner reports it. The fields the dashboard filters and groups by are copied from the execution, so
aggregating never reads JSON snapshots and survives the agent's deletion.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, String
from sqlalchemy import UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import UsageSource, UsageState
from app.models.mixins import Timestamps, UUIDPrimaryKey
from app.models.types import str_enum

COST = Numeric(14, 6)


class UsageRecord(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "usage_records"
    __table_args__ = (
        # Deleting the run or turn leaves both null (SET NULL), so only "both set" is invalid.
        CheckConstraint("agent_run_id IS NULL OR discover_turn_id IS NULL", name="run_xor_turn"),
        CheckConstraint("state = 'complete' OR cost_usd IS NULL", name="cost_only_when_complete"),
        Index("ix_usage_records_occurred_at_project_id", "occurred_at", "project_id"),
        Index("ix_usage_records_project_id_epic_id", "project_id", "epic_id"),
    )

    agent_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="SET NULL"), unique=True, default=None
    )
    discover_turn_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("discover_turns.id", ondelete="SET NULL"), unique=True, default=None
    )
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    # The epic the usage belongs to; kept apart from the run so it survives deleting the card or run.
    epic_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("epics.id", ondelete="SET NULL"), default=None)
    source: Mapped[UsageSource] = mapped_column(str_enum(UsageSource))
    agent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agents.id", ondelete="SET NULL"), default=None)
    agent_name: Mapped[str] = mapped_column(String(200))
    agent_version: Mapped[int | None] = mapped_column(Integer, default=None)
    run_status: Mapped[str] = mapped_column(String(20))
    # When the execution started: the day it counts on in the dashboard.
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    state: Mapped[UsageState] = mapped_column(str_enum(UsageState))
    input_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    output_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cache_write_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    # The CLI's estimate at API prices; only known when the run reached its final `result` event.
    cost_usd: Mapped[Decimal | None] = mapped_column(COST, default=None)
    duration_ms: Mapped[int | None] = mapped_column(Integer, default=None)
    num_turns: Mapped[int | None] = mapped_column(Integer, default=None)

    models: Mapped[list["UsageRecordModel"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="UsageRecordModel.model", lazy="selectin"
    )


class UsageRecordModel(UUIDPrimaryKey, Base):
    """The share of an execution's usage of one model (`modelUsage`)."""

    __tablename__ = "usage_record_models"
    __table_args__ = (UniqueConstraint("usage_record_id", "model"),)

    usage_record_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("usage_records.id", ondelete="CASCADE"), index=True)
    model: Mapped[str] = mapped_column(String(200))
    input_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    output_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cache_write_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cost_usd: Mapped[Decimal | None] = mapped_column(COST, default=None)
