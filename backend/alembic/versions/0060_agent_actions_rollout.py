"""agents_actions_rollout: fills agents.actions and skills from 90 days of use (epic 1cc2aba3, D9)

Data migration, atomic with the deploy (runs at container start). For every agent used in a column pipeline
step (`pipeline_steps.scope = 'column'`):

1. `actions` = the exact Agentic Dev MCP operations seen in `usage_record_steps.tools[].name` of column calls
   (`usage_records.stage_kind = 'column'`, `steps_reported`) in the last 90 days, blocked operations removed,
   no group completed. Claude names carry the `mcp__agentic-dev__` prefix; the other harnesses (agy) are matched
   by suffix, after a separator, longest operation first.
2. `skills` = the skills in `agent_runs.skills_called` of the agent's runs in the window, every scope.
3. An agent without detailed history ends with empty actions and skills and `no_history = true`.
4. `version += 1` and `rollout_summary` records previous skills/actions, what was filled, what was removed for
   being blocked, the window and the new version.

Agents outside column pipelines keep skills, actions and version. Jobs already dispatched finish with their old
snapshot (the runner never rereads the agent). The catalog below is a frozen copy: this file never imports the app.

Downgrade restores the previous skills and actions of the agents carrying this rollout's summary and clears the
summary; the version is not lowered (runs already recorded keep the number). The columns go with 0059's downgrade.

Revision ID: 0060
Revises: 0059
Create Date: 2026-12-25
"""

import json
import re
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0060"
down_revision: str | None = "0059"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

ROLLOUT_ID = "0060"
WINDOW_DAYS = 90
CLAUDE_PREFIX = "mcp__agentic-dev__"

# Frozen copy of the catalog of `contracts/agent-actions.json` (epic 1cc2aba3, D2) at the time of the rollout.
CATALOG_ACTIONS: tuple[str, ...] = (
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
    "get_agent",
    "list_models",
    "get_pipeline",
    "list_boards",
    "get_card_handoff",
    "list_repo_templates",
    "list_agent_actions",
    "create_card",
    "update_card",
    "update_card_handoff",
    "move_card",
    "archive_card",
    "run_card",
    "retry_card",
    "cancel_card",
    "run_card_agent",
    "restart_card_agent",
    "stop_card_agent",
    "set_card_agentic_execution",
    "create_epic",
    "start_technical_refinement",
    "send_technical_message",
    "answer_technical_questions",
    "retry_epic_preparation",
    "generate_epic_cards_for_changes",
    "list_ideas",
    "get_idea",
    "get_idea_file",
    "create_idea",
    "update_idea_text",
    "add_idea_files",
    "delete_idea_file",
    "add_idea_link",
    "delete_idea_link",
    "start_idea_refinement",
    "send_idea_message",
    "answer_idea_questions",
    "cancel_idea_turn",
    "list_notes",
    "get_note",
    "create_note",
    "update_note",
    "archive_note",
    "reopen_note",
)

BLOCKED_ACTIONS: tuple[str, ...] = (
    "delete_card",
    "delete_agent",
    "archive_epic",
    "create_project",
    "update_project",
    "add_project_repository",
    "update_project_repository",
    "unlink_project_repository",
    "create_agent",
    "update_agent",
    "set_pipeline",
    "set_column_auto_advance",
    "set_column_handoff",
    "set_board_default_repository",
    "create_project_from_template",
    "approve_epic",
    "submit_technical_review",
    "close_idea",
    "confirm_idea",
    "discard_idea",
    "close_technical_refinement",
)

ALL_OPERATIONS = frozenset((*CATALOG_ACTIONS, *BLOCKED_ACTIONS))
# Longest first: `update_card_handoff` must win over a shorter operation that is a suffix of it.
_BY_LENGTH = sorted(ALL_OPERATIONS, key=len, reverse=True)
_SUFFIX = re.compile(r"(?:^|[^A-Za-z0-9])(" + "|".join(re.escape(op) for op in _BY_LENGTH) + r")$")

agents = sa.table(
    "agents",
    sa.column("id", sa.Uuid()),
    sa.column("skills", JSON_TYPE),
    sa.column("actions", JSON_TYPE),
    sa.column("rollout_summary", JSON_TYPE),
    sa.column("version", sa.Integer()),
)
pipeline_steps = sa.table("pipeline_steps", sa.column("agent_id", sa.Uuid()), sa.column("scope", sa.String()))
usage_records = sa.table(
    "usage_records",
    sa.column("id", sa.Uuid()),
    sa.column("agent_id", sa.Uuid()),
    sa.column("stage_kind", sa.String()),
    sa.column("steps_reported", sa.Boolean()),
    sa.column("occurred_at", sa.DateTime(timezone=True)),
)
usage_record_steps = sa.table(
    "usage_record_steps", sa.column("usage_record_id", sa.Uuid()), sa.column("tools", JSON_TYPE)
)
agent_runs = sa.table(
    "agent_runs",
    sa.column("agent_id", sa.Uuid()),
    sa.column("skills_called", JSON_TYPE),
    sa.column("created_at", sa.DateTime(timezone=True)),
)


def _json(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return None
    return value


def operation_of(tool_name: Any) -> str | None:
    """The catalog operation a recorded tool name stands for, or None when it is not an Agentic Dev operation."""
    if not isinstance(tool_name, str):
        return None
    if tool_name.startswith("mcp__"):
        if not tool_name.startswith(CLAUDE_PREFIX):
            return None
        operation = tool_name[len(CLAUDE_PREFIX) :]
        return operation if operation in ALL_OPERATIONS else None
    found = _SUFFIX.search(tool_name)
    return found.group(1) if found else None


def _strings(value: Any) -> Iterable[str]:
    parsed = _json(value)
    if isinstance(parsed, list):
        for item in parsed:
            if isinstance(item, str) and item:
                yield item


def upgrade() -> None:
    conn = op.get_bind()
    now = datetime.now(UTC)
    start = now - timedelta(days=WINDOW_DAYS)

    column_agents = {
        row[0]
        for row in conn.execute(sa.select(pipeline_steps.c.agent_id).where(pipeline_steps.c.scope == "column").distinct())
    }
    if not column_agents:
        return

    used: dict[Any, set[str]] = {}
    removed: dict[Any, set[str]] = {}
    with_detail: set[Any] = set()
    steps_query = (
        sa.select(usage_records.c.agent_id, usage_record_steps.c.tools)
        .select_from(usage_records.outerjoin(usage_record_steps, usage_record_steps.c.usage_record_id == usage_records.c.id))
        .where(
            usage_records.c.agent_id.in_(column_agents),
            usage_records.c.stage_kind == "column",
            usage_records.c.steps_reported.is_(True),
            usage_records.c.occurred_at >= start,
        )
    )
    for agent_id, tools in conn.execute(steps_query):
        with_detail.add(agent_id)
        for tool in _json(tools) or []:
            operation = operation_of(tool.get("name") if isinstance(tool, dict) else None)
            if operation is None:
                continue
            if operation in BLOCKED_ACTIONS:
                removed.setdefault(agent_id, set()).add(operation)
            else:
                used.setdefault(agent_id, set()).add(operation)

    skills: dict[Any, set[str]] = {}
    runs_query = sa.select(agent_runs.c.agent_id, agent_runs.c.skills_called).where(
        agent_runs.c.agent_id.in_(column_agents), agent_runs.c.created_at >= start
    )
    for agent_id, called in conn.execute(runs_query):
        skills.setdefault(agent_id, set()).update(_strings(called))

    for agent_id, previous_skills, previous_actions, version in conn.execute(
        sa.select(agents.c.id, agents.c.skills, agents.c.actions, agents.c.version).where(agents.c.id.in_(column_agents))
    ).all():
        detailed = agent_id in with_detail
        filled_actions = sorted(used.get(agent_id, ())) if detailed else []
        filled_skills = sorted(skills.get(agent_id, ())) if detailed else []
        new_version = (version or 1) + 1
        summary = {
            "rollout": ROLLOUT_ID,
            "version": new_version,
            "window": {"days": WINDOW_DAYS, "from": start.isoformat(), "to": now.isoformat()},
            "previous_skills": list(_json(previous_skills) or []),
            "previous_actions": list(_json(previous_actions) or []),
            "filled": {"actions": filled_actions, "skills": filled_skills},
            "removed_forbidden": sorted(removed.get(agent_id, ())) if detailed else [],
            "no_history": not detailed,
        }
        conn.execute(
            agents.update()
            .where(agents.c.id == agent_id)
            .values(actions=filled_actions, skills=filled_skills, rollout_summary=summary, version=new_version)
        )


def downgrade() -> None:
    conn = op.get_bind()
    for agent_id, summary in conn.execute(sa.select(agents.c.id, agents.c.rollout_summary)).all():
        parsed = _json(summary)
        if not isinstance(parsed, dict) or parsed.get("rollout") != ROLLOUT_ID:
            continue
        conn.execute(
            agents.update()
            .where(agents.c.id == agent_id)
            .values(
                skills=list(parsed.get("previous_skills") or []),
                actions=list(parsed.get("previous_actions") or []),
                rollout_summary=None,
            )
        )
