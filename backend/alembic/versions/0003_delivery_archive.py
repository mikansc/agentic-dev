"""delivery archive: archived_* on deliveries, delivery_archive_events, delivery_deletions

Revision ID: 0003
Revises: 0002
Create Date: 2026-10-24
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ARCHIVE_FIELDS_TOGETHER = (
    "(archived_at IS NULL AND archived_by IS NULL AND archive_reason IS NULL)"
    " OR (archived_at IS NOT NULL AND archived_by IS NOT NULL AND archive_reason IS NOT NULL)"
)


def upgrade() -> None:
    # batch mode so SQLite (tests) can add the check constraint by recreating the table.
    with op.batch_alter_table("deliveries") as batch:
        batch.add_column(sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("archived_by", sa.String(200), nullable=True))
        batch.add_column(sa.Column("archive_reason", sa.Text(), nullable=True))
        batch.create_check_constraint(op.f("ck_deliveries_archive_fields_together"), ARCHIVE_FIELDS_TOGETHER)
        batch.create_index(op.f("ix_deliveries_archived_at"), ["archived_at"])

    op.create_table(
        "delivery_archive_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("delivery_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("actor", sa.String(200), nullable=False),
        sa.Column("phase", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["delivery_id"],
            ["deliveries.id"],
            name=op.f("fk_delivery_archive_events_delivery_id_deliveries"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_delivery_archive_events")),
    )
    op.create_index(
        op.f("ix_delivery_archive_events_delivery_id"), "delivery_archive_events", ["delivery_id"]
    )

    op.create_table(
        "delivery_deletions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("delivery_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("deleted_by", sa.String(200), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_delivery_deletions_project_id_projects"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_delivery_deletions")),
    )
    op.create_index(op.f("ix_delivery_deletions_project_id"), "delivery_deletions", ["project_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_delivery_deletions_project_id"), table_name="delivery_deletions")
    op.drop_table("delivery_deletions")
    op.drop_index(op.f("ix_delivery_archive_events_delivery_id"), table_name="delivery_archive_events")
    op.drop_table("delivery_archive_events")
    with op.batch_alter_table("deliveries") as batch:
        batch.drop_index(op.f("ix_deliveries_archived_at"))
        batch.drop_constraint(op.f("ck_deliveries_archive_fields_together"), type_="check")
        batch.drop_column("archive_reason")
        batch.drop_column("archived_by")
        batch.drop_column("archived_at")
