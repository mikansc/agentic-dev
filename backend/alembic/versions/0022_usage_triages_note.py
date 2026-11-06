"""usage_triages.note: short free-text note of the current decision
(triagem por grupo, D9)

The 0020 table has no note column. Existing rows (none are written before this feature) keep it NULL.

Revision ID: 0022
Revises: 0021
Create Date: 2026-11-05
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("usage_triages") as batch:
        batch.add_column(sa.Column("note", sa.String(280), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("usage_triages") as batch:
        batch.drop_column("note")
