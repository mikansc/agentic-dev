"""phase description: delivery_phases.description, backfilled for the default keys (feature 023, ADR-0014)

Revision ID: 0012
Revises: 0011
Create Date: 2026-10-29
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Frozen copy of the descriptions in app.models.enums.DEFAULT_PHASES at the time of this migration.
DEFAULT_DESCRIPTIONS = (
    ("discovery", "Requisitos, escopo e critérios de aceite"),
    ("technical_studies", "Inspeção do código e provas de viabilidade"),
    ("technical_decisions", "Decisões de arquitetura registradas em ADRs"),
    ("task_breakdown", "Quebra em tarefas que viram cards no Kanban"),
    ("execution", "Implementação das tarefas no Kanban"),
)


def upgrade() -> None:
    with op.batch_alter_table("delivery_phases") as batch:
        batch.add_column(sa.Column("description", sa.String(80), nullable=True))
    statement = sa.text("UPDATE delivery_phases SET description = :d WHERE key = :k AND description IS NULL")
    for key, description in DEFAULT_DESCRIPTIONS:
        op.execute(statement.bindparams(d=description, k=key))


def downgrade() -> None:
    with op.batch_alter_table("delivery_phases") as batch:
        batch.drop_column("description")
