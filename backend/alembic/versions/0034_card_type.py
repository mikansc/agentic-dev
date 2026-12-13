"""task_cards.type: the required card type, Tarefa for every existing card (tipos de card no Kanban, D1)

Adds `type` (NOT NULL, default `task`) to `task_cards`. The server default fills the existing cards
and keeps direct inserts without the column working. No index, no CHECK: the domain is validated by
the REST schema at the border, like the other str enums. Downgrade drops the column and every card's
type is lost.

Revision ID: 0034
Revises: 0033
Create Date: 2026-12-12
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0034"
down_revision: str | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("task_cards") as batch:
        batch.add_column(sa.Column("type", sa.String(length=32), server_default="task", nullable=False))


def downgrade() -> None:
    with op.batch_alter_table("task_cards") as batch:
        batch.drop_column("type")
