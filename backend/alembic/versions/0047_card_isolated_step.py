"""task_cards isolated step/agent, agent_runs.isolated and produce_handoff: Play runs one step on its own (feature 016).

A Play marks the step and agent to run on the card until dispatch, so it survives queueing and runner
reconnections, and the runs it creates are flagged `isolated`. Each run also persists the `produce_handoff`
decision of its dispatch, so the end of the job follows the same snapshot even if the chain changes while
it runs. All fields have safe defaults for old rows.

Revision ID: 0047
Revises: 0046
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0047"
down_revision: str | None = "0046"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("task_cards", sa.Column("isolated_step_index", sa.Integer(), nullable=True))
    op.add_column("task_cards", sa.Column("isolated_agent_id", sa.Uuid(), nullable=True))
    op.add_column(
        "agent_runs",
        sa.Column("isolated", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "agent_runs",
        sa.Column("produce_handoff", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("agent_runs", "produce_handoff")
    op.drop_column("agent_runs", "isolated")
    op.drop_column("task_cards", "isolated_agent_id")
    op.drop_column("task_cards", "isolated_step_index")
