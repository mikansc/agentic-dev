"""agent_declined_actions: agents.declined_actions and its backfill (epic 94ba4cc2, D1/D6/D11)

Adds `agents.declined_actions` (JSON list, default `[]`): the actions of a group the user switched off on purpose
while keeping the rest of that group selected. Backfill: for every agent whose `actions` hold some, but not all,
of the actions of a group, the unselected actions of that group become `declined_actions`. `version` and
`rollout_summary` are left untouched. The group -> actions map below is a frozen copy of
`contracts/agent-actions.json` at the time of this migration: this file never imports the app.

Downgrade drops the column.

Revision ID: 0072
Revises: 0071
Create Date: 2026-12-30
"""

from collections.abc import Sequence
from typing import Any

import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0072"
down_revision: str | None = "0071"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

# Frozen copy of the selectable groups of `contracts/agent-actions.json`.
GROUP_ACTIONS: dict[str, tuple[str, ...]] = {
    "consulta": (
        "get_current_user",
        "list_projects",
        "get_project",
        "list_project_repositories",
        "get_global_settings",
        "list_epics",
        "get_epic",
        "get_epic_report",
        "get_kanban_board",
        "list_epic_cards",
        "get_card",
        "list_card_runs",
        "get_card_chain",
        "get_card_logs",
        "list_agents",
        "list_agent_tags",
        "get_agent",
        "list_models",
        "get_pipeline",
        "list_boards",
        "get_card_handoff",
        "list_repo_templates",
        "list_agent_actions",
    ),
    "cards": ("create_card", "update_card", "update_card_handoff"),
    "movimentacao": ("move_card", "archive_card"),
    "execucao": (
        "run_card",
        "retry_card",
        "cancel_card",
        "run_card_agent",
        "restart_card_agent",
        "stop_card_agent",
        "set_card_agentic_execution",
    ),
    "epicos": (
        "create_epic",
        "start_technical_refinement",
        "send_technical_message",
        "answer_technical_questions",
        "retry_epic_preparation",
        "generate_epic_cards_for_changes",
    ),
    "discover": (
        "list_ideas",
        "get_idea",
        "get_idea_file",
        "create_idea",
        "update_idea_text",
        "update_idea_title",
        "add_idea_files",
        "delete_idea_file",
        "add_idea_link",
        "delete_idea_link",
        "start_idea_refinement",
        "send_idea_message",
        "answer_idea_questions",
        "cancel_idea_turn",
    ),
    "notas": ("list_notes", "get_note", "create_note", "update_note", "archive_note", "reopen_note"),
}

agents = sa.table(
    "agents",
    sa.column("id", sa.Uuid()),
    sa.column("actions", JSON_TYPE),
    sa.column("declined_actions", JSON_TYPE),
)


def declined_for(selected: Any) -> list[str]:
    """Unselected actions of every group that is partially selected, sorted."""
    if isinstance(selected, str):
        try:
            selected = json.loads(selected)
        except ValueError:
            return []
    chosen = {a for a in (selected or []) if isinstance(a, str)}
    declined: set[str] = set()
    for group in GROUP_ACTIONS.values():
        members = set(group)
        if chosen & members and not members <= chosen:
            declined |= members - chosen
    return sorted(declined)


def upgrade() -> None:
    with op.batch_alter_table("agents") as batch:
        batch.add_column(sa.Column("declined_actions", JSON_TYPE, nullable=False, server_default="[]"))

    conn = op.get_bind()
    for agent_id, actions in conn.execute(sa.select(agents.c.id, agents.c.actions)).all():
        declined = declined_for(actions)
        if declined:
            conn.execute(agents.update().where(agents.c.id == agent_id).values(declined_actions=declined))


def downgrade() -> None:
    with op.batch_alter_table("agents") as batch:
        batch.drop_column("declined_actions")
