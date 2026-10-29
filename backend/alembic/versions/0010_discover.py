"""discover: discover_ideas, discover_messages, discover_turns and a discover agent per project
(feature 019, ADR-0012)

Every existing project gets a `discover` pipeline step, with the rule of
`app.services.discover_defaults.ensure_discover_defaults` (R10): a compatible agent named "Discover"
is linked; otherwise the default agent is created as "Discover", or as "Discover (padrão)" when an
incompatible "Discover" (can_write or a custom command) already exists.

Revision ID: 0010
Revises: 0009
Create Date: 2026-10-29
"""
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# Plain constants, no ORM: the default agent as of this feature.
from app.services.discover_defaults import DEFAULT_DISCOVER_AGENT, DISCOVER_AGENT_NAMES

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
DISCOVER = "discover"

projects = sa.table("projects", sa.column("id", sa.Uuid()))
agents = sa.table(
    "agents",
    sa.column("id", sa.Uuid()),
    sa.column("project_id", sa.Uuid()),
    sa.column("name", sa.String()),
    sa.column("description", sa.Text()),
    sa.column("model", sa.String()),
    sa.column("prompt", sa.Text()),
    sa.column("skills", JSON_TYPE),
    sa.column("command", sa.Text()),
    sa.column("can_write", sa.Boolean()),
    sa.column("version", sa.Integer()),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)
pipeline_steps = sa.table(
    "pipeline_steps",
    sa.column("id", sa.Uuid()),
    sa.column("project_id", sa.Uuid()),
    sa.column("scope", sa.String()),
    sa.column("target", sa.String()),
    sa.column("position", sa.Integer()),
    sa.column("agent_id", sa.Uuid()),
    sa.column("chain_previous", sa.Boolean()),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)


def _timestamps() -> list[sa.Column[object]]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def _create_tables() -> None:
    op.create_table(
        "discover_ideas",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("initial_text", sa.Text(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column("agent_session_id", sa.String(100), nullable=True),
        sa.Column("active_turn_id", sa.Uuid(), nullable=True),
        sa.Column("draft_title", sa.String(200), nullable=True),
        sa.Column("draft_objective", sa.Text(), nullable=True),
        sa.Column("draft_prd", sa.Text(), nullable=True),
        sa.Column("drafted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivery_id", sa.Uuid(), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("discarded_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_discover_ideas_project_id_projects"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["users.id"], name=op.f("fk_discover_ideas_created_by_id_users"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["delivery_id"], ["deliveries.id"], name=op.f("fk_discover_ideas_delivery_id_deliveries"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_discover_ideas")),
        sa.UniqueConstraint("delivery_id", name=op.f("uq_discover_ideas_delivery_id")),
    )
    op.create_index("ix_discover_ideas_project_updated", "discover_ideas", ["project_id", "updated_at"])

    op.create_table(
        "discover_turns",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("idea_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("trigger_message_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("agent_id", sa.Uuid(), nullable=True),
        sa.Column("agent_snapshot", JSON_TYPE, nullable=False),
        sa.Column("resumed_session_id", sa.String(100), nullable=True),
        sa.Column("session_reset", sa.Boolean(), nullable=False),
        sa.Column("output", sa.Text(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["idea_id"], ["discover_ideas.id"], name=op.f("fk_discover_turns_idea_id_discover_ideas"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"], ["agents.id"], name=op.f("fk_discover_turns_agent_id_agents"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_discover_turns")),
        sa.UniqueConstraint("job_id", name=op.f("uq_discover_turns_job_id")),
    )
    op.create_index(op.f("ix_discover_turns_idea_id"), "discover_turns", ["idea_id"])

    op.create_table(
        "discover_messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("idea_id", sa.Uuid(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("author", sa.String(32), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("payload", JSON_TYPE, nullable=True),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("turn_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["idea_id"], ["discover_ideas.id"], name=op.f("fk_discover_messages_idea_id_discover_ideas"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["turn_id"], ["discover_turns.id"], name=op.f("fk_discover_messages_turn_id_discover_turns"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_discover_messages")),
        sa.UniqueConstraint("idea_id", "seq", name=op.f("uq_discover_messages_idea_id")),
    )

    # The two foreign keys that close reference cycles (use_alter in the models).
    with op.batch_alter_table("discover_ideas") as batch:
        batch.create_foreign_key(
            op.f("fk_discover_ideas_active_turn_id_discover_turns"),
            "discover_turns",
            ["active_turn_id"],
            ["id"],
            ondelete="SET NULL",
        )
    with op.batch_alter_table("discover_turns") as batch:
        batch.create_foreign_key(
            op.f("fk_discover_turns_trigger_message_id_discover_messages"),
            "discover_messages",
            ["trigger_message_id"],
            ["id"],
            ondelete="SET NULL",
        )


def _seed_discover_steps() -> None:
    bind = op.get_bind()
    now = datetime.now(UTC)
    linked = set(
        bind.execute(sa.select(pipeline_steps.c.project_id).where(pipeline_steps.c.scope == DISCOVER)).scalars()
    )
    existing: dict[tuple[uuid.UUID, str], tuple[uuid.UUID, bool, str | None]] = {
        (row.project_id, row.name): (row.id, bool(row.can_write), row.command)
        for row in bind.execute(
            sa.select(agents.c.id, agents.c.project_id, agents.c.name, agents.c.can_write, agents.c.command).where(
                agents.c.name.in_(DISCOVER_AGENT_NAMES)
            )
        )
    }
    new_agents: list[dict[str, object]] = []
    steps: list[dict[str, object]] = []
    for pid in bind.execute(sa.select(projects.c.id)).scalars():
        if pid in linked:
            continue
        agent_id: uuid.UUID | None = None
        for name in DISCOVER_AGENT_NAMES:
            found = existing.get((pid, name))
            if found is None:
                agent_id = uuid.uuid4()
                new_agents.append(
                    {
                        "id": agent_id,
                        "project_id": pid,
                        "name": name,
                        "description": DEFAULT_DISCOVER_AGENT.description,
                        "model": DEFAULT_DISCOVER_AGENT.model,
                        "prompt": DEFAULT_DISCOVER_AGENT.prompt,
                        "skills": list(DEFAULT_DISCOVER_AGENT.skills),
                        "command": DEFAULT_DISCOVER_AGENT.command,
                        "can_write": DEFAULT_DISCOVER_AGENT.can_write,
                        "version": 1,
                        "created_at": now,
                        "updated_at": now,
                    }
                )
                break
            if not found[1] and found[2] is None:
                agent_id = found[0]
                break
        if agent_id is not None:
            steps.append(
                {
                    "id": uuid.uuid4(),
                    "project_id": pid,
                    "scope": DISCOVER,
                    "target": DISCOVER,
                    "position": 0,
                    "agent_id": agent_id,
                    "chain_previous": False,
                    "created_at": now,
                    "updated_at": now,
                }
            )
    if new_agents:
        op.bulk_insert(agents, new_agents)
    if steps:
        op.bulk_insert(pipeline_steps, steps)


def upgrade() -> None:
    _create_tables()
    _seed_discover_steps()


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.delete(pipeline_steps).where(pipeline_steps.c.scope == DISCOVER))
    # Seeded defaults nobody else uses go away; the projects' own agents stay.
    bind.execute(
        sa.delete(agents).where(
            agents.c.name.in_(DISCOVER_AGENT_NAMES),
            agents.c.prompt == DEFAULT_DISCOVER_AGENT.prompt,
            agents.c.id.not_in(sa.select(pipeline_steps.c.agent_id)),
        )
    )
    if bind.dialect.name != "sqlite":
        op.drop_constraint(
            op.f("fk_discover_turns_trigger_message_id_discover_messages"), "discover_turns", type_="foreignkey"
        )
        op.drop_constraint(op.f("fk_discover_ideas_active_turn_id_discover_turns"), "discover_ideas", type_="foreignkey")
    op.drop_table("discover_messages")
    op.drop_index(op.f("ix_discover_turns_idea_id"), table_name="discover_turns")
    op.drop_table("discover_turns")
    op.drop_index("ix_discover_ideas_project_updated", table_name="discover_ideas")
    op.drop_table("discover_ideas")
