"""tech_round_complement: tech_rounds.objective and tech_rounds.cancelled_at (epic a4dd4b1a, D1/D11)

Adds the two nullable columns a complement round needs: the user's `objective` and the `cancelled_at` of a
cancelled round. `tech_rounds.kind` is a VARCHAR, so the new `complement` value needs no type change.

Downgrade drops the columns.

Revision ID: 0073
Revises: 0072
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0073"
down_revision: str | None = "0072"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("tech_rounds") as batch:
        batch.add_column(sa.Column("objective", sa.Text(), nullable=True))
        batch.add_column(sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("tech_rounds") as batch:
        batch.drop_column("cancelled_at")
        batch.drop_column("objective")
