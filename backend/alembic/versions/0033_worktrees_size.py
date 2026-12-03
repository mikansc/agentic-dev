"""runner_repo_stats.worktrees_size_bytes: share of the project's worktrees in the measured size (D5)

Adds the nullable `worktrees_size_bytes` (BigInteger) to `runner_repo_stats`, filled from the REPO_STATS of
protocol v11 (epic 2866c246): `size_bytes` becomes the clone plus worktrees total. Rows written by older
runners keep NULL, meaning the share is unknown. Downgrade drops the column and its values.

Revision ID: 0033
Revises: 0032
Create Date: 2026-12-02
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0033"
down_revision: str | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("runner_repo_stats") as batch:
        batch.add_column(sa.Column("worktrees_size_bytes", sa.BigInteger(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("runner_repo_stats") as batch:
        batch.drop_column("worktrees_size_bytes")
