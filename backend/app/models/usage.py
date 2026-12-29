"""Claude usage of each execution run by the runner (feature 020, ADR-0013).

One `UsageRecord` per finished agent run (card or epic step) or discover turn, created when the
runner reports it. The fields the dashboard filters and groups by are copied from the execution, so
aggregating never reads JSON snapshots and survives the agent's deletion.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, SmallInteger, String
from sqlalchemy import UniqueConstraint, false, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import UsageSource, UsageState, UsageTriageDecision
from app.models.mixins import Timestamps, UUIDPrimaryKey
from app.models.types import JSONType, str_enum

COST = Numeric(14, 6)


class UsageRecord(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "usage_records"
    __table_args__ = (
        # Deleting the run or turn leaves both null (SET NULL), so only "both set" is invalid.
        CheckConstraint("agent_run_id IS NULL OR discover_turn_id IS NULL", name="run_xor_turn"),
        CheckConstraint("state = 'complete' OR cost_usd IS NULL", name="cost_only_when_complete"),
        UniqueConstraint("agent_run_id", "attempt_index", name="uq_usage_records_agent_run_attempt"),
        UniqueConstraint("discover_turn_id", "attempt_index", name="uq_usage_records_discover_turn_attempt"),
        Index("ix_usage_records_occurred_at_project_id", "occurred_at", "project_id"),
        # The call groups of one project in a period.
        Index("ix_usage_records_project_id_occurred_at", "project_id", "occurred_at"),
        # Grouping by stage + agent, and ordering the groups by cost.
        Index(
            "ix_usage_records_project_id_stage_kind_stage_key_agent_name",
            "project_id",
            "stage_kind",
            "stage_key",
            "agent_name",
        ),
        Index("ix_usage_records_project_id_cost_usd", "project_id", "cost_usd"),
        Index("ix_usage_records_project_id_epic_id", "project_id", "epic_id"),
        Index("ix_usage_records_project_id_repository_id", "project_id", "repository_id"),
    )

    agent_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="SET NULL"), default=None
    )
    attempt_index: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    discover_turn_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("discover_turns.id", ondelete="SET NULL"), default=None
    )
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    # The epic the usage belongs to; kept apart from the run so it survives deleting the card or run.
    epic_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("epics.id", ondelete="SET NULL"), default=None)
    # The card's repository link (D18); NULL for the project level (discover, technical, card generation, epic and
    # backend calls). Kept apart from the run so it survives deleting the card or run.
    repository_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("project_repositories.id", ondelete="SET NULL"), default=None
    )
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
    # Where `cost_usd` came from: `cli` (the CLI's estimate) or, later, a price calculated from the catalog.
    cost_source: Mapped[str] = mapped_column(String(20), default="cli", server_default="cli")
    duration_ms: Mapped[int | None] = mapped_column(Integer, default=None)
    num_turns: Mapped[int | None] = mapped_column(Integer, default=None)
    # Call detail (registro de chamadas, D1). The stage is kept as text so the call outlives the board
    # and its columns; every field is NULL on calls recorded before it existed.
    stage_kind: Mapped[str | None] = mapped_column(String(32), default=None)
    stage_key: Mapped[str | None] = mapped_column(String(100), default=None)
    stage_label: Mapped[str | None] = mapped_column(String(200), default=None)
    output_chars: Mapped[int | None] = mapped_column(BigInteger, default=None)
    output_kind: Mapped[str | None] = mapped_column(String(32), default=None)
    tool_signature: Mapped[str | None] = mapped_column(String(200), default=None)
    # The run this one re-executes (D6); a plain reference that is cleared if that run goes away.
    retry_of_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="SET NULL"), default=None
    )
    # False for calls without per-step detail (older runners, discover turns).
    steps_reported: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    steps_count: Mapped[int | None] = mapped_column(Integer, default=None)
    mechanical_steps: Mapped[int | None] = mapped_column(Integer, default=None)
    tool_call_count: Mapped[int | None] = mapped_column(Integer, default=None)
    # Who made the steps (epic f8e061c6, D4). `origin_reported` is true only when the call has steps and every one has an
    # origin (main agent or subagent); then the counters below are set, once, when the call is recorded. Otherwise they
    # stay NULL: older runners, other harnesses, platform calls and calls with a step of unknown origin.
    origin_reported: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    main_steps: Mapped[int | None] = mapped_column(Integer, default=None)
    subagent_steps: Mapped[int | None] = mapped_column(Integer, default=None)
    main_input_tokens: Mapped[int | None] = mapped_column(BigInteger, default=None)
    main_output_tokens: Mapped[int | None] = mapped_column(BigInteger, default=None)
    main_cache_read_tokens: Mapped[int | None] = mapped_column(BigInteger, default=None)
    main_cache_write_tokens: Mapped[int | None] = mapped_column(BigInteger, default=None)
    subagent_input_tokens: Mapped[int | None] = mapped_column(BigInteger, default=None)
    subagent_output_tokens: Mapped[int | None] = mapped_column(BigInteger, default=None)
    subagent_cache_read_tokens: Mapped[int | None] = mapped_column(BigInteger, default=None)
    subagent_cache_write_tokens: Mapped[int | None] = mapped_column(BigInteger, default=None)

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
    cost_source: Mapped[str] = mapped_column(String(20), default="cli", server_default="cli")


class UsageRecordStep(UUIDPrimaryKey, Base):
    """One model turn of a call (registro de chamadas, D1)."""

    __tablename__ = "usage_record_steps"
    __table_args__ = (UniqueConstraint("usage_record_id", "position"),)

    usage_record_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("usage_records.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    model: Mapped[str | None] = mapped_column(String(200), default=None)
    input_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    output_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cache_write_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    text_chars: Mapped[int | None] = mapped_column(BigInteger, default=None)
    tools: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list)
    # `main` or `subagent`; NULL when the runner did not say (older runners, other harnesses).
    origin: Mapped[str | None] = mapped_column(String(16), default=None)


class UsageRecordPromptParts(Base):
    """Characters of each part of the prompt of a card call, as the runner delimits them under `scheme` (epic f8e061c6,
    D8). One row per call, only for card calls of a runner that measures its prompt: older calls have none, and nothing
    is estimated. Sizes only, never content, and no API or screen reads it."""

    __tablename__ = "usage_record_prompt_parts"

    usage_record_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("usage_records.id", ondelete="CASCADE"), primary_key=True
    )
    scheme: Mapped[int] = mapped_column(SmallInteger)
    agent_chars: Mapped[int] = mapped_column(Integer)
    card_chars: Mapped[int] = mapped_column(Integer)
    epic_chars: Mapped[int] = mapped_column(Integer)
    instructions_chars: Mapped[int] = mapped_column(Integer)
    handoff_chars: Mapped[int] = mapped_column(Integer, default=0)
    chained_chars: Mapped[int] = mapped_column(Integer, default=0)
    # Scheme 2 (epic 04edd5a0, D15): nullable so scheme 1 rows stay untouched.
    context_chars: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    platform_notices_chars: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)


class UsageTriage(UUIDPrimaryKey, Timestamps, Base):
    """The current decision for a group of calls: stage + agent (D9). No history is kept.

    The agent is identified by `agent_id`, or by `agent_name` once the agent is deleted; the two
    partial unique indexes keep one row per group in both cases.
    """

    __tablename__ = "usage_triages"
    __table_args__ = (
        Index(
            "uq_usage_triages_group_agent",
            "project_id",
            "stage_kind",
            "stage_key",
            "agent_id",
            unique=True,
            postgresql_where=text("agent_id IS NOT NULL"),
            sqlite_where=text("agent_id IS NOT NULL"),
        ),
        Index(
            "uq_usage_triages_group_deleted_agent",
            "project_id",
            "stage_kind",
            "stage_key",
            "agent_name",
            unique=True,
            postgresql_where=text("agent_id IS NULL"),
            sqlite_where=text("agent_id IS NULL"),
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    stage_kind: Mapped[str] = mapped_column(String(32))
    stage_key: Mapped[str] = mapped_column(String(100))
    agent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agents.id", ondelete="SET NULL"), default=None)
    agent_name: Mapped[str] = mapped_column(String(200))
    # Version of the agent when the decision was made; compared with the group's latest call.
    agent_version: Mapped[int | None] = mapped_column(Integer, default=None)
    decision: Mapped[UsageTriageDecision] = mapped_column(str_enum(UsageTriageDecision))
    note: Mapped[str | None] = mapped_column(String(280), default=None)
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), default=None)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
