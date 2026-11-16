"""conversation restarts: archived branches, discover_restarts, product review (recomeçar conversas, D1/D6/D8/D12)

The only migration of the epic: it brings the whole schema the following cards use.

1. Creates `discover_restarts` (idea, message it restarted from, actor, impact JSON, time).
2. Adds `archived_at` and `restart_id` (FK SET NULL) to `discover_messages`, `discover_ideas`, `tech_rounds`,
   `tech_decisions` and `tech_decision_versions`. Existing rows stay active (`archived_at` null).
3. The unique keys `uq_discover_ideas_epic_kind`, `uq_tech_rounds_epic_seq` and `uq_tech_decisions_epic_key`
   become unique indexes over active rows (`WHERE archived_at IS NULL`).
4. `tech_decision_versions` gets an `id` UUID primary key (filled for existing rows); `(decision_id, version)`
   becomes a unique index over active rows, plus a plain index on `decision_id`.
5. Adds `tech_rounds.summary_snapshot` and `epics.product_review_at` (null).

Downgrade undoes it in reverse order. The old unique keys only hold without archived rows, so it first
deletes the archived messages, versions, decisions and rounds; archived conversations (`discover_ideas`) are
kept with `epic_id` cleared, so their turns and usage survive. The restart audit is lost.

Revision ID: 0025
Revises: 0024
Create Date: 2026-11-16
"""
import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from alembic.operations import BatchOperations
from sqlalchemy.dialects import postgresql

revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ARCHIVABLE = ("discover_ideas", "discover_messages", "tech_rounds", "tech_decisions", "tech_decision_versions")
ACTIVE = sa.text("archived_at IS NULL")
JSONType = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
# The unique keys that only hold among active rows: (table, name, columns).
ACTIVE_UNIQUE = (
    ("discover_ideas", "uq_discover_ideas_epic_kind", ["epic_id", "kind"]),
    ("tech_rounds", "uq_tech_rounds_epic_seq", ["epic_id", "seq"]),
    ("tech_decisions", "uq_tech_decisions_epic_key", ["epic_id", "key"]),
)
VERSIONS = "tech_decision_versions"
VERSIONS_PK = op.f("pk_tech_decision_versions")
VERSIONS_UNIQUE = "uq_tech_decision_versions_decision_version"
VERSIONS_DECISION_INDEX = op.f("ix_tech_decision_versions_decision_id")


def _restart_fk(table: str) -> str:
    return op.f(f"fk_{table}_restart_id_discover_restarts")


def _active_unique(batch: BatchOperations, name: str, columns: list[str]) -> None:
    batch.create_index(name, columns, unique=True, sqlite_where=ACTIVE, postgresql_where=ACTIVE)


def upgrade() -> None:
    op.create_table(
        "discover_restarts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("idea_id", sa.Uuid(), nullable=False),
        sa.Column("message_id", sa.Uuid(), nullable=True),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("impact", JSONType, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["idea_id"], ["discover_ideas.id"], name=op.f("fk_discover_restarts_idea_id_discover_ideas"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["discover_messages.id"],
            name=op.f("fk_discover_restarts_message_id_discover_messages"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["users.id"], name=op.f("fk_discover_restarts_actor_id_users"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_discover_restarts")),
    )
    op.create_index(op.f("ix_discover_restarts_idea_id"), "discover_restarts", ["idea_id"])

    for table in ARCHIVABLE:
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))
            batch.add_column(sa.Column("restart_id", sa.Uuid(), nullable=True))
            batch.create_foreign_key(_restart_fk(table), "discover_restarts", ["restart_id"], ["id"], ondelete="SET NULL")
            if table == "tech_rounds":
                batch.add_column(sa.Column("summary_snapshot", sa.Text(), nullable=True))
            if table == VERSIONS:
                batch.add_column(sa.Column("id", sa.Uuid(), nullable=True))

    for table, name, columns in ACTIVE_UNIQUE:
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(name, type_="unique")
            _active_unique(batch, name, columns)

    # Existing versions get an id before it becomes their primary key.
    versions = sa.table(VERSIONS, sa.column("decision_id", sa.Uuid()), sa.column("version"), sa.column("id", sa.Uuid()))
    bind = op.get_bind()
    for decision_id, version in bind.execute(sa.select(versions.c.decision_id, versions.c.version)).all():
        bind.execute(
            versions.update()
            .where(versions.c.decision_id == decision_id, versions.c.version == version)
            .values(id=uuid.uuid4())
        )
    with op.batch_alter_table(VERSIONS) as batch:
        batch.drop_constraint(VERSIONS_PK, type_="primary")
        batch.alter_column("id", existing_type=sa.Uuid(), nullable=False)
        batch.create_primary_key(VERSIONS_PK, ["id"])
        _active_unique(batch, VERSIONS_UNIQUE, ["decision_id", "version"])
        batch.create_index(VERSIONS_DECISION_INDEX, ["decision_id"])

    with op.batch_alter_table("epics") as batch:
        batch.add_column(sa.Column("product_review_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("epics") as batch:
        batch.drop_column("product_review_at")

    # Archived rows would break the old unique keys (and would come back as active).
    op.execute(
        "DELETE FROM tech_decision_versions WHERE archived_at IS NOT NULL"
        " OR decision_id IN (SELECT id FROM tech_decisions WHERE archived_at IS NOT NULL)"
        " OR round_id IN (SELECT id FROM tech_rounds WHERE archived_at IS NOT NULL)"
    )
    op.execute("DELETE FROM tech_decisions WHERE archived_at IS NOT NULL")
    op.execute("DELETE FROM tech_rounds WHERE archived_at IS NOT NULL")
    op.execute(
        "UPDATE discover_turns SET trigger_message_id = NULL"
        " WHERE trigger_message_id IN (SELECT id FROM discover_messages WHERE archived_at IS NOT NULL)"
    )
    op.execute("DELETE FROM discover_messages WHERE archived_at IS NOT NULL")
    op.execute("UPDATE discover_ideas SET epic_id = NULL WHERE archived_at IS NOT NULL")

    with op.batch_alter_table(VERSIONS) as batch:
        batch.drop_index(VERSIONS_DECISION_INDEX)
        batch.drop_index(VERSIONS_UNIQUE)
        batch.drop_constraint(VERSIONS_PK, type_="primary")
        batch.create_primary_key(VERSIONS_PK, ["decision_id", "version"])

    for table, name, columns in reversed(ACTIVE_UNIQUE):
        with op.batch_alter_table(table) as batch:
            batch.drop_index(name)
            batch.create_unique_constraint(name, columns)

    for table in reversed(ARCHIVABLE):
        with op.batch_alter_table(table) as batch:
            if table == VERSIONS:
                batch.drop_column("id")
            if table == "tech_rounds":
                batch.drop_column("summary_snapshot")
            batch.drop_constraint(_restart_fk(table), type_="foreignkey")
            batch.drop_column("restart_id")
            batch.drop_column("archived_at")

    op.drop_index(op.f("ix_discover_restarts_idea_id"), table_name="discover_restarts")
    op.drop_table("discover_restarts")
