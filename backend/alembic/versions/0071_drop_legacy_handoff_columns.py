"""drop_legacy_handoff_columns: remove legacy board/pipeline handoff flags (epic 04edd5a0, D11; RF-15)

Drops `board_columns.handoff_produces`, `board_columns.handoff_consumes` and `pipeline_steps.chain_previous`
after migration 0068 converted every use to per-agent `context_manifest`.

Revision ID: 0071
Revises: 0070
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0071"
down_revision: str | None = "0070"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("board_columns") as batch_op:
        batch_op.drop_column("handoff_produces")
        batch_op.drop_column("handoff_consumes")
    with op.batch_alter_table("pipeline_steps") as batch_op:
        batch_op.drop_column("chain_previous")


def downgrade() -> None:
    with op.batch_alter_table("pipeline_steps") as batch_op:
        batch_op.add_column(sa.Column("chain_previous", sa.Boolean(), nullable=False, server_default=sa.false()))
    with op.batch_alter_table("board_columns") as batch_op:
        batch_op.add_column(sa.Column("handoff_consumes", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column("handoff_produces", sa.Boolean(), nullable=False, server_default=sa.false()))
