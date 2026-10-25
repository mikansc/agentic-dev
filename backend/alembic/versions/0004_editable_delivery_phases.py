"""editable delivery phases: delivery_phases (seeded per project), projects.phases_version,
deliveries.report_snapshot

Revision ID: 0004
Revises: 0003
Create Date: 2026-10-25
"""
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

# Frozen copy of app.models.enums.DEFAULT_PHASES at the time of this migration: the keys are
# the values the old DeliveryPhase enum stored, so no existing row needs rewriting.
DEFAULT_PHASES = (
    ("discovery", "Discovery"),
    ("technical_studies", "Estudos Técnicos"),
    ("technical_decisions", "Decisões Técnicas"),
    ("task_breakdown", "Lista de Tarefas"),
    ("execution", "Execução"),
)

projects = sa.table("projects", sa.column("id", sa.Uuid()))
delivery_phases = sa.table(
    "delivery_phases",
    sa.column("id", sa.Uuid()),
    sa.column("project_id", sa.Uuid()),
    sa.column("key", sa.String()),
    sa.column("name", sa.String()),
    sa.column("position", sa.Integer()),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)


def upgrade() -> None:
    op.create_table(
        "delivery_phases",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.String(40), nullable=False),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_delivery_phases_project_id_projects"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_delivery_phases")),
        sa.UniqueConstraint("project_id", "key", name=op.f("uq_delivery_phases_project_key")),
        sa.UniqueConstraint("project_id", "position", name=op.f("uq_delivery_phases_project_position")),
    )
    op.create_index(op.f("ix_delivery_phases_project_id"), "delivery_phases", ["project_id"])

    with op.batch_alter_table("projects") as batch:
        batch.add_column(sa.Column("phases_version", sa.Integer(), server_default="0", nullable=False))
    with op.batch_alter_table("deliveries") as batch:
        batch.add_column(sa.Column("report_snapshot", JSON_TYPE, nullable=True))

    now = datetime.now(UTC)
    project_ids = [row[0] for row in op.get_bind().execute(sa.select(projects.c.id))]
    rows = [
        {"id": uuid.uuid4(), "project_id": pid, "key": key, "name": name, "position": position,
         "created_at": now, "updated_at": now}
        for pid in project_ids
        for position, (key, name) in enumerate(DEFAULT_PHASES)
    ]
    if rows:
        op.bulk_insert(delivery_phases, rows)


def downgrade() -> None:
    with op.batch_alter_table("deliveries") as batch:
        batch.drop_column("report_snapshot")
    with op.batch_alter_table("projects") as batch:
        batch.drop_column("phases_version")
    op.drop_index(op.f("ix_delivery_phases_project_id"), table_name="delivery_phases")
    op.drop_table("delivery_phases")
