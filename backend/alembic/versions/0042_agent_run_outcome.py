"""agent_runs.outcome / agent_runs.outcome_reason: the run's outcome and reason (feature 039, ADR-0024)

Adds two nullable columns to `agent_runs` using `batch_alter_table`. `outcome` is a VARCHAR(32) holding
`success` or `error` (NULL for skipped/cancelled runs and for existing rows); `outcome_reason` is free
text. No backfill: the columns stay NULL and the API returns `null` without error. Downgrade drops both.

Revision ID: 0042
Revises: 0041
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0042"
down_revision: str | None = "0041"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("agent_runs") as batch:
        batch.add_column(sa.Column("outcome", sa.String(length=32), nullable=True))
        batch.add_column(sa.Column("outcome_reason", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("agent_runs") as batch:
        batch.drop_column("outcome_reason")
        batch.drop_column("outcome")
