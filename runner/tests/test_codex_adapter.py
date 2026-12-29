"""Unit tests for `CodexAdapter.build_command` and session handling (epic 0a700664, D1/D3/D5)."""

import shlex
from pathlib import Path

import pytest

from agentic_runner.harnesses.codex import CODEX_EFFORT_LEVELS, CodexAdapter, CodexOutputParser
from agentic_runner.tools.command_policy import DEFAULT_POLICY

GITDIR = Path("/clones/shop/.git")


def build(step: dict[str, object] | None = None, **kwargs: object) -> list[str]:
    merged = {"name": "Dev", "model": "gpt-5.4", **(step or {})}
    return shlex.split(CodexAdapter().build_command(merged, "prompt that stays out of argv", DEFAULT_POLICY, **kwargs))  # type: ignore[arg-type]


def test_adapter_metadata() -> None:
    adapter = CodexAdapter()
    assert (adapter.id, adapter.binary) == ("codex", "codex")
    assert adapter.prompt_on_stdin is True
    assert adapter.allowed_env_keys == () and adapter.secret_env_keys == ()
    assert adapter.effort_levels == CODEX_EFFORT_LEVELS == ("none", "minimal", "low", "medium", "high", "xhigh")


def test_write_mode_uses_workspace_write_gitdir_and_network() -> None:
    args = build({"can_write": True}, writable_dirs=[GITDIR])

    assert args[:4] == ["codex", "exec", "--json", "--skip-git-repo-check"]
    assert args[args.index("-m") + 1] == "gpt-5.4"
    assert 'approval_policy="never"' in args
    assert args[args.index("--sandbox") + 1] == "workspace-write"
    assert args[args.index("--add-dir") + 1] == str(GITDIR)
    assert "sandbox_workspace_write.network_access=true" in args
    assert args[-1] == "-"
    assert "prompt that stays out of argv" not in args


@pytest.mark.parametrize(
    "step, kwargs",
    [
        ({"can_write": False}, {}),
        ({}, {}),
        ({"can_write": True}, {"force_read_only": True}),
        ({"can_write": True}, {"discover": True}),
    ],
)
def test_read_only_modes_use_the_read_only_sandbox_without_extra_reach(step: dict[str, object], kwargs: dict[str, object]) -> None:
    args = build(step, writable_dirs=[GITDIR], **kwargs)

    assert args[args.index("--sandbox") + 1] == "read-only"
    assert "--add-dir" not in args
    assert "workspace-write" not in args
    assert not any("network_access" in a for a in args)


def test_effort_goes_through_model_reasoning_effort_and_unknown_levels_are_refused() -> None:
    args = build({"effort": "xhigh"})
    assert args[args.index("model_reasoning_effort=xhigh") - 1] == "-c"
    assert not any(a.startswith("model_reasoning_effort") for a in build())
    assert build({"effort": "none"})  # `none` exists in Codex only

    with pytest.raises(ValueError, match="Unsupported effort 'max'"):
        build({"effort": "max"})  # the other CLIs' top level is not Codex's
    with pytest.raises(ValueError, match="must not start with '-'"):
        build({"effort": "-high"})
    with pytest.raises(ValueError, match="must not start with '-'"):
        build({"model": "--dangerously-bypass-approvals-and-sandbox"})


def test_resume_puts_the_options_before_the_subcommand_and_reads_stdin() -> None:
    args = build({"can_write": False}, session_id="thread-1")

    assert args[-3:] == ["resume", "thread-1", "-"]
    assert args.index("--sandbox") < args.index("resume")
    assert args.index("--json") < args.index("resume")
    assert "resume" not in build()
    with pytest.raises(ValueError, match="Invalid session id"):
        build(session_id="--last")


def test_explicit_step_command_bypasses_the_adapter_and_resume() -> None:
    adapter = CodexAdapter()
    step = {"name": "X", "command": "echo hi"}
    assert adapter.build_command(step, "p", DEFAULT_POLICY) == "echo hi"
    assert adapter.supports_resume(step) is False
    assert adapter.supports_resume({"name": "X"}, command_override="ignored") is True


def test_session_not_found_by_stderr_or_by_a_different_thread() -> None:
    adapter = CodexAdapter()
    parser = CodexOutputParser()
    assert adapter.is_session_not_found("", parser, None) is False
    assert adapter.is_session_not_found("Error: No saved session found with ID abc", parser, "abc") is True
    assert adapter.is_session_not_found("thread abc not found", None, "abc") is True
    assert adapter.is_session_not_found("some other failure", parser, "abc") is False
    # Benign stderr from a tool's own log must not discard a successful answer.
    assert adapter.is_session_not_found("grep: no thread found in the index", None, "abc") is False
    assert adapter.is_session_not_found("no session found with ID other", None, "abc") is False

    parser.session_id = "abc"
    assert adapter.is_session_not_found("", parser, "abc") is False
    parser.session_id = "fresh"
    assert adapter.is_session_not_found("", parser, "abc") is True


def test_create_parser_returns_a_codex_parser() -> None:
    parser = CodexAdapter().create_parser(Path("/work"), model="gpt-5.4")
    assert isinstance(parser, CodexOutputParser)
