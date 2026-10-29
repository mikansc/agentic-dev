"""usage records: Claude usage of each agent run and discover turn (feature 020, ADR-0013)

No backfill: executions before this revision have no usage.

Revision ID: 0011
Revises: 0010
Create Date: 2026-10-29
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COST = sa.Numeric(14, 6)


def _tokens() -> list[sa.Column[object]]:
    return [
        sa.Column(name, sa.BigInteger(), nullable=False)
        for name in ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")
    ]


def upgrade() -> None:
    op.create_table(
        "usage_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agent_run_id", sa.Uuid(), nullable=True),
        sa.Column("discover_turn_id", sa.Uuid(), nullable=True),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("agent_id", sa.Uuid(), nullable=True),
        sa.Column("agent_name", sa.String(200), nullable=False),
        sa.Column("agent_version", sa.Integer(), nullable=True),
        sa.Column("run_status", sa.String(20), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        *_tokens(),
        sa.Column("cost_usd", COST, nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("num_turns", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "(agent_run_id IS NULL) <> (discover_turn_id IS NULL)", name=op.f("ck_usage_records_run_xor_turn")
        ),
        sa.CheckConstraint(
            "state = 'complete' OR cost_usd IS NULL", name=op.f("ck_usage_records_cost_only_when_complete")
        ),
        sa.ForeignKeyConstraint(
            ["agent_run_id"], ["agent_runs.id"], name=op.f("fk_usage_records_agent_run_id_agent_runs"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["discover_turn_id"],
            ["discover_turns.id"],
            name=op.f("fk_usage_records_discover_turn_id_discover_turns"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_usage_records_project_id_projects"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"], ["agents.id"], name=op.f("fk_usage_records_agent_id_agents"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_usage_records")),
        sa.UniqueConstraint("agent_run_id", name=op.f("uq_usage_records_agent_run_id")),
        sa.UniqueConstraint("discover_turn_id", name=op.f("uq_usage_records_discover_turn_id")),
    )
    op.create_index(op.f("ix_usage_records_project_id"), "usage_records", ["project_id"])
    op.create_index("ix_usage_records_occurred_at_project_id", "usage_records", ["occurred_at", "project_id"])

    op.create_table(
        "usage_record_models",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("usage_record_id", sa.Uuid(), nullable=False),
        sa.Column("model", sa.String(200), nullable=False),
        *_tokens(),
        sa.Column("cost_usd", COST, nullable=True),
        sa.ForeignKeyConstraint(
            ["usage_record_id"],
            ["usage_records.id"],
            name=op.f("fk_usage_record_models_usage_record_id_usage_records"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_usage_record_models")),
        sa.UniqueConstraint("usage_record_id", "model", name=op.f("uq_usage_record_models_usage_record_id")),
    )
    op.create_index(op.f("ix_usage_record_models_usage_record_id"), "usage_record_models", ["usage_record_id"])


def downgrade() -> None:
    op.drop_table("usage_record_models")
    op.drop_table("usage_records")
