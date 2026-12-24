"""The runner's coded list of always-blocked MCP operations against contracts/agent-actions.json
(epic 1cc2aba3 D2: the runner is installed apart, so it keeps a copy that this test keeps honest)."""

import json
from pathlib import Path

from agentic_runner.harnesses.agy import AGY_MCP_DENIED
from agentic_runner.harnesses.claude import AGENTIC_MCP_DENIED

CATALOG = Path(__file__).resolve().parents[2] / "contracts" / "agent-actions.json"
CLAUDE_PREFIX = "mcp__agentic-dev__"
AGY_PREFIX, AGY_SUFFIX = "mcp(agentic-dev:", ")"

# Blocked in the catalog but not yet denied by the runner: AD-423 aligns both lists with the file and empties
# this set. Until then the test pins the divergence exactly, so it cannot grow or hide a new one.
PENDING_RUNNER_ALIGNMENT = frozenset(
    {
        # configuracao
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
        # aprovacao
        "approve_epic",
        "submit_technical_review",
        "close_idea",
        "confirm_idea",
        "discard_idea",
        "close_technical_refinement",
    }
)


def _blocked_in_catalog() -> set[str]:
    actions = json.loads(CATALOG.read_text(encoding="utf-8"))["actions"]
    return {action["name"] for action in actions if action.get("blocked")}


def _claude_denied() -> set[str]:
    return {entry.removeprefix(CLAUDE_PREFIX) for entry in AGENTIC_MCP_DENIED}


def _agy_denied() -> set[str]:
    return {entry.removeprefix(AGY_PREFIX).removesuffix(AGY_SUFFIX) for entry in AGY_MCP_DENIED}


def test_the_catalog_blocks_21_operations() -> None:
    assert len(_blocked_in_catalog()) == 21


def test_claude_and_agy_deny_the_same_operations() -> None:
    assert _claude_denied() == _agy_denied()


def test_the_runner_never_denies_what_the_catalog_does_not_block() -> None:
    assert _claude_denied() - _blocked_in_catalog() == set()
    assert _agy_denied() - _blocked_in_catalog() == set()


def test_the_runner_list_diverges_from_the_catalog_only_by_the_pending_alignment() -> None:
    blocked = _blocked_in_catalog()
    assert blocked - _claude_denied() == PENDING_RUNNER_ALIGNMENT
    assert blocked - _agy_denied() == PENDING_RUNNER_ALIGNMENT
