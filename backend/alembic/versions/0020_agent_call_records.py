"""agent call records: call columns on usage_records, usage_record_steps, usage_triages, agent_runs.retry_of_run_id
(registro de chamadas de agente, D1/D6/D8/D9)

No backfill: existing calls keep the new columns NULL and `steps_reported` false.

Revision ID: 0020
Revises: 0019
Create Date: 2026-11-05
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONType = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    with op.batch_alter_table("agent_runs") as batch:
        batch.add_column(sa.Column("retry_of_run_id", sa.Uuid(), nullable=True))
        batch.create_foreign_key(
            op.f("fk_agent_runs_retry_of_run_id_agent_runs"), "agent_runs", ["retry_of_run_id"], ["id"], ondelete="SET NULL"
        )

    with op.batch_alter_table("usage_records") as batch:
        batch.add_column(sa.Column("stage_kind", sa.String(32), nullable=True))
        batch.add_column(sa.Column("stage_key", sa.String(100), nullable=True))
        batch.add_column(sa.Column("stage_label", sa.String(200), nullable=True))
        batch.add_column(sa.Column("output_chars", sa.BigInteger(), nullable=True))
        batch.add_column(sa.Column("output_kind", sa.String(32), nullable=True))
        batch.add_column(sa.Column("tool_signature", sa.String(200), nullable=True))
        batch.add_column(sa.Column("retry_of_run_id", sa.Uuid(), nullable=True))
        batch.add_column(sa.Column("steps_reported", sa.Boolean(), server_default=sa.false(), nullable=False))
        batch.add_column(sa.Column("steps_count", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("mechanical_steps", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("tool_call_count", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            op.f("fk_usage_records_retry_of_run_id_agent_runs"),
            "agent_runs",
            ["retry_of_run_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch.create_index(
            "ix_usage_records_project_id_stage_kind_stage_key_agent_name",
            ["project_id", "stage_kind", "stage_key", "agent_name"],
        )
        batch.create_index("ix_usage_records_project_id_cost_usd", ["project_id", "cost_usd"])

    op.create_table(
        "usage_record_steps",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("usage_record_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("model", sa.String(200), nullable=True),
        sa.Column("input_tokens", sa.BigInteger(), nullable=False),
        sa.Column("output_tokens", sa.BigInteger(), nullable=False),
        sa.Column("cache_read_tokens", sa.BigInteger(), nullable=False),
        sa.Column("cache_write_tokens", sa.BigInteger(), nullable=False),
        sa.Column("text_chars", sa.BigInteger(), nullable=True),
        sa.Column("tools", JSONType, nullable=False),
        sa.ForeignKeyConstraint(
            ["usage_record_id"],
            ["usage_records.id"],
            name=op.f("fk_usage_record_steps_usage_record_id_usage_records"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_usage_record_steps")),
        sa.UniqueConstraint("usage_record_id", "position", name=op.f("uq_usage_record_steps_usage_record_id")),
    )

    op.create_table(
        "usage_triages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("stage_kind", sa.String(32), nullable=False),
        sa.Column("stage_key", sa.String(100), nullable=False),
        sa.Column("agent_id", sa.Uuid(), nullable=True),
        sa.Column("agent_name", sa.String(200), nullable=False),
        sa.Column("agent_version", sa.Integer(), nullable=True),
        sa.Column("decision", sa.String(32), nullable=False),
        sa.Column("decided_by_id", sa.Uuid(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_usage_triages_project_id_projects"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"], ["agents.id"], name=op.f("fk_usage_triages_agent_id_agents"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["decided_by_id"], ["users.id"], name=op.f("fk_usage_triages_decided_by_id_users"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_usage_triages")),
    )
    op.create_index(op.f("ix_usage_triages_project_id"), "usage_triages", ["project_id"])
    op.create_index(
        "uq_usage_triages_group_agent",
        "usage_triages",
        ["project_id", "stage_kind", "stage_key", "agent_id"],
        unique=True,
        postgresql_where=sa.text("agent_id IS NOT NULL"),
        sqlite_where=sa.text("agent_id IS NOT NULL"),
    )
    op.create_index(
        "uq_usage_triages_group_deleted_agent",
        "usage_triages",
        ["project_id", "stage_kind", "stage_key", "agent_name"],
        unique=True,
        postgresql_where=sa.text("agent_id IS NULL"),
        sqlite_where=sa.text("agent_id IS NULL"),
    )


def downgrade() -> None:
    op.drop_table("usage_triages")
    op.drop_table("usage_record_steps")

    with op.batch_alter_table("usage_records") as batch:
        batch.drop_index("ix_usage_records_project_id_cost_usd")
        batch.drop_index("ix_usage_records_project_id_stage_kind_stage_key_agent_name")
        batch.drop_constraint(op.f("fk_usage_records_retry_of_run_id_agent_runs"), type_="foreignkey")
        for column in (
            "tool_call_count",
            "mechanical_steps",
            "steps_count",
            "steps_reported",
            "retry_of_run_id",
            "tool_signature",
            "output_kind",
            "output_chars",
            "stage_label",
            "stage_key",
            "stage_kind",
        ):
            batch.drop_column(column)

    with op.batch_alter_table("agent_runs") as batch:
        batch.drop_constraint(op.f("fk_agent_runs_retry_of_run_id_agent_runs"), type_="foreignkey")
        batch.drop_column("retry_of_run_id")
