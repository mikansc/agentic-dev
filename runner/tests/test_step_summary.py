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


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("cd x && pytest", "pytest"),
        ("cd x; pytest -q", "pytest"),
        ("export A=1 && cd x && pushd y && uv run pytest", "uv run"),
        ("pushd x && make test", "make test"),
        ("cd a && cd b ; export C=1 ; npm test", "npm test"),
        ("cd x\npytest", "pytest"),
        ("cd x\n\nexport A=1\ngit status", "git status"),
        ("cd x && \\\n  pytest", "pytest"),
        ("# nota\ncd x && pytest", "pytest"),
        ("cd x # entra\nls", "ls"),
        ("cd pasta", "cd"),
        ("export FOO=1", "export"),
        ("cd a && export B=1", "cd"),
        ("git status && cd x && ls", "git status"),
        ("cd x | pytest", "cd"),
        ("cd x && pytest | tee out", "pytest"),
        ("FOO=1 cd x && BAR=2 pytest", "pytest"),
        ("cd 'a b' && pytest", "pytest"),
        ("(cd x && pytest)", None),
        ('git commit -m "a; b && c"', "git commit"),
        ("pytest -q > out.txt 2>&1", "pytest"),
        ("pytest 2>/dev/null &", "pytest"),
        ("cd x || pytest", "cd"),
        ("ls", "ls"),
        ("rg -n foo src", "rg"),
        ("rtk git status", "rtk git"),
    ],
)
def test_prefixes_are_skipped_up_to_the_real_command(command: str, expected: str | None) -> None:
    assert summarize_command(command) == expected


def test_lexer_failure_falls_back_to_the_first_line_program(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(_command: str) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr("agentic_runner.tools.step_summary._tokenize", boom)
    assert summarize_command("FOO=1 git commit -m x && git push") == "git commit"
    assert summarize_command("cd x && pytest") == "cd"  # the old reading, never an error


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


def test_agy_tools_are_summarized() -> None:
    assert summarize_target("run_command", {"CommandLine": "rtk git status"}, REPO) == "rtk git"
    assert summarize_target("run_command", {"command": "uv run pytest -q"}, REPO) == "uv run"
    assert summarize_target("view_file", {"AbsolutePath": "/work/repo/src/a.py"}, REPO) == "src/a.py"
    assert summarize_target("read_file", {"Path": "/work/repo/src/b.py"}, REPO) == "src/b.py"
    assert summarize_target("write_to_file", {"TargetFile": "/work/repo/new.py"}, REPO) == "new.py"
    assert summarize_target("write_file", {"Path": "out.txt"}, REPO) == "out.txt"
    assert summarize_target("replace_file_content", {"TargetFile": "/work/repo/x.py"}, REPO) == "x.py"
    assert summarize_target("multi_replace_file_content", {"TargetFile": "/etc/passwd"}, REPO) == OUTSIDE_REPO
    assert summarize_target("edit_file", {"Path": "y.py"}, REPO) == "y.py"
    assert summarize_target("list_dir", {"DirectoryPath": "/work/repo/src"}, REPO) == "src"
    assert summarize_target("find_by_name", {"SearchDirectory": "/work/repo/tests"}, REPO) == "tests"
    assert summarize_target("grep_search", {"SearchPath": "/work/repo/app"}, REPO) == "app"
    assert summarize_target("grep_search", {"Query": "foo"}, REPO) is None
