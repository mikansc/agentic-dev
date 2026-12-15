"""agents.project_id nullable and partial unique indexes for global agents (ADR 49b8092f-D1, D10, D11)

Makes `agents.project_id` nullable (`NULL` = global agent), drops `uq_agents_project_id`, and creates
partial unique indexes `uq_agents_global_name` (unique name when `project_id IS NULL`) and
`uq_agents_project_name` (unique `(project_id, name)` when `project_id IS NOT NULL`).
Downgrade rejects with `RuntimeError` if any global agents (`project_id IS NULL`) exist.

Revision ID: 0038
Revises: 0037
Create Date: 2026-12-15
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0038"
down_revision: str | None = "0037"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("agents") as batch:
        batch.drop_constraint("uq_agents_project_id", type_="unique")
        batch.alter_column("project_id", existing_type=sa.Uuid(), nullable=True)

    op.create_index(
        "uq_agents_global_name",
        "agents",
        ["name"],
        unique=True,
        postgresql_where=sa.text("project_id IS NULL"),
        sqlite_where=sa.text("project_id IS NULL"),
    )
    op.create_index(
        "uq_agents_project_name",
        "agents",
        ["project_id", "name"],
        unique=True,
        postgresql_where=sa.text("project_id IS NOT NULL"),
        sqlite_where=sa.text("project_id IS NOT NULL"),
    )


def downgrade() -> None:
    conn = op.get_bind()
    global_count = conn.execute(sa.text("SELECT COUNT(*) FROM agents WHERE project_id IS NULL")).scalar_one()
    if global_count > 0:
        raise RuntimeError(
            f"Cannot downgrade migration 0038: {global_count} global agent(s) with project_id IS NULL exist"
        )

    op.drop_index("uq_agents_project_name", table_name="agents")
    op.drop_index("uq_agents_global_name", table_name="agents")
    with op.batch_alter_table("agents") as batch:
        batch.alter_column("project_id", existing_type=sa.Uuid(), nullable=False)
        batch.create_unique_constraint("uq_agents_project_id", ["project_id", "name"])
