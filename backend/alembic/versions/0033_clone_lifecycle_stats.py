"""runner_repo_stats: external removal and clone lifecycle columns (epic 2866c246, D6)

Adds `removed_externally_at`, `removal_reason`, `worktrees_size_bytes` and `last_used_at` to
`runner_repo_stats`. A clone removed or invalidated outside the platform keeps its row with the reason
and the timestamp, so the warning survives a page reload. Downgrade drops the columns and their values.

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
        batch.add_column(sa.Column("removed_externally_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("removal_reason", sa.String(length=40), nullable=True))
        batch.add_column(sa.Column("worktrees_size_bytes", sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("runner_repo_stats") as batch:
        batch.drop_column("last_used_at")
        batch.drop_column("worktrees_size_bytes")
        batch.drop_column("removal_reason")
        batch.drop_column("removed_externally_at")
