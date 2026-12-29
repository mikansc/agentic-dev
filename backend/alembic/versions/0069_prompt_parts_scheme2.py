"""prompt_parts_scheme2: additive columns for prompt_parts scheme 2 (epic 04edd5a0, D15).

Adds nullable `context_chars` and `platform_notices_chars` columns to `usage_record_prompt_parts`
so scheme 1 rows (`handoff_chars`, `chained_chars`) and scheme 2 rows (`context_chars`,
`platform_notices_chars`) coexist without altering or backfilling historical records.

Revision ID: 0069
Revises: 0068
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0069"
down_revision: str | None = "0068"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("usage_record_prompt_parts", sa.Column("context_chars", sa.Integer(), nullable=True))
    op.add_column("usage_record_prompt_parts", sa.Column("platform_notices_chars", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("usage_record_prompt_parts", "platform_notices_chars")
    op.drop_column("usage_record_prompt_parts", "context_chars")
