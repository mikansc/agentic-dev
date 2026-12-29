import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import inspect
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import COLUMN_KEY_MAX, INITIAL_KEY, CardStatus, CardType, LogStream
from app.models.mixins import Timestamps, UUIDPrimaryKey, utcnow
from app.models.types import JSONType, str_enum

from app.models.epic import Epic
from app.models.project_repository import ProjectRepository
from app.models.user import User

if TYPE_CHECKING:
    from app.models.board import KanbanBoard


class TaskCard(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "task_cards"
    __table_args__ = (
        UniqueConstraint("board_id", "number", name="uq_task_cards_board_number"),
        Index("ix_task_cards_project_queued", "project_id", "queued_at"),
        # At most one controller card (type='epic') per epic (ADR fefb9785-D2, RF-03, RNF-01).
        Index(
            "uq_task_cards_epic_controller",
            "epic_id",
            unique=True,
            sqlite_where=text("type = 'epic' AND epic_id IS NOT NULL"),
            postgresql_where=text("type = 'epic' AND epic_id IS NOT NULL"),
        ),
        # Every card targets one repository of the project; only the epic's controller card has none (D7, D8).
        CheckConstraint("type = 'epic' OR repository_id IS NOT NULL", name="repository_unless_epic"),
        # Finalized cards listing: (project_id, archived_at, id) WHERE is_archived (D6, RNF-03).
        Index(
            "ix_task_cards_project_archived",
            "project_id",
            "archived_at",
            "id",
            sqlite_where=text("is_archived"),
            postgresql_where=text("is_archived"),
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    # None = standalone card, created straight on the board (feature 014). Epic cards may live on
    # any board of the project (feature 029).
    epic_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("epics.id", ondelete="CASCADE"), index=True, default=None
    )
    # Who asked for this card's work; filled at dispatch (AD-137). Null on legacy rows.
    requested_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    # Traceability of epic cards: PRD requirement ids and technical decision keys the card serves.
    requirement_refs: Mapped[list[str]] = mapped_column(JSONType, default=list)
    decision_keys: Mapped[list[str]] = mapped_column(JSONType, default=list)
    # The repository link the card's work runs in (epic 1e9a218d, D7). No cascade: unlinking keeps the row,
    # and the unlink is refused while unarchived cards target it. None only on the epic's controller (D8).
    repository_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("project_repositories.id"), index=True, default=None
    )
    # Optional GitHub issue number linked to the card (ADR ebeccf26-D1, RF-01); it lives in `repository_id`.
    github_issue_number: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    # The card's pull request (to the epic's feature branch, or to the base branch) and its merge.
    pr_url: Mapped[str | None] = mapped_column(Text, default=None)
    pr_merged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    # Merging the card's PR into its epic's feature branch conflicted: the card went back to an agent
    # column to resolve it (US5). Cleared once the PR is merged.
    merge_conflict_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    # Platform instructions the card carries to its agents, independent of their context manifest (epic 04edd5a0, D8):
    # `[{kind: "merge_conflict", text}]` while the merge conflict is open; cleared once the PR is merged.
    platform_notices: Mapped[list[dict[str, str]] | None] = mapped_column(JSONType, default=None)
    # The card never changes board (feature 026); `number` is sequential per board and never reused.
    board_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("kanban_boards.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    # Whether entering a column, auto-advance and a finished job may dispatch agents (D2). Off blocks
    # only those automatic dispatches: retry and restart keep running agents.
    agentic_execution: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true(), nullable=False)
    # What the card is (D1): four fixed keys, Tarefa by default. No index and no CHECK, like the other
    # str enums; the REST schema rejects unknown values at the border.
    type: Mapped[CardType] = mapped_column(str_enum(CardType), default=CardType.TASK, server_default="task")
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    # Key of a column of the card's board (ADR-0016).
    column: Mapped[str] = mapped_column(String(COLUMN_KEY_MAX), default=INITIAL_KEY)
    position: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[CardStatus] = mapped_column(str_enum(CardStatus), default=CardStatus.IDLE)
    branch_name: Mapped[str | None] = mapped_column(String(200), default=None)
    commit_hash: Mapped[str | None] = mapped_column(String(64), default=None)
    last_summary: Mapped[str | None] = mapped_column(Text, default=None)
    last_error: Mapped[str | None] = mapped_column(Text, default=None)
    # Identifies the in-flight job so stale JOB_FINISHED messages (from a cancelled run) are ignored.
    current_job_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    # The machine and protocol that own `current_job_id` (v15): after a backend restart the grace only
    # covers v15 jobs, and the kept job expires when this machine reconnects without claiming it.
    current_runner_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    current_runner_protocol_version: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    # Chain step a queued restart resumes from (feature 016); None = the whole chain.
    resume_step_index: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    # Play run in progress or queued (feature 016): the isolated step and its agent; None = whole chain.
    isolated_step_index: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    # No FK: the requested agent is revalidated against the chain on dispatch.
    isolated_agent_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True, default=None)
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    # Set while the card is `queued` or `waiting_slot` (feature 028): orders the project's slot queue.
    queued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    # When the card last lost the machine running it (v15, runner disconnections): the auto-resume only
    # takes cards whose disconnect is recent, so an old failure is not replayed on a reconnection.
    runner_disconnected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    # Automatic retries after `runner_disconnected` (v15): capped per card inside the window, so a machine
    # that keeps dropping the same job stops being retried without the user's intervention.
    auto_resume_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    auto_resume_window_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    # Set while an automatic resume waits in the queue: its drain dispatch links the new runs as a retry.
    auto_resume_pending: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)

    # Always loaded with the card: its readable key needs the board prefix.
    board: Mapped["KanbanBoard"] = relationship(lazy="joined", innerjoin=True)
    # Joined like the board: card reads show the epic's title (feature 029).
    epic: Mapped["Epic | None"] = relationship(back_populates="cards", lazy="joined")
    # Joined too: the board tells the user's queued cards from a colleague's (D13). Set it with the id.
    requested_by_user: Mapped["User | None"] = relationship(lazy="joined")
    # Joined like the board: card reads show the repository's label (D20). Set it with the id.
    repository_link: Mapped[ProjectRepository | None] = relationship(lazy="joined")
    logs: Mapped[list["AgentRunLog"]] = relationship(
        back_populates="card", cascade="all, delete-orphan", order_by="AgentRunLog.seq"
    )

    @property
    def epic_title(self) -> str | None:
        """Title of the epic when it is loaded (it is joined on every query); None otherwise, never a lazy load."""
        epic = inspect(self).attrs.epic.loaded_value
        return epic.title if isinstance(epic, Epic) else None

    @property
    def requested_by(self) -> User | None:
        """Who asked for the card's work when that user is loaded with the card; never a lazy load, and
        None while the loaded user is not the current `requested_by_id` (changed and not reloaded)."""
        user = inspect(self).attrs.requested_by_user.loaded_value
        return user if isinstance(user, User) and user.id == self.requested_by_id else None

    @property
    def repository(self) -> ProjectRepository | None:
        """The card's repository link when it is loaded with the card; never a lazy load, and None while the
        loaded link is not the current `repository_id` (changed and not reloaded)."""
        link = inspect(self).attrs.repository_link.loaded_value
        return link if isinstance(link, ProjectRepository) and link.id == self.repository_id else None

    @property
    def issue(self) -> dict[str, object] | None:
        """Issue reference resolved against the card's repository link when loaded; None otherwise (D7)."""
        if self.github_issue_number is None:
            return None
        link = self.repository
        if link is None:
            return None
        return {
            "number": self.github_issue_number,
            "repository_id": link.id,
            "repository_slug": link.repo_slug,
            "url": f"https://github.com/{link.repo_slug}/issues/{self.github_issue_number}",
        }

    @property
    def key(self) -> str:
        """Readable key, e.g. SPEC-7 (derived: the prefix never changes)."""
        return f"{self.board.prefix}-{self.number}"


class AgentRunLog(UUIDPrimaryKey, Base):
    """A chunk of streamed output for a card's agent run."""

    __tablename__ = "agent_run_logs"

    card_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("task_cards.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[uuid.UUID] = mapped_column(index=True)
    board_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("kanban_boards.id", ondelete="CASCADE"), index=True)
    column: Mapped[str] = mapped_column(String(COLUMN_KEY_MAX))
    seq: Mapped[int] = mapped_column(Integer, default=0)
    stream: Mapped[LogStream] = mapped_column(str_enum(LogStream), default=LogStream.STDOUT)
    chunk: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    card: Mapped[TaskCard] = relationship(back_populates="logs")
