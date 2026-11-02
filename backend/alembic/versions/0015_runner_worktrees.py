"""runner worktrees: per-project slot limit and setup command, queued_at on cards and phases
(feature 028, ADR-0018)

Existing projects get max_parallel = 2 from the server default; no card or phase is queued.

Revision ID: 0015
Revises: 0014
Create Date: 2026-11-02
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MAX_PARALLEL_RANGE = "max_parallel BETWEEN 1 AND 8"


def upgrade() -> None:
    with op.batch_alter_table("projects") as batch:
        batch.add_column(sa.Column("max_parallel", sa.Integer(), server_default="2", nullable=False))
        batch.add_column(sa.Column("worktree_setup_command", sa.Text(), nullable=True))
        batch.create_check_constraint(op.f("ck_projects_max_parallel_range"), MAX_PARALLEL_RANGE)
    with op.batch_alter_table("task_cards") as batch:
        batch.add_column(sa.Column("queued_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_task_cards_project_queued", "task_cards", ["project_id", "queued_at"])
    with op.batch_alter_table("delivery_stage_data") as batch:
        batch.add_column(sa.Column("queued_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("delivery_stage_data") as batch:
        batch.drop_column("queued_at")
    op.drop_index("ix_task_cards_project_queued", table_name="task_cards")
    with op.batch_alter_table("task_cards") as batch:
        batch.drop_column("queued_at")
    with op.batch_alter_table("projects") as batch:
        batch.drop_constraint(op.f("ck_projects_max_parallel_range"), type_="check")
        batch.drop_column("worktree_setup_command")
        batch.drop_column("max_parallel")
