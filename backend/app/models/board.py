import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import (
    BOARD_DESCRIPTION_MAX,
    BOARD_NAME_MAX,
    BOARD_PREFIX_MAX,
    COLUMN_DESCRIPTION_MAX,
    COLUMN_KEY_MAX,
    COLUMN_NAME_MAX,
    ColumnRole,
)
from app.models.mixins import Timestamps, UUIDPrimaryKey
from app.models.types import str_enum

if TYPE_CHECKING:
    from app.models.project import Project


class KanbanBoard(UUIDPrimaryKey, Timestamps, Base):
    """One Kanban board of a project (feature 026, ADR-0016); exactly one per project is the default."""

    __tablename__ = "kanban_boards"
    __table_args__ = (
        UniqueConstraint("project_id", "prefix", name="uq_kanban_boards_project_prefix"),
        # At most one default per project; the service keeps at least one.
        Index(
            "uq_kanban_boards_default",
            "project_id",
            unique=True,
            postgresql_where=text("is_default"),
            sqlite_where=text("is_default"),
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    # Immutable; forms the readable card keys (PREFIX-N).
    prefix: Mapped[str] = mapped_column(String(BOARD_PREFIX_MAX))
    name: Mapped[str] = mapped_column(String(BOARD_NAME_MAX))
    description: Mapped[str | None] = mapped_column(String(BOARD_DESCRIPTION_MAX), nullable=True, default=None)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    # Only grows: card numbers are never reused, not even after a card is deleted (research R5).
    next_card_number: Mapped[int] = mapped_column(Integer, default=1)
    # Bumped on every save of the columns; PUT /columns must send the current value.
    columns_version: Mapped[int] = mapped_column(Integer, default=0)
    # Repository a new card of the board targets when the request names none (D7); an active link of the
    # project, cleared when that link is unlinked.
    default_repository_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("project_repositories.id", ondelete="SET NULL"), nullable=True, default=None
    )

    project: Mapped["Project"] = relationship(back_populates="boards")
    columns: Mapped[list["BoardColumn"]] = relationship(
        cascade="all, delete-orphan", order_by="BoardColumn.position", back_populates="board"
    )


class BoardColumn(UUIDPrimaryKey, Timestamps, Base):
    """One column of a board. `key` never changes and is what cards, steps, runs and logs store.

`role` says which column is the initial one (new cards land there), which is the final one and which are free; every
board has exactly one initial and one final column and the rules read the role, never the key (issue #681).

    Removing a free column only sets `removed_at`, so archived cards keep showing its last name (R10).
    """

    __tablename__ = "board_columns"
    __table_args__ = (UniqueConstraint("board_id", "key", name="uq_board_columns_board_key"),)

    board_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("kanban_boards.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(COLUMN_KEY_MAX))
    name: Mapped[str] = mapped_column(String(COLUMN_NAME_MAX))
    description: Mapped[str | None] = mapped_column(String(COLUMN_DESCRIPTION_MAX), nullable=True, default=None)
    position: Mapped[int] = mapped_column(Integer)
    role: Mapped[ColumnRole] = mapped_column(str_enum(ColumnRole), default=ColumnRole.FREE)
    auto_advance: Mapped[bool] = mapped_column(Boolean, default=False)
    # Options of the final column only (issue #681); always false elsewhere. `auto_merge` merges an epic card's PR on
    # entering the column; `auto_archive` archives the card on a successful run, or on entering it without agents.
    auto_merge: Mapped[bool] = mapped_column(Boolean, default=False)
    auto_archive: Mapped[bool] = mapped_column(Boolean, default=False)
    # Opens (or reuses) the card's PR before the column's agents; at most one column per board (issue #683).
    open_pr: Mapped[bool] = mapped_column(Boolean, default=False)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    board: Mapped[KanbanBoard] = relationship(back_populates="columns")
