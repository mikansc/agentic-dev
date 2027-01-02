"""board_column_open_pr: board_columns.open_pr (issue #683)

Adds the configurable `open_pr` option to `board_columns`: at most one column per board opens (or reuses) the card's
PR before its agents run. Replaces the fixed `COLUMN_ACTIONS = {"review": ["ensure_pull_request"]}` rule.

Backfill: in every existing board, the `review` column gets `open_pr = True`, keeping current behavior.

Downgrade drops the column.

Revision ID: 0075
Revises: 0074
Create Date: 2027-01-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0075"
down_revision: str | None = "0074"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

board_columns = sa.table(
    "board_columns",
    sa.column("key", sa.String()),
    sa.column("open_pr", sa.Boolean()),
)


def upgrade() -> None:
    with op.batch_alter_table("board_columns") as batch:
        batch.add_column(sa.Column("open_pr", sa.Boolean(), nullable=False, server_default=sa.false()))

    conn = op.get_bind()
    conn.execute(board_columns.update().where(board_columns.c.key == "review").values(open_pr=True))


def downgrade() -> None:
    with op.batch_alter_table("board_columns") as batch:
        batch.drop_column("open_pr")
