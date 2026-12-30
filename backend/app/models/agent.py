import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import AgentRunOutcome, AgentRunStatus, ModelHarness, PipelineScope
from app.models.mixins import Timestamps, UUIDPrimaryKey
from app.models.model_catalog import ModelCatalogEntry
from app.models.types import JSONType, str_enum

if TYPE_CHECKING:
    from app.models.board import KanbanBoard
    from app.models.handoff import CardHandoff
    from app.models.project import Project
    from app.models.usage import UsageRecord

# Fields whose change alters what the runner executes; editing any of them bumps `Agent.version`.
EXECUTION_FIELDS = (
    "model_id",
    "prompt",
    "skills",
    "actions",
    "command",
    "can_write",
    "effort",
    "fallback_model_id",
    "fallback_effort",
    "context_manifest",
)


def _default_context_manifest() -> dict[str, Any]:
    """RF-02 default for agents created without a manifest (lazy import: schemas depend on the models)."""
    from app.schemas.context_manifest import default_manifest

    return default_manifest()


class Agent(UUIDPrimaryKey, Timestamps, Base):
    """Reusable agent definition (project-scoped or global when `project_id` is None), referenced by pipeline steps."""

    __tablename__ = "agents"
    __table_args__ = (
        Index(
            "uq_agents_global_name",
            "name",
            unique=True,
            postgresql_where=text("project_id IS NULL"),
            sqlite_where=text("project_id IS NULL"),
        ),
        Index(
            "uq_agents_project_name",
            "project_id",
            "name",
            unique=True,
            postgresql_where=text("project_id IS NOT NULL"),
            sqlite_where=text("project_id IS NOT NULL"),
        ),
    )

    project_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True, default=None
    )
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    # RESTRICT: a catalog model cannot be deleted while an agent references it (the service clears the links first).
    model_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("model_catalog.id", ondelete="RESTRICT"), index=True, default=None
    )
    prompt: Mapped[str] = mapped_column(Text)
    skills: Mapped[list[str]] = mapped_column(JSONType, default=list)
    # MCP operations the agent selected, by name from the catalog (epic 1cc2aba3, D4); empty by default.
    actions: Mapped[list[str]] = mapped_column(JSONType, default=list, server_default=text("'[]'"))
    # Actions of a partially selected group the user switched off on purpose (epic 94ba4cc2, D1); never part of
    # EXECUTION_FIELDS or the snapshot, so changing it does not bump the version.
    declined_actions: Mapped[list[str]] = mapped_column(JSONType, default=list, server_default=text("'[]'"))
    # Outcome of the rollouts, read only, not an execution field: 0063 filled the selection (epic 1cc2aba3, D12/D13);
    # 0068 converted the manifest (epic 04edd5a0, D12) and keeps the 0063 summary as `previous_summary`.
    rollout_summary: Mapped[dict[str, Any] | None] = mapped_column(JSONType, default=None)
    # Optional explicit shell command for the runner instead of invoking the default agent CLI.
    command: Mapped[str | None] = mapped_column(Text, default=None)
    # Off by default: the runner reverts any change a read-only agent leaves in the repository.
    can_write: Mapped[bool] = mapped_column(Boolean, default=False)
    # Optional reasoning effort the agent picked among its model's `available_efforts` (D2).
    effort: Mapped[str | None] = mapped_column(String(20), default=None)
    # Optional single fallback model (any CLI harness) and its reasoning effort (epic f80aaa16, D1).
    fallback_model_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("model_catalog.id", ondelete="RESTRICT"), index=True, default=None
    )
    fallback_effort: Mapped[str | None] = mapped_column(String(20), default=None)
    # Context manifest (epic 04edd5a0, D1): what the agent reads and delivers on Kanban cards, validated by
    # app.schemas.context_manifest.ContextManifest. NULL for agents saved before migration 0067 (no backfill).
    context_manifest: Mapped[dict[str, Any] | None] = mapped_column(JSONType, default=_default_context_manifest)
    version: Mapped[int] = mapped_column(Integer, default=1)

    project: Mapped["Project | None"] = relationship(back_populates="agents")
    model: Mapped[ModelCatalogEntry | None] = relationship(lazy="joined", foreign_keys=[model_id])
    fallback_model: Mapped[ModelCatalogEntry | None] = relationship(lazy="joined", foreign_keys=[fallback_model_id])
    # Organizational tags (epic b88e5fc2, D1): alphabetical, never part of EXECUTION_FIELDS or the snapshot.
    tags: Mapped[list["AgentTag"]] = relationship(
        secondary="agent_tag_links",
        lazy="selectin",
        order_by="[AgentTag.name_key, AgentTag.name, AgentTag.id]",
    )

    @property
    def is_global(self) -> bool:
        return self.project_id is None

    def snapshot(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "model": self.model.identifier if self.model is not None else None,
            "model_title": self.model.title if self.model is not None else None,
            "harness": self.model.harness if self.model is not None else ModelHarness.CLAUDE.value,
            # Only the profile's id (never its token): Discover compares it between turns to decide on --resume (D9).
            "provider_profile_id": (
                str(self.model.provider_profile_id)
                if self.model is not None and self.model.provider_profile_id is not None
                else None
            ),
            "prompt": self.prompt,
            "skills": list(self.skills),
            "actions": list(self.actions),
            "command": self.command,
            "can_write": self.can_write,
            "effort": self.effort,
            "fallback_model": self.fallback_model.identifier if self.fallback_model is not None else None,
            "fallback_model_title": self.fallback_model.title if self.fallback_model is not None else None,
            "fallback_harness": self.fallback_model.harness if self.fallback_model is not None else None,
            "fallback_effort": self.fallback_effort,
            "fallback_provider_profile_id": (
                str(self.fallback_model.provider_profile_id)
                if self.fallback_model is not None and self.fallback_model.provider_profile_id is not None
                else None
            ),
            "context_manifest": self.context_manifest,
            "version": self.version,
        }


class PipelineStep(UUIDPrimaryKey, Timestamps, Base):
    """One position of a column or project-level pipeline. `target` is a column key of `board_id` or the scope's target."""

    __tablename__ = "pipeline_steps"
    __table_args__ = (
        # Column steps belong to a board (feature 026); discover, technical and card generation steps to the project only.
        CheckConstraint("(scope = 'column') = (board_id IS NOT NULL)", name="column_steps_have_board"),
        Index(
            "uq_pipeline_steps_project_target",
            "project_id",
            "scope",
            "target",
            "position",
            unique=True,
            postgresql_where=text("board_id IS NULL"),
            sqlite_where=text("board_id IS NULL"),
        ),
        Index(
            "uq_pipeline_steps_board_target",
            "board_id",
            "target",
            "position",
            unique=True,
            postgresql_where=text("board_id IS NOT NULL"),
            sqlite_where=text("board_id IS NOT NULL"),
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    board_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("kanban_boards.id", ondelete="CASCADE"), index=True, default=None
    )
    scope: Mapped[PipelineScope] = mapped_column(str_enum(PipelineScope))
    target: Mapped[str] = mapped_column(String(40))
    position: Mapped[int] = mapped_column(Integer)
    # RESTRICT: an agent cannot be deleted while a pipeline uses it.
    agent_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agents.id", ondelete="RESTRICT"), index=True)

    agent: Mapped[Agent] = relationship(lazy="joined")


class AgentRun(UUIDPrimaryKey, Timestamps, Base):
    """The outcome of one pipeline step in one dispatched job."""

    __tablename__ = "agent_runs"
    __table_args__ = (
        CheckConstraint("(card_id IS NULL) <> (epic_id IS NULL)", name="card_xor_epic"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[uuid.UUID] = mapped_column(index=True)
    card_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("task_cards.id", ondelete="CASCADE"), index=True, default=None
    )
    # Epic jobs that run agents, e.g. the card generation (feature 029).
    epic_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("epics.id", ondelete="CASCADE"), index=True, default=None
    )
    # Board of the card's column for card runs (feature 026); None for epic runs.
    board_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("kanban_boards.id", ondelete="SET NULL"), default=None
    )
    scope: Mapped[PipelineScope] = mapped_column(str_enum(PipelineScope))
    target: Mapped[str] = mapped_column(String(40))
    step_index: Mapped[int] = mapped_column(Integer)
    agent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agents.id", ondelete="SET NULL"), default=None)
    agent_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    chained_input: Mapped[str | None] = mapped_column(Text, default=None)
    output: Mapped[str] = mapped_column(Text, default="")
    skills_called: Mapped[list[str]] = mapped_column(JSONType, default=list)
    # [{"code": "write_attempt" | "chain_input_truncated" | "permission_denied", "detail": str}]
    warnings: Mapped[list[dict[str, str]]] = mapped_column(JSONType, default=list)
    status: Mapped[AgentRunStatus] = mapped_column(str_enum(AgentRunStatus), default=AgentRunStatus.PENDING)
    error: Mapped[str | None] = mapped_column(Text, default=None)
    # Feature 039: what the platform saw of the run when it finished (the declared verdict, or derived
    # from the status). NULL for skipped/cancelled runs and for rows created before migration 0039.
    outcome: Mapped[AgentRunOutcome | None] = mapped_column(str_enum(AgentRunOutcome), default=None)
    outcome_reason: Mapped[str | None] = mapped_column(Text, default=None)
    # Feature 027: the validated handoff the last step of a producing column returned (it becomes a
    # CardHandoff version only if the job succeeds), and the version each run of a consuming job received. The latter is a
    # plain reference: card_handoffs already points here, and both only go away with the card.
    produced_handoff: Mapped[dict[str, Any] | None] = mapped_column(JSONType, default=None)
    consumed_handoff_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    # Size in characters of the handoff section the run received, as delivered after the cut (epic 3d19367b); NULL for older runs.
    consumed_handoff_chars: Mapped[int | None] = mapped_column(Integer, default=None)
    # The run this one re-executes, set explicitly on card re-runs (registro de chamadas, D6).
    retry_of_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="SET NULL"), default=None
    )
    # Play run of a single chain step (feature 016); never linked as a retry.
    isolated: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)
    # Whether this run's dispatch asked for the handoff block (feature 027/016): persisted at dispatch so
    # the job's end follows the snapshot even if the chain or column flags change while it runs.
    produce_handoff: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)
    # Fallback execution metadata and deferred primary attempt logs (epic f80aaa16, D5).
    fallback_info: Mapped[dict[str, Any] | None] = mapped_column(JSONType, default=None)
    fallback_primary_logs: Mapped[str | None] = mapped_column(Text, deferred=True, default=None)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    # Board of the run (feature 026); joined so the history shows the board it happened in, even
    # after the card moves to another board. None once the board is deleted (SET NULL).
    board: Mapped["KanbanBoard | None"] = relationship(lazy="joined")
    # Usage reported when the run finished (feature 020), one call per attempt (epic f80aaa16, D5): the
    # primary is attempt 1 and a fallback that ran is attempt 2. Empty before it, or for older runs.
    # Never loaded implicitly: readers that show it ask for it (selectinload / refresh).
    usages: Mapped[list["UsageRecord"]] = relationship(
        viewonly=True, lazy="raise", foreign_keys="UsageRecord.agent_run_id", order_by="UsageRecord.attempt_index"
    )
    # The handoff version the run received (feature 027); loaded only by readers that show it.
    consumed_handoff: Mapped["CardHandoff | None"] = relationship(
        viewonly=True, lazy="raise", primaryjoin="foreign(AgentRun.consumed_handoff_id) == CardHandoff.id"
    )
    # The registry of the context the run received (epic 04edd5a0, D9); loaded only by readers that show it, and
    # without its `text` (deferred). None for runs that predate the registry.
    context: Mapped["AgentRunContext | None"] = relationship(
        viewonly=True, lazy="raise", uselist=False, foreign_keys="AgentRunContext.agent_run_id"
    )


class AgentRunContext(UUIDPrimaryKey, Timestamps, Base):
    """The context a run received, recorded once when the backend composes it (epic 04edd5a0, D9).

    1:1 with `agent_runs` and insert-only: what the card, epic, scope, handoff versions and extras contributed, with
    the fields received, missing and cut, the size and the exact text of the variable context.
    """

    __tablename__ = "agent_run_contexts"
    __table_args__ = (UniqueConstraint("agent_run_id", name="uq_agent_run_contexts_agent_run_id"),)

    agent_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent_runs.id", ondelete="CASCADE"))
    # Handoff versions delivered, e.g. [{"handoff_id", "agent_name", "agent_version", "seq", "fields"}].
    sources: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONType, default=None)
    # Fields received, missing and cut: {"received": [...], "missing": [...], "truncated": [...]}.
    fields: Mapped[dict[str, Any] | None] = mapped_column(JSONType, default=None)
    chars: Mapped[int | None] = mapped_column(Integer, default=None)
    # Exact text of the variable context; loaded on demand.
    text: Mapped[str | None] = mapped_column(Text, deferred=True, default=None)
    warnings: Mapped[list[dict[str, str]] | None] = mapped_column(JSONType, default=None)


# Link between agents and the global tag catalog (epic b88e5fc2, D1). Not part of EXECUTION_FIELDS or the snapshot.
agent_tag_links = Table(
    "agent_tag_links",
    Base.metadata,
    Column("agent_id", Uuid, ForeignKey("agents.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", Uuid, ForeignKey("agent_tags.id", ondelete="CASCADE"), primary_key=True),
    Index("ix_agent_tag_links_tag_id", "tag_id"),
)


class AgentTag(UUIDPrimaryKey, Timestamps, Base):
    """Instance-wide tag shared by every project (no `project_id`). `name_key` is the normalized name (strip, NFD
    without combining marks, casefold) and is unique, so equivalent spellings are the same tag."""

    __tablename__ = "agent_tags"
    __table_args__ = (UniqueConstraint("name_key", name="uq_agent_tags_name_key"),)

    name: Mapped[str] = mapped_column(String(40))
    name_key: Mapped[str] = mapped_column(String(40))
    color: Mapped[str] = mapped_column(String(20))
