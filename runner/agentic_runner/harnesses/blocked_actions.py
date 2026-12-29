"""Agentic Dev MCP operations an agent never reaches in a card job, whatever its selection (epic 1cc2aba3, D2, D20).

The runner is installed apart from the repository, so it keeps this copy of the `blocked` entries of
`contracts/agent-actions.json`; `tests/test_agent_actions_contract.py` fails when the two differ.
"""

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
    "create_agent_tag",
    "update_agent_tag",
    "delete_agent_tag",
    "update_agent",
    "set_pipeline",
    "set_column_auto_advance",
    "set_board_default_repository",
    "create_project_from_template",
    "approve_epic",
    "submit_technical_review",
    "close_idea",
    "confirm_idea",
    "discard_idea",
    "close_technical_refinement",
)
