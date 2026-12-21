"""Guardrails for the MCP catalog size and the CI triggers of epic pull requests (issue #412).

The exact tool count belongs to the MCP server contract (`mcp-server/tests/contract/test_tools.py` and the
docs gate). Tests of the backend must derive it instead of copying the number, and the Tests workflow must
run for pull requests whose base is an epic feature branch, where card PRs actually land.
"""

import ast
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "tests.yml"
MCP_HTTP_TESTS = Path(__file__).parent / "test_mcp_http.py"
EPIC_BRANCH = "epic/76be5000-executar-um-agente-isolado-da-cadeia-do"


def _pull_request_branches(workflow: str) -> list[str]:
    """The `on.pull_request.branches` patterns of a GitHub Actions workflow file."""
    lines = workflow.splitlines()
    start = next(
        index
        for index, line in enumerate(lines)
        if line.startswith("  pull_request:") and line.strip() == "pull_request:"
    )
    for index in range(start + 1, len(lines)):
        line = lines[index]
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        if indent <= 2:
            break
        if not line.strip().startswith("branches:"):
            continue
        inline = line.partition(":")[2].strip()
        if inline.startswith("["):
            return [item.strip().strip("'\"") for item in inline[1:-1].split(",") if item.strip()]
        patterns: list[str] = []
        for subline in lines[index + 1 :]:
            if not subline.strip() or subline.lstrip().startswith("#"):
                continue
            if len(subline) - len(subline.lstrip()) <= indent:
                break
            stripped = subline.strip()
            if stripped.startswith("- "):
                patterns.append(stripped[2:].strip().strip("'\""))
        return patterns
    return []


def _matches_branch(pattern: str, branch: str) -> bool:
    """GitHub Actions branch filter semantics: `*` excludes `/`, `**` includes it."""
    parts: list[str] = []
    index = 0
    while index < len(pattern):
        char = pattern[index]
        if char == "*":
            if index + 1 < len(pattern) and pattern[index + 1] == "*":
                parts.append(".*")
                index += 2
                continue
            parts.append("[^/]*")
        elif char == "?":
            parts.append("[^/]")
        else:
            parts.append(re.escape(char))
        index += 1
    return re.fullmatch("".join(parts), branch) is not None


def test_tests_workflow_runs_for_epic_pull_requests() -> None:
    branches = _pull_request_branches(WORKFLOW.read_text(encoding="utf-8"))
    assert branches, "tests.yml has no on.pull_request.branches trigger"
    assert any(_matches_branch(pattern, EPIC_BRANCH) for pattern in branches), (
        f"tests.yml does not run for pull requests based on epic branches like {EPIC_BRANCH!r}: {branches!r}"
    )
    assert any(_matches_branch(pattern, "main") for pattern in branches), "main pull requests must keep running"


def _literal_len_comparisons(source: str) -> list[int]:
    """Lines where an assertion compares `len(...)` with an integer literal."""
    lines: list[int] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Compare):
            continue
        operands = [node.left, *node.comparators]
        calls_len = any(
            isinstance(operand, ast.Call)
            and isinstance(operand.func, ast.Name)
            and operand.func.id == "len"
            for operand in operands
        )
        has_int = any(
            isinstance(operand, ast.Constant)
            and isinstance(operand.value, int)
            and not isinstance(operand.value, bool)
            for operand in operands
        )
        if calls_len and has_int:
            lines.append(node.lineno)
    return lines


def test_backend_mcp_http_tests_derive_the_tool_count_instead_of_copying_it() -> None:
    source = MCP_HTTP_TESTS.read_text(encoding="utf-8")
    assert _literal_len_comparisons(source) == [], (
        "test_mcp_http.py hardcodes the MCP tool count; derive it from the local catalog like the parity test"
    )
