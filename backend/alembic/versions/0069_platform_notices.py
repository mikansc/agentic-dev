"""platform_notices: pending platform instructions of a card (epic 04edd5a0, D8)

Additive and nullable, no backfill: `task_cards.platform_notices` holds `[{kind, text}]` while a merge conflict is
open (a card already in conflict keeps its `merge_conflict_at` but gets no notice). Downgrade drops the column.

Revision ID: 0069
Revises: 0068
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0069"
down_revision: str | None = "0068"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    with op.batch_alter_table("task_cards") as batch:
        batch.add_column(sa.Column("platform_notices", JSON_TYPE, nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("task_cards") as batch:
        batch.drop_column("platform_notices")
