from pathlib import Path

import pytest

from agentic_runner.tools.step_summary import OUTSIDE_REPO, summarize_command, summarize_target

REPO = Path("/work/repo")


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ('git commit -m "texto"', "git commit"),
        ("git commit -m 'a | b && c'", "git commit"),
        ('FOO=1 BAR="x y" uv run pytest -q', "uv run"),
        ("git status | head", "git status"),
        ("npm test && npm run build", "npm test"),
        ("git log; git diff", "git log"),
        ("pytest -q > out.txt 2>&1", "pytest"),
        ("ls -la", "ls"),
        ("git -C repo status", "git"),
        ("/usr/bin/git push origin main", "git push"),
        ("echo hi\nrm -rf x", "echo"),
        ('git commit -m "unbalanced', "git commit"),
        ("FOO=1", None),
        ("", None),
        (None, None),
    ],
)
def test_bash_keeps_program_and_known_subcommand_only(command: object, expected: str | None) -> None:
    assert summarize_command(command) == expected


def test_unknown_program_never_records_its_arguments() -> None:
    assert summarize_command("curl -H 'Authorization: x' https://a.b") == "curl"
    assert summarize_command("mytool secret-arg") == "mytool"


def test_file_tools_use_repo_relative_paths() -> None:
    assert summarize_target("Read", {"file_path": "/work/repo/src/a.py"}, REPO) == "src/a.py"
    assert summarize_target("Edit", {"file_path": "src/b.py"}, REPO) == "src/b.py"
    assert summarize_target("NotebookEdit", {"notebook_path": "/work/repo/n.ipynb"}, REPO) == "n.ipynb"
    assert summarize_target("Grep", {"pattern": "secret", "path": "/work/repo/src"}, REPO) == "src"
    assert summarize_target("Grep", {"pattern": "secret"}, REPO) is None


def test_paths_outside_the_repo_are_masked() -> None:
    assert summarize_target("Read", {"file_path": "/etc/passwd"}, REPO) == OUTSIDE_REPO
    assert summarize_target("Read", {"file_path": "../other/x"}, REPO) == OUTSIDE_REPO
    assert summarize_target("Write", {"file_path": "/work/repository/x"}, REPO) == OUTSIDE_REPO
    assert summarize_target("Read", {"file_path": "/work/repo/a.py"}, None) == OUTSIDE_REPO


def test_other_tools_record_only_their_name() -> None:
    assert summarize_target("Skill", {"skill": "review"}, REPO) is None
    assert summarize_target("mcp__agentic-dev__get_card", {"card_id": "x"}, REPO) is None
    assert summarize_target("WebSearch", {"query": "q"}, REPO) is None
    assert summarize_target("Bash", "not a dict", REPO) is None
