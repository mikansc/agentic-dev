"""standalone cards: task_cards.delivery_id becomes optional (feature 014, ADR-0010)

A card without a delivery is a standalone card created straight on the board. The foreign key
keeps ON DELETE CASCADE: deleting a delivery still deletes the cards linked to it.

Downgrading deletes every standalone card (with its runs and logs), since delivery_id cannot
go back to NOT NULL otherwise.

Revision ID: 0008
Revises: 0007
Create Date: 2026-10-27
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("task_cards") as batch:
        batch.alter_column("delivery_id", existing_type=sa.Uuid(), nullable=True)


def downgrade() -> None:
    standalone = "SELECT id FROM task_cards WHERE delivery_id IS NULL"
    op.execute(f"DELETE FROM agent_run_logs WHERE card_id IN ({standalone})")
    op.execute(f"DELETE FROM agent_runs WHERE card_id IN ({standalone})")
    op.execute("DELETE FROM task_cards WHERE delivery_id IS NULL")
    with op.batch_alter_table("task_cards") as batch:
        batch.alter_column("delivery_id", existing_type=sa.Uuid(), nullable=False)
