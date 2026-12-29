"""Discover ideas: a chat with the project's discover agent that may end as an Epic (feature 019, R1).

The same chat refines an epic's technical epic: a `technical` idea, one per epic (feature 029, R3).

Turns do not create AgentRuns: the chat history is the source of truth of the conversation.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, false, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import (
    DiscoverAuthor,
    DiscoverMessageKind,
    DiscoverMessageState,
    DiscoverTurnKind,
    DiscoverTurnStatus,
    IdeaKind,
    IdeaStatus,
)
from app.models.mixins import Timestamps, UUIDPrimaryKey, utcnow
from app.models.types import JSONType, str_enum

IDEA_TITLE_MAX = 120
IDEA_TEXT_MAX = 20_000
# Limits of an idea's context (epic a3d8de89, D5): the files are Markdown text, counted in code points.
IDEA_FILES_MAX = 5
IDEA_CONTEXT_CHARS_MAX = 200_000
IDEA_FILE_NAME_MAX = 255
# Reference links (D5): the address is also the key of the unique index, so it is capped in bytes too.
IDEA_LINKS_MAX = 10
IDEA_LINK_URL_MAX = 2048
IDEA_LINK_TITLE_MAX = 120
IDEA_LINK_DESCRIPTION_MAX = 300


class DiscoverIdea(UUIDPrimaryKey, Timestamps, Base):
    """`updated_at` is the idea's last activity: touched by every message and turn."""

    __tablename__ = "discover_ideas"
    __table_args__ = (
        Index("ix_discover_ideas_project_updated", "project_id", "updated_at"),
        # One active product idea per epic (the one it was confirmed from) and one active technical
        # conversation; archived ones keep their epic (D8).
        Index(
            "uq_discover_ideas_epic_kind",
            "epic_id",
            "kind",
            unique=True,
            sqlite_where=text("archived_at IS NULL"),
            postgresql_where=text("archived_at IS NULL"),
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    kind: Mapped[IdeaKind] = mapped_column(str_enum(IdeaKind), default=IdeaKind.PRODUCT, server_default="product")
    title: Mapped[str] = mapped_column(String(200))
    initial_text: Mapped[str] = mapped_column(Text)
    status: Mapped[IdeaStatus] = mapped_column(str_enum(IdeaStatus), default=IdeaStatus.REFINING)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    # Last session id the runner reported: the next turn resumes it (R3).
    agent_session_id: Mapped[str | None] = mapped_column(String(100), default=None)
    # The turn in progress; at most one per idea (R6). use_alter: turns reference ideas too.
    active_turn_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("discover_turns.id", ondelete="SET NULL", use_alter=True), default=None
    )
    # Draft of the last successful close turn, edited on the review screen before confirming.
    draft_title: Mapped[str | None] = mapped_column(String(200), default=None)
    draft_objective: Mapped[str | None] = mapped_column(Text, default=None)
    draft_prd: Mapped[str | None] = mapped_column(Text, default=None)
    drafted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    # Product: the epic it was confirmed into. Technical: the epic it refines (deleted with it).
    epic_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("epics.id", ondelete="SET NULL"), default=None)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    discarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    # Null until the refinement starts (an `awaiting` idea, or one that predates the two-step flow).
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    started_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    # Bumped by every change to the idea's context, so a concurrent start can detect it (D6).
    context_revision: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Archived by a restart (technical conversations only): kept for the history and the usage (D1).
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    # use_alter: restarts reference ideas too.
    restart_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("discover_restarts.id", ondelete="SET NULL", use_alter=True), default=None
    )

    messages: Mapped[list["DiscoverMessage"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="DiscoverMessage.seq", lazy="raise"
    )
    turns: Mapped[list["DiscoverTurn"]] = relationship(
        cascade="all, delete-orphan",
        passive_deletes=True,
        foreign_keys="DiscoverTurn.idea_id",
        lazy="raise",
    )

    # Metadata only: `content` of each file is deferred, so reading the idea never loads it (D2).
    files: Mapped[list["DiscoverIdeaFile"]] = relationship(
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="DiscoverIdeaFile.created_at, DiscoverIdeaFile.id",
        lazy="raise",
    )

    # Plain metadata, nothing deferred: the link is only text the people read (D2).
    links: Mapped[list["DiscoverIdeaLink"]] = relationship(
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="DiscoverIdeaLink.created_at, DiscoverIdeaLink.id",
        lazy="raise",
    )

    def touch(self) -> None:
        self.updated_at = utcnow()


class DiscoverIdeaFile(UUIDPrimaryKey, Base):
    """A Markdown file attached to an `awaiting` idea as context (epic a3d8de89, D2/D4).

    `name_key` is the casefolded name, unique per idea; `char_count` counts code points of `content` (BOM
    removed) and `byte_size` its UTF-8 bytes."""

    __tablename__ = "discover_idea_files"
    __table_args__ = (UniqueConstraint("idea_id", "name_key"),)

    idea_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("discover_ideas.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(IDEA_FILE_NAME_MAX))
    name_key: Mapped[str] = mapped_column(String(IDEA_FILE_NAME_MAX * 3))
    # Deferred and raising: only the file endpoint and the dispatch ask for it, explicitly.
    content: Mapped[str] = mapped_column(Text, deferred=True, deferred_raiseload=True)
    char_count: Mapped[int] = mapped_column(Integer)
    byte_size: Mapped[int] = mapped_column(Integer)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DiscoverIdeaLink(UUIDPrimaryKey, Base):
    """A reference link attached to an `awaiting` idea as context (epic a3d8de89, D2/D5).

    `url` is what was typed (stripped); `url_key` is the same address with scheme and host in lower case, unique
    per idea. The product never opens the address: it is only shown to the people."""

    __tablename__ = "discover_idea_links"
    __table_args__ = (UniqueConstraint("idea_id", "url_key"),)

    idea_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("discover_ideas.id", ondelete="CASCADE"), index=True)
    url: Mapped[str] = mapped_column(String(IDEA_LINK_URL_MAX))
    url_key: Mapped[str] = mapped_column(String(IDEA_LINK_URL_MAX))
    title: Mapped[str | None] = mapped_column(String(IDEA_LINK_TITLE_MAX), default=None)
    description: Mapped[str | None] = mapped_column(String(IDEA_LINK_DESCRIPTION_MAX), default=None)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DiscoverMessage(UUIDPrimaryKey, Base):
    __tablename__ = "discover_messages"
    __table_args__ = (UniqueConstraint("idea_id", "seq"),)

    idea_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("discover_ideas.id", ondelete="CASCADE"))
    # Order within the idea: max(seq) + 1 under the idea's lock.
    seq: Mapped[int] = mapped_column(Integer)
    author: Mapped[DiscoverAuthor] = mapped_column(str_enum(DiscoverAuthor))
    kind: Mapped[DiscoverMessageKind] = mapped_column(str_enum(DiscoverMessageKind))
    # text: Markdown; answers: the text sent to the agent (R8); error / prd_status / context: system text.
    body: Mapped[str | None] = mapped_column(Text, default=None)
    # questions: {questions, answered}; answers: {question_message_id, answers}; prd_status: {status};
    # context: {files: [{id, name, char_count}], links: [{id, url, title}]}, never the content of the files.
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSONType, default=None)
    state: Mapped[DiscoverMessageState] = mapped_column(
        str_enum(DiscoverMessageState), default=DiscoverMessageState.NORMAL
    )
    # The turn this message started (user / prd_status) or produced (agent / error).
    turn_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("discover_turns.id", ondelete="SET NULL"), default=None
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # Set when a restart discarded it: out of the active history, still auditable (D1).
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    # use_alter: restarts reference messages too.
    restart_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("discover_restarts.id", ondelete="SET NULL", use_alter=True), default=None
    )


class DiscoverTurn(UUIDPrimaryKey, Base):
    """One run of the discover agent for an idea (a DISCOVER_DISPATCH job)."""

    __tablename__ = "discover_turns"

    idea_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("discover_ideas.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[uuid.UUID] = mapped_column(unique=True)
    kind: Mapped[DiscoverTurnKind] = mapped_column(str_enum(DiscoverTurnKind))
    # use_alter: messages reference turns too.
    trigger_message_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("discover_messages.id", ondelete="SET NULL", use_alter=True), default=None
    )
    # Who asked for this turn; filled at dispatch (AD-137). Null on legacy rows.
    requested_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    status: Mapped[DiscoverTurnStatus] = mapped_column(
        str_enum(DiscoverTurnStatus), default=DiscoverTurnStatus.RUNNING
    )
    agent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agents.id", ondelete="SET NULL"), default=None)
    # Agent.snapshot() at dispatch: later edits of the agent never change what this turn ran.
    agent_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    # Session id sent in the dispatch (None on the first turn).
    resumed_session_id: Mapped[str | None] = mapped_column(String(100), default=None)
    # The runner could not resume the session and replayed the transcript (R3).
    session_reset: Mapped[bool] = mapped_column(Boolean, default=False)
    envelope_normalized: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    output: Mapped[str | None] = mapped_column(Text, default=None)
    error: Mapped[str | None] = mapped_column(Text, default=None)
    # Fallback metadata (epic 3d2a411e, D5); NULL when fallback was not triggered.
    fallback_info: Mapped[dict[str, Any] | None] = mapped_column(JSONType, default=None)
    # Deferred so listing turns never loads up to 256 KB of primary-attempt logs.
    fallback_primary_logs: Mapped[str | None] = mapped_column(Text, deferred=True, default=None)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
