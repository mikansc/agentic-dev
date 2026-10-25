"""global app settings: single-row app_settings table (ADR-0006)

Revision ID: 0005
Revises: 0004
Create Date: 2026-10-25
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    app_settings = op.create_table(
        "app_settings",
        sa.Column("id", sa.SmallInteger(), nullable=False),
        # NULL = follow AGENTIC_APP_NAME.
        sa.Column("instance_name", sa.String(60), nullable=True),
        # {column: bool}; missing columns are false. Kanban column values are not frozen here:
        # the row starts empty and only the API writes keys.
        sa.Column("new_project_auto_advance", JSON_TYPE, server_default="{}", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("id = 1", name=op.f("ck_app_settings_singleton")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_app_settings")),
    )
    op.bulk_insert(app_settings, [{"id": 1, "instance_name": None, "new_project_auto_advance": {}}])


def downgrade() -> None:
    op.drop_table("app_settings")
