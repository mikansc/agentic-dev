"""card resume step: task_cards.resume_step_index (feature 016, ADR-0011)

Step of the column chain the next dispatch starts from. Only set while a restart waits in the
queue for a runner; NULL dispatches the whole chain, as before.

Revision ID: 0009
Revises: 0008
Create Date: 2026-10-27
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("task_cards") as batch:
        batch.add_column(sa.Column("resume_step_index", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("task_cards") as batch:
        batch.drop_column("resume_step_index")
