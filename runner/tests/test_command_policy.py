from agentic_runner.tools.command_policy import (
    DEFAULT_POLICY,
    READ_COMMANDS,
    RTK_ONLY_READ_COMMANDS,
    WRITE_ONLY_COMMANDS,
    bash_rule,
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
