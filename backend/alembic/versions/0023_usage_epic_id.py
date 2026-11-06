"""usage records by epic: usage_records.epic_id, FKs that keep the usage on delete, backfill (consumo por épico, D1/D2/D5)

1. Adds `usage_records.epic_id` (FK `epics.id` SET NULL) and the index `(project_id, epic_id)`.
2. `agent_run_id` and `discover_turn_id` become SET NULL, so deleting a card, run or idea keeps the usage;
   `run_xor_turn` now only forbids both being set.
3. Backfills `epic_id` where it is null: card runs through `task_cards.epic_id`, epic runs through
   `agent_runs.epic_id`, discover turns through `discover_ideas.epic_id`. Standalone cards stay null.
   Re-running it changes nothing.

Downgrade deletes the usage with neither run nor turn (the old CHECK forbids it), restores the CASCADE FKs
and drops the column and index.

Revision ID: 0023
Revises: 0022
Create Date: 2026-11-06
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RUN_FK = op.f("fk_usage_records_agent_run_id_agent_runs")
TURN_FK = op.f("fk_usage_records_discover_turn_id_discover_turns")
EPIC_FK = op.f("fk_usage_records_epic_id_epics")
CHECK = op.f("ck_usage_records_run_xor_turn")
INDEX = "ix_usage_records_project_id_epic_id"

BACKFILL = (
    # A card's run: the epic of the card.
    "UPDATE usage_records SET epic_id = ("
    " SELECT task_cards.epic_id FROM agent_runs JOIN task_cards ON task_cards.id = agent_runs.card_id"
    " WHERE agent_runs.id = usage_records.agent_run_id)"
    " WHERE epic_id IS NULL AND agent_run_id IS NOT NULL",
    # An epic's own run.
    "UPDATE usage_records SET epic_id = ("
    " SELECT agent_runs.epic_id FROM agent_runs WHERE agent_runs.id = usage_records.agent_run_id)"
    " WHERE epic_id IS NULL AND agent_run_id IS NOT NULL",
    # A discover turn: the epic its idea became.
    "UPDATE usage_records SET epic_id = ("
    " SELECT discover_ideas.epic_id FROM discover_turns JOIN discover_ideas ON discover_ideas.id = discover_turns.idea_id"
    " WHERE discover_turns.id = usage_records.discover_turn_id)"
    " WHERE epic_id IS NULL AND discover_turn_id IS NOT NULL",
)


def backfill() -> None:
    for statement in BACKFILL:
        op.execute(statement)


def upgrade() -> None:
    with op.batch_alter_table("usage_records") as batch:
        batch.add_column(sa.Column("epic_id", sa.Uuid(), nullable=True))
        batch.create_foreign_key(EPIC_FK, "epics", ["epic_id"], ["id"], ondelete="SET NULL")
        batch.create_index(INDEX, ["project_id", "epic_id"])
        batch.drop_constraint(RUN_FK, type_="foreignkey")
        batch.drop_constraint(TURN_FK, type_="foreignkey")
        batch.create_foreign_key(RUN_FK, "agent_runs", ["agent_run_id"], ["id"], ondelete="SET NULL")
        batch.create_foreign_key(TURN_FK, "discover_turns", ["discover_turn_id"], ["id"], ondelete="SET NULL")
        batch.drop_constraint(CHECK, type_="check")
        batch.create_check_constraint(CHECK, "agent_run_id IS NULL OR discover_turn_id IS NULL")
    backfill()


def downgrade() -> None:
    op.execute("DELETE FROM usage_records WHERE agent_run_id IS NULL AND discover_turn_id IS NULL")
    with op.batch_alter_table("usage_records") as batch:
        batch.drop_constraint(CHECK, type_="check")
        batch.create_check_constraint(CHECK, "(agent_run_id IS NULL) <> (discover_turn_id IS NULL)")
        batch.drop_constraint(RUN_FK, type_="foreignkey")
        batch.drop_constraint(TURN_FK, type_="foreignkey")
        batch.create_foreign_key(RUN_FK, "agent_runs", ["agent_run_id"], ["id"], ondelete="CASCADE")
        batch.create_foreign_key(TURN_FK, "discover_turns", ["discover_turn_id"], ["id"], ondelete="CASCADE")
        batch.drop_index(INDEX)
        batch.drop_constraint(EPIC_FK, type_="foreignkey")
        batch.drop_column("epic_id")
