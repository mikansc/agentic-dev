"""task_cards.agentic_execution: per-card automatic agent dispatch flag (execução agêntica por card, D2)

Adds `agentic_execution` (NOT NULL, default true) to `task_cards`. Existing cards keep the current
behaviour: entering a column, auto-advance and the end of a job still dispatch agents. Downgrade drops
the column and every card's value is lost.

Revision ID: 0031
Revises: 0030
Create Date: 2026-11-29
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("task_cards") as batch:
        batch.add_column(sa.Column("agentic_execution", sa.Boolean(), server_default=sa.true(), nullable=False))


def downgrade() -> None:
    with op.batch_alter_table("task_cards") as batch:
        batch.drop_column("agentic_execution")
