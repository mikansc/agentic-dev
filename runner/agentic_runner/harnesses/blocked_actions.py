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
    "set_board_column_roles",
    "create_project_from_template",
    "approve_epic",
    "submit_technical_review",
    "close_idea",
    "confirm_idea",
    "discard_idea",
    "close_technical_refinement",
    "start_complementary_round",
    "cancel_complementary_round",
    "confirm_technical_changes",
)

# Non-card jobs keep blocking only the irreversible three (epic 1cc2aba3, D6); Codex's `disabled_tools` takes no globs.
LEGACY_BLOCKED_ACTIONS: tuple[str, ...] = ("delete_card", "delete_agent", "archive_epic")

# Operations with `idea` in the name, blocked to the Discover agent (what `mcp(agentic-dev:*idea*)` matches in agy);
# `disabled_tools` accepts no globs, so the names are spelled out (epic 0a700664, D6).
IDEA_ACTIONS: tuple[str, ...] = (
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
    "close_idea",
    "confirm_idea",
    "discard_idea",
)
