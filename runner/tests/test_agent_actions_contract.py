"""The runner's coded list of always-blocked MCP operations against contracts/agent-actions.json
(epic 1cc2aba3 D2: the runner is installed apart, so it keeps a copy that this test keeps honest)."""

import json
from pathlib import Path

from agentic_runner.harnesses.agy import AGY_MCP_DENIED
from agentic_runner.harnesses.blocked_actions import BLOCKED_ACTIONS
from agentic_runner.harnesses.claude import AGENTIC_MCP_DENIED, ANY_SERVER_MCP_DENIED

CATALOG = Path(__file__).resolve().parents[2] / "contracts" / "agent-actions.json"
CLAUDE_PREFIX = "mcp__agentic-dev__"
AGY_PREFIX, AGY_SUFFIX = "mcp(agentic-dev:", ")"

def _blocked_in_catalog() -> set[str]:
    actions = json.loads(CATALOG.read_text(encoding="utf-8"))["actions"]
    return {action["name"] for action in actions if action.get("blocked")}


def _claude_denied() -> set[str]:
    return {entry.removeprefix(CLAUDE_PREFIX) for entry in AGENTIC_MCP_DENIED}


def _agy_denied() -> set[str]:
    return {entry.removeprefix(AGY_PREFIX).removesuffix(AGY_SUFFIX) for entry in AGY_MCP_DENIED}


def test_the_catalog_blocks_23_operations() -> None:
    assert len(_blocked_in_catalog()) == 23


def test_claude_and_agy_deny_the_same_operations() -> None:
    assert _claude_denied() == _agy_denied()


def test_the_runner_never_denies_what_the_catalog_does_not_block() -> None:
    assert _claude_denied() - _blocked_in_catalog() == set()
    assert _agy_denied() - _blocked_in_catalog() == set()


def test_the_runner_copy_equals_the_catalog_blocks_exactly() -> None:
    assert len(BLOCKED_ACTIONS) == len(set(BLOCKED_ACTIONS))
    assert set(BLOCKED_ACTIONS) == _blocked_in_catalog()


def test_claude_and_agy_deny_exactly_the_catalog_blocks() -> None:
    blocked = _blocked_in_catalog()
    assert _claude_denied() == blocked
    assert _agy_denied() == blocked
    assert {entry.removeprefix("mcp__*__") for entry in ANY_SERVER_MCP_DENIED} == blocked


def test_update_idea_title_is_denied_to_the_discover_agent_in_both_harnesses() -> None:
    from fnmatch import fnmatchcase

    from agentic_runner.harnesses.agy import AGY_DISCOVER_MCP_DENIED
    from agentic_runner.harnesses.claude import DISCOVER_MCP_DENIED

    assert any(fnmatchcase(f"{CLAUDE_PREFIX}update_idea_title", rule) for rule in DISCOVER_MCP_DENIED)
    assert any(fnmatchcase(f"{AGY_PREFIX}update_idea_title{AGY_SUFFIX}", rule) for rule in AGY_DISCOVER_MCP_DENIED)
    # The rule is specific to idea tools: a tool without "idea" in the name is not caught by it.
    assert not any(fnmatchcase(f"{CLAUDE_PREFIX}update_card", rule) for rule in DISCOVER_MCP_DENIED)
    assert not any(fnmatchcase(f"{AGY_PREFIX}update_card{AGY_SUFFIX}", rule) for rule in AGY_DISCOVER_MCP_DENIED)


def _catalog_names() -> set[str]:
    actions = json.loads(CATALOG.read_text(encoding="utf-8"))["actions"]
    return {action["name"] for action in actions}


def test_codex_idea_list_is_every_catalog_operation_with_idea_in_the_name() -> None:
    from agentic_runner.harnesses.blocked_actions import IDEA_ACTIONS

    assert len(IDEA_ACTIONS) == len(set(IDEA_ACTIONS)) == 17
    assert set(IDEA_ACTIONS) == {name for name in _catalog_names() if "idea" in name}


def test_codex_legacy_list_is_the_irreversible_three_of_agy() -> None:
    from agentic_runner.harnesses.agy import AGY_LEGACY_MCP_DENIED
    from agentic_runner.harnesses.blocked_actions import LEGACY_BLOCKED_ACTIONS

    assert {f"mcp(agentic-dev:{op})" for op in LEGACY_BLOCKED_ACTIONS} == set(AGY_LEGACY_MCP_DENIED)
    assert set(LEGACY_BLOCKED_ACTIONS) <= set(BLOCKED_ACTIONS)
