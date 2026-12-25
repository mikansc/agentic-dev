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


def test_the_catalog_blocks_21_operations() -> None:
    assert len(_blocked_in_catalog()) == 21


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
