"""card handoffs: card_handoffs table, handoff flags on board_columns, produced/consumed handoff on
agent_runs (feature 027, ADR-0017)

Existing columns start with both flags off, so no board changes behaviour.

Revision ID: 0014
Revises: 0013
Create Date: 2026-10-30
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "card_handoffs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("card_id", sa.Uuid(), nullable=False),
        sa.Column("board_id", sa.Uuid(), nullable=False),
        sa.Column("column_key", sa.String(40), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("content", JSON, nullable=False),
        sa.Column("origin", sa.String(32), nullable=False),
        sa.Column("agent_run_id", sa.Uuid(), nullable=True),
        sa.Column("edited_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_card_handoffs_project_id_projects"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["card_id"], ["task_cards.id"], name=op.f("fk_card_handoffs_card_id_task_cards"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["board_id"], ["kanban_boards.id"], name=op.f("fk_card_handoffs_board_id_kanban_boards"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["agent_run_id"], ["agent_runs.id"], name=op.f("fk_card_handoffs_agent_run_id_agent_runs"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["edited_by"], ["users.id"], name=op.f("fk_card_handoffs_edited_by_users"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_card_handoffs")),
        sa.UniqueConstraint("card_id", "column_key", "version", name=op.f("uq_card_handoffs_card_column_version")),
    )
    op.create_index(op.f("ix_card_handoffs_project_id"), "card_handoffs", ["project_id"])
    op.create_index("ix_card_handoffs_card_created", "card_handoffs", ["card_id", "created_at"])

    with op.batch_alter_table("board_columns") as batch:
        batch.add_column(sa.Column("handoff_produces", sa.Boolean(), server_default=sa.false(), nullable=False))
        batch.add_column(sa.Column("handoff_consumes", sa.Boolean(), server_default=sa.false(), nullable=False))
    with op.batch_alter_table("agent_runs") as batch:
        batch.add_column(sa.Column("produced_handoff", JSON, nullable=True))
        batch.add_column(sa.Column("consumed_handoff_id", sa.Uuid(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("agent_runs") as batch:
        batch.drop_column("consumed_handoff_id")
        batch.drop_column("produced_handoff")
    with op.batch_alter_table("board_columns") as batch:
        batch.drop_column("handoff_consumes")
        batch.drop_column("handoff_produces")
    op.drop_index("ix_card_handoffs_card_created", table_name="card_handoffs")
    op.drop_index(op.f("ix_card_handoffs_project_id"), table_name="card_handoffs")
    op.drop_table("card_handoffs")
