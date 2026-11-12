"""user runner tokens: runners per machine, no project token, requested_by_id (AD-134, epic D4/D13)

1. Drops the old project-scoped `runners` rows and table, and `runner_tokens`; no backfill (D13).
2. Creates `runners` per machine: owner, unique token FK (CASCADE), name, max_parallel 1..8,
   version, system_info, online and last_seen_at.
3. Drops `projects.max_parallel`; the dispatch limit becomes global until AD-137.
4. Adds nullable `requested_by_id` (FK users, SET NULL) to task_cards, epics and discover_turns.

Downgrade restores the old structure only: runner rows, project tokens and the column values are lost.

Revision ID: 0025
Revises: 0024
Create Date: 2026-11-12
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
MAX_PARALLEL_RANGE = "max_parallel BETWEEN 1 AND 8"
REQUESTED_BY_TABLES = ("task_cards", "epics", "discover_turns")


def _timestamps() -> list[sa.Column[object]]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    # D13: the old rows are meaningless in the new model; no backfill.
    op.drop_table("runners")
    op.drop_table("runner_tokens")

    op.create_table(
        "runners",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("token_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("max_parallel", sa.Integer(), server_default="2", nullable=False),
        sa.Column("version", sa.String(50), nullable=True),
        sa.Column("system_info", JSON_TYPE, nullable=False),
        sa.Column("online", sa.Boolean(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(MAX_PARALLEL_RANGE, name=op.f("ck_runners_max_parallel_range")),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_runners_owner_id_users"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["token_id"],
            ["personal_access_tokens.id"],
            name=op.f("fk_runners_token_id_personal_access_tokens"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_runners")),
    )
    op.create_index(op.f("ix_runners_owner_id"), "runners", ["owner_id"])
    # The model expresses `unique=True` as a unique index, not a unique constraint.
    op.create_index(op.f("ix_runners_token_id"), "runners", ["token_id"], unique=True)

    with op.batch_alter_table("projects") as batch:
        batch.drop_constraint(op.f("ck_projects_max_parallel_range"), type_="check")
        batch.drop_column("max_parallel")

    for table in REQUESTED_BY_TABLES:
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("requested_by_id", sa.Uuid(), nullable=True))
            batch.create_foreign_key(
                op.f(f"fk_{table}_requested_by_id_users"),
                "users",
                ["requested_by_id"],
                ["id"],
                ondelete="SET NULL",
            )


def downgrade() -> None:
    for table in REQUESTED_BY_TABLES:
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(op.f(f"fk_{table}_requested_by_id_users"), type_="foreignkey")
            batch.drop_column("requested_by_id")

    with op.batch_alter_table("projects") as batch:
        batch.add_column(sa.Column("max_parallel", sa.Integer(), server_default="2", nullable=False))
        batch.create_check_constraint(op.f("ck_projects_max_parallel_range"), MAX_PARALLEL_RANGE)

    op.drop_index(op.f("ix_runners_token_id"), table_name="runners")
    op.drop_index(op.f("ix_runners_owner_id"), table_name="runners")
    op.drop_table("runners")

    op.create_table(
        "runner_tokens",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("token_prefix", sa.String(32), nullable=False),
        sa.Column("revoked", sa.Boolean(), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_runner_tokens_project_id_projects"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_runner_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_runner_tokens_token_hash")),
    )
    op.create_index(op.f("ix_runner_tokens_project_id"), "runner_tokens", ["project_id"])

    op.create_table(
        "runners",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("system_info", JSON_TYPE, nullable=False),
        sa.Column("online", sa.Boolean(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_runners_project_id_projects"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_runners")),
    )
    op.create_index(op.f("ix_runners_project_id"), "runners", ["project_id"])
