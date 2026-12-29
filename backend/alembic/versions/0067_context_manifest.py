"""context_manifest: manifest column, handoff producer columns and agent_run_contexts (epic 04edd5a0, D1/D3/D9)

Additive and nullable, no backfill and no change of behavior: `agents.context_manifest` (NULL until the agent is
saved or converted by 0068), six columns of `card_handoffs` (`agent_id`, `agent_version`, `agent_name`,
`step_index`, `seq`, `warnings`) with a unique `(card_id, seq)` (NULLs never collide), and the insert-only
`agent_run_contexts` (1:1 with `agent_runs`, removed with the run). The legacy columns and constraints stay.

Downgrade drops the three additions; the manifests and the recorded contexts are lost.

Revision ID: 0067
Revises: 0066
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0067"
down_revision: str | None = "0066"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    with op.batch_alter_table("agents") as batch:
        batch.add_column(sa.Column("context_manifest", JSON_TYPE, nullable=True))
    with op.batch_alter_table("card_handoffs") as batch:
        batch.add_column(
            sa.Column(
                "agent_id",
                sa.Uuid(),
                sa.ForeignKey("agents.id", ondelete="SET NULL", name="fk_card_handoffs_agent_id"),
                nullable=True,
            )
        )
        batch.add_column(sa.Column("agent_version", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("agent_name", sa.String(length=200), nullable=True))
        batch.add_column(sa.Column("step_index", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("seq", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("warnings", JSON_TYPE, nullable=True))
        batch.create_unique_constraint("uq_card_handoffs_card_seq", ["card_id", "seq"])
    op.create_table(
        "agent_run_contexts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("agent_run_id", sa.Uuid(), sa.ForeignKey("agent_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sources", JSON_TYPE, nullable=True),
        sa.Column("fields", JSON_TYPE, nullable=True),
        sa.Column("chars", sa.Integer(), nullable=True),
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column("warnings", JSON_TYPE, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("agent_run_id", name="uq_agent_run_contexts_agent_run_id"),
    )


def downgrade() -> None:
    op.drop_table("agent_run_contexts")
    with op.batch_alter_table("card_handoffs") as batch:
        batch.drop_constraint("uq_card_handoffs_card_seq", type_="unique")
        batch.drop_column("warnings")
        batch.drop_column("seq")
        batch.drop_column("step_index")
        batch.drop_column("agent_name")
        batch.drop_column("agent_version")
        batch.drop_constraint("fk_card_handoffs_agent_id", type_="foreignkey")
        batch.drop_column("agent_id")
    with op.batch_alter_table("agents") as batch:
        batch.drop_column("context_manifest")
