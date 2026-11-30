"""clone requests and repo stats: clone by the project settings (epic 3a00a718, D3, D4)

1. Creates `clone_requests`: project, machine, requester, status, phase, percentage, failure category and
   message, attempt and timestamps; a partial unique index keeps one active (`pending`, `cloning`) request
   per (project, machine).
2. Creates `runner_repo_stats`: the last size measured of each clone, by (machine, project); `dirty` and
   `branch` stay null until the cards that fill them.

Revision ID: 0027
Revises: 0026
Create Date: 2026-11-17
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACTIVE_CLONE = sa.text("status IN ('pending', 'cloning')")


def upgrade() -> None:
    op.create_table(
        "clone_requests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("runner_id", sa.Uuid(), nullable=False),
        sa.Column("requested_by_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("phase", sa.String(60), nullable=True),
        sa.Column("percent", sa.Integer(), nullable=True),
        sa.Column("category", sa.String(40), nullable=True),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("progress_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_clone_requests_project_id_projects"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["runner_id"], ["runners.id"], name=op.f("fk_clone_requests_runner_id_runners"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["requested_by_id"],
            ["users.id"],
            name=op.f("fk_clone_requests_requested_by_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_clone_requests")),
    )
    op.create_index(op.f("ix_clone_requests_project_id"), "clone_requests", ["project_id"])
    op.create_index(op.f("ix_clone_requests_runner_id"), "clone_requests", ["runner_id"])
    op.create_index(
        "uq_clone_requests_active",
        "clone_requests",
        ["project_id", "runner_id"],
        unique=True,
        sqlite_where=ACTIVE_CLONE,
        postgresql_where=ACTIVE_CLONE,
    )

    op.create_table(
        "runner_repo_stats",
        sa.Column("runner_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("measured_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dirty", sa.Boolean(), nullable=True),
        sa.Column("branch", sa.String(255), nullable=True),
        sa.ForeignKeyConstraint(
            ["runner_id"], ["runners.id"], name=op.f("fk_runner_repo_stats_runner_id_runners"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_runner_repo_stats_project_id_projects"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("runner_id", "project_id", name=op.f("pk_runner_repo_stats")),
    )


def downgrade() -> None:
    op.drop_table("runner_repo_stats")
    op.drop_index("uq_clone_requests_active", table_name="clone_requests")
    op.drop_index(op.f("ix_clone_requests_runner_id"), table_name="clone_requests")
    op.drop_index(op.f("ix_clone_requests_project_id"), table_name="clone_requests")
    op.drop_table("clone_requests")
