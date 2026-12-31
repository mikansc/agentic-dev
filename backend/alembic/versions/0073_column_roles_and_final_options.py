"""column_roles_and_final_options: board_columns.auto_merge and board_columns.auto_archive (issue #681)

The initial and final columns of a board become configurable: the rules read `board_columns.role`, no longer the
fixed keys. The final column gains two independent options, `auto_merge` (merge the epic card's PR on entering it)
and `auto_archive` (archive the card on a successful run, or on entering it without agents).

Backfill: in every board `backlog` becomes the initial column and `production` the final one, with both options
on, which keeps the behavior the boards had. Every other column keeps both options off.

Downgrade drops the two columns; the roles stay as they are.

Revision ID: 0073
Revises: 0072
Create Date: 2026-12-31
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0073"
down_revision: str | None = "0072"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

board_columns = sa.table(
    "board_columns",
    sa.column("key", sa.String()),
    sa.column("role", sa.String()),
    sa.column("auto_merge", sa.Boolean()),
    sa.column("auto_archive", sa.Boolean()),
)


def upgrade() -> None:
    with op.batch_alter_table("board_columns") as batch:
        batch.add_column(sa.Column("auto_merge", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column("auto_archive", sa.Boolean(), nullable=False, server_default=sa.false()))

    conn = op.get_bind()
    conn.execute(board_columns.update().where(board_columns.c.key == "backlog").values(role="initial"))
    conn.execute(
        board_columns.update()
        .where(board_columns.c.key == "production")
        .values(role="final", auto_merge=True, auto_archive=True)
    )


def downgrade() -> None:
    with op.batch_alter_table("board_columns") as batch:
        batch.drop_column("auto_archive")
        batch.drop_column("auto_merge")
