"""effort levels: model_catalog.available_efforts and agents.effort (epic f075e931, D2)

1. Adds `model_catalog.available_efforts` (JSON, NOT NULL, default `[]`): the effort levels the
   model accepts. Existing models accept none, which disables the feature until an edit (RF-07).
2. Adds `agents.effort` (nullable String): the level an agent picked for its model.

There is no backfill. Downgrade drops both columns and their values are lost.

Revision ID: 0034
Revises: 0033
Create Date: 2026-12-12
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0034"
down_revision: str | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    with op.batch_alter_table("model_catalog") as batch:
        batch.add_column(sa.Column("available_efforts", JSON_TYPE, nullable=False, server_default="[]"))
    with op.batch_alter_table("agents") as batch:
        batch.add_column(sa.Column("effort", sa.String(length=20), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("agents") as batch:
        batch.drop_column("effort")
    with op.batch_alter_table("model_catalog") as batch:
        batch.drop_column("available_efforts")
