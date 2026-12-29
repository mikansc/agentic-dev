import uuid
from typing import Any

from sqlalchemy import ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.enums import COLUMN_KEY_MAX, HandoffOrigin
from app.models.mixins import Timestamps, UUIDPrimaryKey
from app.models.types import JSONType, str_enum


class CardHandoff(UUIDPrimaryKey, Timestamps, Base):
    """One immutable version of the handoff a column left for a card (feature 027, ADR-0017).

    Versions count up per (card, column); editing creates a new one. The next consuming column gets
    the newest version of any other column of the card's board (research R5).
    """

    __tablename__ = "card_handoffs"
    __table_args__ = (
        UniqueConstraint("card_id", "seq", name="uq_card_handoffs_card_seq"),
        Index("ix_card_handoffs_card_created", "card_id", "created_at"),
        # NULLs (rows before 0067) never collide in either database.
        UniqueConstraint("card_id", "seq", name="uq_card_handoffs_card_seq"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    card_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("task_cards.id", ondelete="CASCADE"))
    board_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("kanban_boards.id", ondelete="CASCADE"))
    column_key: Mapped[str] = mapped_column(String(COLUMN_KEY_MAX))
    # Legacy per-(card, column) counter, still written, no longer unique (epic 04edd5a0, D12).
    version: Mapped[int] = mapped_column(Integer)
    # Monotonic per card: the newest version of an agent is the one with the highest `seq` (D3).
    seq: Mapped[int] = mapped_column(Integer, default=0)
    # The author agent; no FK, so deleting the agent keeps its versions valid (D3).
    agent_id: Mapped[uuid.UUID | None] = mapped_column(default=None, index=True)
    agent_version: Mapped[int | None] = mapped_column(Integer, default=None)
    agent_name: Mapped[str | None] = mapped_column(String(255), default=None)
    step_index: Mapped[int | None] = mapped_column(Integer, default=None)
    # Composition/production warnings, e.g. [{"code", "detail"}].
    warnings: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONType, default=None)
    # {summary, decisions, pending, risks, extras}, validated by app.schemas.handoff.HandoffContent.
    content: Mapped[dict[str, Any]] = mapped_column(JSONType)
    origin: Mapped[HandoffOrigin] = mapped_column(str_enum(HandoffOrigin))
    agent_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="SET NULL"), default=None
    )
    edited_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), default=None)
    # Pointers the handoff leaves (files, commits, PR, checks), validated by app.schemas.handoff.HandoffRefs;
    # NULL when there are none and for versions saved before migration 0061 (epic 3d19367b, D1).
    refs: Mapped[dict[str, Any] | None] = mapped_column(JSONType, default=None)
    # What became of the references the agent declared: accepted | discarded | absent | recovered.
    agent_refs_status: Mapped[str | None] = mapped_column(String(32), default=None)

    # Producer of the version and its place in the chain (epic 04edd5a0, D3). All NULL for versions saved before
    # migration 0067; `seq` counts up per card and is unique with it.
    agent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agents.id", ondelete="SET NULL"), default=None)
    agent_version: Mapped[int | None] = mapped_column(Integer, default=None)
    agent_name: Mapped[str | None] = mapped_column(String(200), default=None)
    step_index: Mapped[int | None] = mapped_column(Integer, default=None)
    seq: Mapped[int | None] = mapped_column(Integer, default=None)
    warnings: Mapped[list[dict[str, str]] | None] = mapped_column(JSONType, default=None)
