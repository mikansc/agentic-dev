"""epic jobs: the action an epic waits for or runs on a runner (feature 029, US4); merge conflicts of
epic cards (US5)

`job_action` is set while an epic job (prepare, update_adrs, generate_cards) is queued or running;
`job_id` once it was dispatched; `job_queued_at` orders it in the project's slot queue with the cards.
`task_cards.merge_conflict_at` marks a card sent back to resolve a conflict with its epic's feature branch.

Revision ID: 0017
Revises: 0016
Create Date: 2026-11-03
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("epics") as batch:
        batch.add_column(sa.Column("job_action", sa.String(length=20), nullable=True))
        batch.add_column(sa.Column("job_scope", sa.String(length=10), nullable=True))
        batch.add_column(sa.Column("job_id", sa.Uuid(), nullable=True))
        batch.add_column(sa.Column("job_queued_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_epics_project_job_queued", "epics", ["project_id", "job_queued_at"])
    with op.batch_alter_table("task_cards") as batch:
        batch.add_column(sa.Column("merge_conflict_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("task_cards") as batch:
        batch.drop_column("merge_conflict_at")
    op.drop_index("ix_epics_project_job_queued", table_name="epics")
    with op.batch_alter_table("epics") as batch:
        batch.drop_column("job_queued_at")
        batch.drop_column("job_id")
        batch.drop_column("job_scope")
        batch.drop_column("job_action")
