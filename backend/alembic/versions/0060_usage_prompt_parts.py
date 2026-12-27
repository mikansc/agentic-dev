"""usage_prompt_parts: size of each part of the prompt of a card call (epic f8e061c6, D8).

Creates `usage_record_prompt_parts`, one row per call (`usage_record_id` is both primary and foreign key, deleted with
the call): the `scheme` of the runner's delimitation and the characters of the agent, card, epic, instructions, handoff
and chained parts. Sizes only, never content.

Additive, without backfill: calls recorded before it, and those of runners that do not send the sizes, have no row.
Downgrade drops the table, and the sizes with it.

Revision ID: 0060
Revises: 0059
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0060"
down_revision: str | None = "0059"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PARTS = ("agent", "card", "epic", "instructions", "handoff", "chained")


def upgrade() -> None:
    op.create_table(
        "usage_record_prompt_parts",
        sa.Column("usage_record_id", sa.Uuid(), nullable=False),
        sa.Column("scheme", sa.SmallInteger(), nullable=False),
        *[sa.Column(f"{part}_chars", sa.Integer(), nullable=False) for part in PARTS],
        sa.ForeignKeyConstraint(
            ["usage_record_id"],
            ["usage_records.id"],
            name=op.f("fk_usage_record_prompt_parts_usage_record_id_usage_records"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("usage_record_id", name=op.f("pk_usage_record_prompt_parts")),
    )


def downgrade() -> None:
    op.drop_table("usage_record_prompt_parts")
