import re
from pathlib import Path

import pytest
import typer

from agentic_runner import cli
from agentic_runner.tools.command_policy import (
    DEFAULT_POLICY,
    READ_COMMANDS,
    RTK_ONLY_READ_COMMANDS,
    WRITE_ONLY_COMMANDS,
    PolicyError,
    bash_rule,
    load_policy,
    requires_write,
    with_rtk,
)


def test_with_rtk_adds_the_rtk_form_of_each_prefix() -> None:
    assert with_rtk(["git status", "ls"]) == ["git status", "rtk git status", "ls", "rtk ls"]
    assert bash_rule("gh pr view") == "Bash(gh pr view:*)"


def test_read_only_agents_may_read_git_github_and_rtk() -> None:
    allowed = DEFAULT_POLICY.read_only_allowed()
    for rule in ("Bash(gh pr view:*)", "Bash(gh pr diff:*)", "Bash(git status:*)", "Bash(rtk git status:*)",
                 "Bash(rtk grep:*)", "Bash(rtk gain:*)", "Bash(rtk gh pr view:*)"):
        assert rule in allowed


def test_external_effects_are_denied_with_and_without_rtk() -> None:
    denied = DEFAULT_POLICY.read_only_denied()
    for rule in ("Bash(git push:*)", "Bash(rtk git push:*)", "Bash(gh pr create:*)", "Bash(rtk gh pr merge:*)",
                 "Bash(gh api:*)", "Bash(npm publish:*)"):
        assert rule in denied


def test_no_read_command_is_shadowed_by_a_deny_rule() -> None:
    """A deny rule wins in Claude Code: no allowed prefix may start with a denied one."""
    allowed = [*with_rtk(READ_COMMANDS), *RTK_ONLY_READ_COMMANDS]
    denied = with_rtk(WRITE_ONLY_COMMANDS)
    assert not [(a, d) for a in allowed for d in denied if a == d or a.startswith(f"{d} ")]
    assert not set(DEFAULT_POLICY.read_only_allowed()) & set(DEFAULT_POLICY.read_only_denied())


def test_commands_that_run_anything_are_not_read_commands() -> None:
    allowed = [*with_rtk(READ_COMMANDS), *RTK_ONLY_READ_COMMANDS]
    for prefix in ("find", "sed", "awk", "rtk proxy", "rtk find -exec", "gh api", "git push"):
        assert prefix not in allowed
    assert not any(p.startswith(("find", "sed", "awk", "rtk proxy")) for p in allowed)


def write_toml(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "permissions.toml"
    path.write_text(text)
    return path


def test_no_permissions_file_means_the_default_policy() -> None:
    assert load_policy(None) == DEFAULT_POLICY
    assert DEFAULT_POLICY.extra_rules == 0 and DEFAULT_POLICY.write_denied() == []


def test_permissions_file_adds_rules_per_mode(tmp_path: Path) -> None:
    policy = load_policy(write_toml(tmp_path, """
[read_only]
allow = ["uv run pytest", "git status"]
deny = ["gh pr checkout"]
[write]
deny = ["git push --force"]
"""))
    assert policy.extra_rules == 3  # `git status` is already a default
    assert {"Bash(uv run pytest:*)", "Bash(rtk uv run pytest:*)"} <= set(policy.read_only_allowed())
    assert {"Bash(gh pr checkout:*)", "Bash(rtk gh pr checkout:*)"} <= set(policy.read_only_denied())
    assert set(DEFAULT_POLICY.read_only_denied()) <= set(policy.read_only_denied())
    assert policy.write_denied() == ["Bash(git push --force:*)", "Bash(rtk git push --force:*)"]


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("[read_only\nallow = []", "Expected"),
        ("[other]\nallow = []", "unknown section [other]"),
        ("read_only = 1", "[read_only] must be a table"),
        ("[write]\nallow = ['x']", "unknown key write.allow"),
        ("[read_only]\nallow = 'ls'", "read_only.allow must be a list of non-empty strings"),
        ("[read_only]\nallow = ['  ']", "read_only.allow must be a list of non-empty strings"),
        ("[read_only]\nallow = ['git push origin']", "'git push origin' is denied by 'git push'"),
        ("[read_only]\nallow = ['make deploy']\ndeny = ['make']", "'make deploy' is denied by 'make'"),
    ],
)
def test_invalid_permissions_file(tmp_path: Path, text: str, error: str) -> None:
    with pytest.raises(PolicyError, match=re.escape(error)):
        load_policy(write_toml(tmp_path, text))


def test_missing_permissions_file_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(PolicyError):
        load_policy(tmp_path / "missing.toml")


def test_cli_uses_the_data_dir_file_and_stops_on_an_invalid_one(tmp_path: Path) -> None:
    assert cli._load_policy(None, tmp_path) == DEFAULT_POLICY
    write_toml(tmp_path, "[write]\ndeny = ['git push --force']")
    assert cli._load_policy(None, tmp_path).write_deny == ("git push --force",)
    with pytest.raises(typer.Exit) as exc:
        cli._load_policy(write_toml(tmp_path, "nope"), tmp_path)
    assert exc.value.exit_code == 2


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("git push origin main", True),
        ("rtk git push", True),
        ("git status | cat; gh  pr   merge 3", True),
        ("echo ok\ngh api repos/x -X POST", True),
        ("git pushed", False),
        ("gh pr view 3 && rtk git status", False),
        ("echo 'git push'", False),
    ],
)
def test_requires_write_checks_each_command_of_the_line(command: str, expected: bool) -> None:
    assert requires_write(command) is expected
