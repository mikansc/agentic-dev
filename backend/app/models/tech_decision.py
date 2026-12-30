"""The technical epic: rounds of the technical chat and the versioned decisions they produce (feature 029, R4).

A decision keeps a stable key (`D1`, `D2`…) across rounds; every round that changes it adds a version.

Archived rows (`archived_at`, recomeçar conversas D1/D8) keep their epic for the history; the unique keys
only hold among active rows, so a new technical conversation can reuse round numbers, keys and versions.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import DecisionReviewState, TechRoundKind
from app.models.mixins import Timestamps, UUIDPrimaryKey, utcnow
from app.models.types import JSONType, str_enum

DECISION_TITLE_MAX = 200
ACTIVE = text("archived_at IS NULL")


def _active_unique(name: str, *columns: str) -> Index:
    return Index(name, *columns, unique=True, sqlite_where=ACTIVE, postgresql_where=ACTIVE)


class Archivable:
    """Set by a restart that discarded the row (recomeçar conversas, D1)."""

    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    restart_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("discover_restarts.id", ondelete="SET NULL"), default=None
    )


class TechRound(UUIDPrimaryKey, Archivable, Base):
    """One cycle of the technical chat: the initial refinement or a review of some decisions."""

    __tablename__ = "tech_rounds"
    __table_args__ = (
        _active_unique("uq_tech_rounds_epic_seq", "epic_id", "seq"),
        # At most one open round per epic.
        Index(
            "ix_tech_rounds_one_open",
            "epic_id",
            unique=True,
            sqlite_where=text("closed_at IS NULL"),
            postgresql_where=text("closed_at IS NULL"),
        ),
    )

    epic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("epics.id", ondelete="CASCADE"))
    kind: Mapped[TechRoundKind] = mapped_column(str_enum(TechRoundKind))
    seq: Mapped[int] = mapped_column(Integer)
    # [{"key": "D2", "comment": str | None}]; empty on the initial round.
    scope: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list)
    # Keys the agent changed although they were not in the scope.
    changed_outside_scope: Mapped[list[str]] = mapped_column(JSONType, default=list)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), default=None)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    # The epic's technical summary when the round closed, restored when a restart discards later rounds.
    summary_snapshot: Mapped[str | None] = mapped_column(Text, default=None)
    # The user's goal of a complement round (mandatory there, empty on the others).
    objective: Mapped[str | None] = mapped_column(Text, default=None)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)


class TechDecision(UUIDPrimaryKey, Timestamps, Archivable, Base):
    __tablename__ = "tech_decisions"
    __table_args__ = (_active_unique("uq_tech_decisions_epic_key", "epic_id", "key"),)

    epic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("epics.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(10))
    position: Mapped[int] = mapped_column(Integer)
    current_version: Mapped[int] = mapped_column(Integer, default=1)
    review_state: Mapped[DecisionReviewState] = mapped_column(
        str_enum(DecisionReviewState), default=DecisionReviewState.APPROVED
    )
    review_comment: Mapped[str | None] = mapped_column(Text, default=None)
    # Seq of the round that changed it outside its scope: the "changed in this round" badge.
    changed_in_round_seq: Mapped[int | None] = mapped_column(Integer, default=None)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    # Active versions only: a restart that reverts a round archives its versions but keeps the decision, and
    # the next version reuses their numbers (recomeçar conversas, D9). Versions are added to the session,
    # never through this list; the database cascades their deletion.
    versions: Mapped[list["TechDecisionVersion"]] = relationship(
        primaryjoin="and_(TechDecision.id == TechDecisionVersion.decision_id, TechDecisionVersion.archived_at.is_(None))",
        viewonly=True,
        order_by="TechDecisionVersion.version",
        lazy="raise",
    )


class TechDecisionVersion(UUIDPrimaryKey, Archivable, Base):
    __tablename__ = "tech_decision_versions"
    __table_args__ = (_active_unique("uq_tech_decision_versions_decision_version", "decision_id", "version"),)

    decision_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tech_decisions.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    round_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tech_rounds.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(DECISION_TITLE_MAX))
    description: Mapped[str] = mapped_column(Text)
    requirement_refs: Mapped[list[str]] = mapped_column(JSONType, default=list)
    repository_ids: Mapped[list[str]] = mapped_column(JSONType, default=list, server_default="[]")
    cross_cutting: Mapped[bool] = mapped_column(Boolean, default=False)
    tradeoffs: Mapped[str] = mapped_column(Text)
    impacts: Mapped[str] = mapped_column(Text)
    adr: Mapped[str | None] = mapped_column(Text, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
