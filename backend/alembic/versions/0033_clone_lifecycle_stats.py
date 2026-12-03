"""runner_repo_stats lifecycle: worktrees size, last use and external removal (epic 2866c246, D5, D6, D7)

Adds nullable columns to `runner_repo_stats`:
- `worktrees_size_bytes`: the size of the project's job worktrees, measured with the clone (D5);
- `last_used_at`: the last job of the project finished on the machine (D7);
- `removed_externally_at` / `removal_reason`: the clone disappeared or became unusable outside the
  platform (D6).

Downgrade drops the columns; their values are lost.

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
        batch.add_column(sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("removed_externally_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("removal_reason", sa.String(length=40), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("runner_repo_stats") as batch:
        batch.drop_column("removal_reason")
        batch.drop_column("removed_externally_at")
        batch.drop_column("last_used_at")
        batch.drop_column("worktrees_size_bytes")
