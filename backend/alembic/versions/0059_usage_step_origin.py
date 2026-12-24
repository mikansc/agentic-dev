"""usage_step_origin: who made each step of a call, main agent or subagent (epic f8e061c6, D4).

Adds `usage_record_steps.origin` and, to `usage_records`, `origin_reported`, `main_steps`, `subagent_steps` and the
token counters `main_*` and `subagent_*` (input, output, cache read, cache write), computed once when the call is
recorded. `origin_reported` is true only for a call whose steps all have an origin; the counters are NULL otherwise.

Additive, without backfill: existing rows keep `origin` and the counters NULL and `origin_reported` false (the
default), so nothing already recorded changes. Downgrade drops the columns, and the origin data with them.

Revision ID: 0059
Revises: 0058
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0059"
down_revision: str | None = "0058"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SIDES = ("main", "subagent")
TOKEN_KINDS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")
COUNTER_COLUMNS = [f"{side}_{kind}" for side in SIDES for kind in TOKEN_KINDS] + [f"{side}_steps" for side in SIDES]


def upgrade() -> None:
    with op.batch_alter_table("usage_record_steps") as batch:
        batch.add_column(sa.Column("origin", sa.String(16), nullable=True))
    with op.batch_alter_table("usage_records") as batch:
        batch.add_column(sa.Column("origin_reported", sa.Boolean(), server_default=sa.false(), nullable=False))
        for side in SIDES:
            batch.add_column(sa.Column(f"{side}_steps", sa.Integer(), nullable=True))
            for kind in TOKEN_KINDS:
                batch.add_column(sa.Column(f"{side}_{kind}", sa.BigInteger(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("usage_records") as batch:
        for column in COUNTER_COLUMNS:
            batch.drop_column(column)
        batch.drop_column("origin_reported")
    with op.batch_alter_table("usage_record_steps") as batch:
        batch.drop_column("origin")
