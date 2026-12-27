"""Unit tests for `AgyAdapter` and `AgyOutputParser` (feature 035, T026)."""

import json
import shlex
from pathlib import Path
from typing import Any

import pytest

from agentic_runner.harnesses.agy import (
    AGY_DISCOVER_MCP_DENIED,
    AGY_LEGACY_MCP_DENIED,
    AGY_MCP_DENIED,
    AgyAdapter,
    AgyOutputParser,
)
from agentic_runner.tools.agent_output import MAX_STEP_TOOLS, MAX_STEPS, MAX_TOOL_TARGET_CHARS
from agentic_runner.tools.command_policy import DEFAULT_POLICY, READ_COMMANDS, CommandPolicy
from tests.conftest import GITHUB_TOKEN_PREFIX

REPO = Path("/work/repo")


def feed(parser: AgyOutputParser, *events: dict[str, Any] | str) -> list[str | None]:
    return [parser.feed(e if isinstance(e, str) else json.dumps(e) + "\n") for e in events]


def _settings_from_args(args: list[str]) -> dict[str, Any]:
    return dict(json.loads(args[args.index("--settings") + 1]))


def test_agy_adapter_metadata() -> None:
    adapter = AgyAdapter()
    assert adapter.id == "agy"
    assert adapter.binary == "agy"
    assert adapter.allowed_env_keys == ()
    assert adapter.secret_env_keys == ()
    assert adapter.effort_levels == ("low", "medium", "high", "xhigh", "max")


def test_build_command_puts_effort_right_after_model() -> None:
    adapter = AgyAdapter()
    cmd = adapter.build_command(
        {"name": "Dev", "can_write": True, "model": "gemini-2.5-pro", "effort": "high"},
        "Implement",
        DEFAULT_POLICY,
    )
    args = shlex.split(cmd)
    assert args[args.index("--effort") + 1] == "high"
    assert args.index("--effort") == args.index("--model") + 2

    without = shlex.split(adapter.build_command({"name": "Dev", "model": "gemini-2.5-pro"}, "p", DEFAULT_POLICY))
    assert "--effort" not in without


def test_build_command_rejects_unknown_or_dash_effort() -> None:
    adapter = AgyAdapter()
    with pytest.raises(ValueError, match="Unsupported effort 'turbo'"):
        adapter.build_command({"name": "A", "model": "m", "effort": "turbo"}, "hi", DEFAULT_POLICY)
    with pytest.raises(ValueError, match="must not start with '-'"):
        adapter.build_command({"name": "A", "model": "m", "effort": "-high"}, "hi", DEFAULT_POLICY)


def test_build_command_refuses_a_prompt_too_large_for_argv_before_the_exec() -> None:
    """R1 (PR 500): `agy -p` has no stdin input, so a prompt above the argv limit fails with a clear message."""
    adapter = AgyAdapter()
    step = {"name": "Discover", "model": "m"}
    fits = "a" * 100_000
    assert shlex.split(adapter.build_command(step, fits, DEFAULT_POLICY, discover=True))[-1] == fits
    with pytest.raises(ValueError, match=r"100001 bytes, acima do limite de 100000 bytes .* harness claude"):
        adapter.build_command(step, fits + "a", DEFAULT_POLICY, discover=True)


def test_build_command_read_only_and_discover_flags() -> None:
    adapter = AgyAdapter()
    policy = CommandPolicy(read_allow=(*READ_COMMANDS, "uv run pytest"), read_deny=DEFAULT_POLICY.read_deny)

    cmd = adapter.build_command(
        {"name": "Reviewer", "can_write": False, "model": "gemini-2.5-pro"},
        "Review this PR",
        policy,
        command_override="should-be-ignored {prompt}",
    )
    args = shlex.split(cmd)
    assert args[:4] == ["agy", "--output-format", "stream-json", "--model"]
    assert args[4] == "gemini-2.5-pro"
    assert "--sandbox" in args
    assert "--mode" not in args
    assert "plan" not in args
    assert args[-2:] == ["-p", "Review this PR"]

    settings = _settings_from_args(args)
    allow = set(settings["permissions"]["allow"])
    deny = set(settings["permissions"]["deny"])
    assert {"mcp(agentic-dev)", "read_file(*)", "command(uv run pytest *)", "command(uv run pytest)"} <= allow
    assert {"command(rtk uv run pytest *)", "command(rtk git status *)", "command(rtk ls *)"} <= allow
    assert {"write_file(*)", *AGY_LEGACY_MCP_DENIED, "command(git push *)", "command(rtk git push *)"} <= deny
    assert "mcp(agentic-dev:*idea*)" not in deny

    # Discover forces read-only even if can_write=True and denies *idea* MCP tools.
    discover_cmd = adapter.build_command(
        {"name": "Discover", "can_write": True},
        "Next question",
        DEFAULT_POLICY,
        session_id="conv-123",
        discover=True,
    )
    d_args = shlex.split(discover_cmd)
    assert "--sandbox" in d_args
    assert "--mode" not in d_args
    assert d_args[d_args.index("--resume") + 1] == "conv-123"
    d_settings = _settings_from_args(d_args)
    assert set(AGY_DISCOVER_MCP_DENIED) <= set(d_settings["permissions"]["deny"])


def test_build_command_write_mode_and_force_read_only() -> None:
    adapter = AgyAdapter()
    policy = CommandPolicy(write_deny=("git push --force",))

    write_cmd = adapter.build_command(
        {"name": "Dev", "can_write": True, "model": "sonnet-4"},
        "Implement feature",
        policy,
        command_override="ignored",
    )
    args = shlex.split(write_cmd)
    assert "--sandbox" not in args
    assert args[args.index("--mode") + 1] == "accept-edits"
    assert args[-2:] == ["-p", "Implement feature"]
    settings = _settings_from_args(args)
    assert settings["toolPermission"] == "always-proceed"
    assert settings["permissions"]["allow"] == ["command(*)", "write_file(*)", "read_file(*)", "mcp(agentic-dev)"]
    assert set(settings["permissions"]["deny"]) == {
        *AGY_LEGACY_MCP_DENIED,
        "command(git push --force *)",
        "command(git push --force)",
        "command(rtk git push --force *)",
        "command(rtk git push --force)",
    }

    # force_read_only overrides can_write=True (e.g. handoff retry).
    ro_cmd = adapter.build_command(
        {"name": "Dev", "can_write": True},
        "Fix handoff",
        policy,
        session_id="conv-9",
        force_read_only=True,
    )
    ro_args = shlex.split(ro_cmd)
    assert "--sandbox" in ro_args
    assert "--mode" not in ro_args
    assert ro_args[ro_args.index("--resume") + 1] == "conv-9"


def test_build_command_rejects_dash_model_and_supports_resume() -> None:
    adapter = AgyAdapter()
    with pytest.raises(ValueError, match="must not start with '-'"):
        adapter.build_command({"name": "A", "model": "--bad"}, "hi", DEFAULT_POLICY)
    assert adapter.supports_resume({"name": "A"}, command_override="no-session-flags") is True
    assert adapter.supports_resume({"name": "A", "command": "echo hi"}) is False


def test_parser_streams_text_tools_and_complete_usage() -> None:
    parser = AgyOutputParser(REPO, model="gemini-2.5-pro")
    shown = feed(
        parser,
        {"event": "init", "conversation_id": "conv-1", "init": {"cwd": str(REPO)}},
        {
            "event": "step_update",
            "step_update": {
                "conversation_id": "conv-1",
                "step_index": 1,
                "state": "ACTIVE",
                "step_type": "agent_response",
                "text_delta": "Hello ",
            },
        },
        {
            "event": "step_update",
            "step_update": {
                "conversation_id": "conv-1",
                "step_index": 1,
                "state": "ACTIVE",
                "step_type": "agent_response",
                "text_delta": "",
            },
        },
        {
            "event": "step_update",
            "step_update": {
                "conversation_id": "conv-1",
                "step_index": 1,
                "state": "DONE",
                "step_type": "agent_response",
                "text_delta": "world\n",
                "usage": {"input_tokens": 100, "output_tokens": 25, "cache_read_tokens": 40},
            },
        },
        {
            "event": "step_update",
            "step_update": {
                "conversation_id": "conv-1",
                "step_index": 2,
                "state": "ACTIVE",
                "step_type": "tool",
                "tool_name": "run_command",
                "tool_info": {"name": "run_command", "parameters": {"CommandLine": "rtk ls -A"}},
            },
        },
        {
            "event": "step_update",
            "step_update": {
                "conversation_id": "conv-1",
                "step_index": 2,
                "state": "DONE",
                "step_type": "tool",
                "tool_name": "run_command",
                "tool_info": {"name": "run_command", "parameters": {"CommandLine": "rtk ls -A"}},
            },
        },
        {
            "event": "step_update",
            "step_update": {
                "conversation_id": "conv-1",
                "step_index": 3,
                "state": "ACTIVE",
                "step_type": "tool",
                "tool_name": "view_file",
                "tool_info": {"name": "view_file", "parameters": {"AbsolutePath": "/work/repo/src/main.py"}},
            },
        },
        {
            "event": "result",
            "result": {
                "conversation_id": "conv-1",
                "status": "SUCCESS",
                "response": "## Done\n26\n",
                "duration_seconds": 3.456,
                "num_turns": 2,
                "usage": {"input_tokens": 500, "output_tokens": 80, "cache_read_tokens": 120},
            },
        },
    )

    assert shown == [None, "Hello ", None, "world\n", "⚙ run_command\n", None, "⚙ view_file\n", None]
    assert parser.mode == "json"
    assert parser.session_id == "conv-1"
    assert parser.has_result is True
    assert parser.is_error is False
    assert parser.error_text is None
    assert parser.output == "## Done\n26"
    assert parser.usage == {
        "state": "complete",
        "input_tokens": 500,
        "output_tokens": 80,
        "cache_read_tokens": 120,
        "cache_write_tokens": 0,
        "cost_usd": None,
        "duration_ms": 3456,
        "num_turns": 2,
        "models": [
            {
                "model": "gemini-2.5-pro",
                "input_tokens": 500,
                "output_tokens": 80,
                "cache_read_tokens": 120,
                "cache_write_tokens": 0,
                "cost_usd": None,
            }
        ],
        "steps": [
            {
                "position": 1,
                "model": "gemini-2.5-pro",
                "input_tokens": 100,
                "output_tokens": 25,
                "cache_read_tokens": 40,
                "cache_write_tokens": 0,
                "text_chars": 12,
                "tools": [
                    {"name": "run_command", "target": "rtk ls"},
                    {"name": "view_file", "target": "src/main.py"},
                ],
            }
        ],
        "output_chars": 10,
        "output_kind": "markdown",
        "tool_signature": ["run_command", "view_file"],
        "truncated": False,
    }


def test_parser_partial_usage_and_synthetic_tool_step() -> None:
    parser = AgyOutputParser(REPO)
    feed(
        parser,
        {"event": "init", "conversation_id": "conv-2"},
        {
            "event": "step_update",
            "step_update": {
                "step_index": 1,
                "state": "ACTIVE",
                "step_type": "tool",
                "tool_name": "write_to_file",
                "tool_info": {"parameters": {"TargetFile": "/work/repo/app.py"}},
            },
        },
        {
            "event": "step_update",
            "step_update": {
                "step_index": 2,
                "state": "DONE",
                "step_type": "agent_response",
                "text_delta": "working",
                "usage": {"input_tokens": 12, "output_tokens": 4},
            },
        },
    )
    assert parser.output == "working"
    usage = parser.usage
    assert usage is not None
    assert usage["state"] == "partial"
    assert usage["cost_usd"] is None
    assert (usage["input_tokens"], usage["output_tokens"]) == (12, 4)
    assert usage["models"][0]["model"] == "agy"
    assert len(usage["steps"]) == 2
    assert usage["steps"][0]["tools"] == [{"name": "write_to_file", "target": "app.py"}]


def _agy_tool(index: int, tool_name: str, **parameters: Any) -> dict[str, Any]:
    return {
        "event": "step_update",
        "step_update": {
            "step_index": index,
            "state": "ACTIVE",
            "step_type": "tool",
            "tool_name": tool_name,
            "tool_info": {"parameters": parameters},
        },
    }


def test_run_command_steps_skip_prefixes_and_resolve_files_from_cwd() -> None:
    parser = AgyOutputParser(REPO)
    feed(
        parser,
        {"event": "step_update", "step_update": {"step_index": 0, "step_type": "agent_response", "text_delta": "x", "usage": {"input_tokens": 1}}},
        _agy_tool(1, "run_command", CommandLine="cd runner && pytest -q"),
        _agy_tool(2, "run_command", CommandLine="cat a.py", Cwd="/work/repo/docs"),
        _agy_tool(3, "run_command", CommandLine="cat a.py"),
        _agy_tool(4, "run_command", CommandLine="cat a.py", Cwd="/elsewhere"),
        _agy_tool(5, "run_command", CommandLine="head -n 5 $F", Cwd="/work/repo"),
    )
    assert parser.usage is not None
    targets = [t["target"] for t in parser.usage["steps"][0]["tools"]]
    # No state between commands: the second command's Cwd does not leak into the third.
    assert targets == ["pytest", "cat docs/a.py", "cat a.py", "cat (fora do repo)", "head"]


def test_a_failing_summary_does_not_break_the_agy_run(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_args: Any) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr("agentic_runner.harnesses.agy.describe_target", boom)
    parser = AgyOutputParser(REPO)
    shown = feed(
        parser,
        {"event": "step_update", "step_update": {"step_index": 0, "step_type": "agent_response", "text_delta": "x", "usage": {"input_tokens": 1}}},
        _agy_tool(1, "run_command", CommandLine="cat a.py"),
        {"event": "result", "result": {"status": "SUCCESS", "response": "ok"}},
    )
    assert shown[1] == "⚙ run_command\n"
    assert parser.output == "ok" and parser.is_error is False


def test_parser_error_status_raw_mode_and_caps() -> None:
    err = AgyOutputParser(REPO)
    feed(err, {"event": "result", "result": {"status": "FAILED", "response": "boom"}})
    assert err.is_error is True
    assert err.output == "boom"
    # Free-form `response` prose is never error metadata (R11).
    assert err.error_text is None
    assert err.error_details == []

    raw = AgyOutputParser(REPO)
    shown = feed(raw, "\n", "plain line\n", '{"event": "result"}\n')
    assert raw.mode == "raw"
    assert shown == ["\n", "plain line\n", '{"event": "result"}\n']
    assert raw.output == 'plain line\n{"event": "result"}'
    assert raw.usage is None

    capped = AgyOutputParser(REPO)
    events: list[dict[str, Any]] = [
        {"event": "step_update", "step_update": {"step_index": i, "step_type": "agent_response", "text_delta": "x", "usage": {"input_tokens": 1}}}
        for i in range(MAX_STEPS + 2)
    ]
    feed(capped, *events)
    assert capped.usage is not None
    assert len(capped.usage["steps"]) == MAX_STEPS
    assert capped.usage["truncated"] is True

    tools_capped = AgyOutputParser(REPO)
    feed(
        tools_capped,
        {
            "event": "step_update",
            "step_update": {"step_index": 0, "step_type": "agent_response", "text_delta": "x", "usage": {"input_tokens": 1}},
        },
        *[
            {
                "event": "step_update",
                "step_update": {
                    "step_index": i,
                    "state": "ACTIVE",
                    "step_type": "tool",
                    "tool_name": "view_file",
                    "tool_info": {"parameters": {"Path": "d/" + ("a" * 300)}},
                },
            }
            for i in range(1, MAX_STEP_TOOLS + 3)
        ],
    )
    assert tools_capped.usage is not None
    tools = tools_capped.usage["steps"][0]["tools"]
    assert len(tools) == MAX_STEP_TOOLS
    assert len(tools[0]["target"]) == MAX_TOOL_TARGET_CHARS
    assert tools_capped.usage["truncated"] is True


def test_is_session_not_found_detects_stderr_and_mismatched_conversation_id() -> None:
    adapter = AgyAdapter()
    parser = AgyOutputParser(REPO)
    parser.session_id = "new-conv-uuid"

    # Without a requested session_id, never flagged.
    assert adapter.is_session_not_found('warning: conversation "x" not found', parser, None) is False
    # Matching conversation_id and clean stderr -> OK.
    assert adapter.is_session_not_found("", parser, "new-conv-uuid") is False
    # Stderr warning -> detected.
    assert adapter.is_session_not_found('warning: conversation "old-uuid" not found\n', None, "old-uuid") is True
    # Exit 0 silent new conversation_id without stderr warning -> detected via mismatch.
    assert adapter.is_session_not_found("", parser, "old-uuid") is True


def test_agy_error_metadata_capture_and_secret_redaction() -> None:
    api_key = GITHUB_TOKEN_PREFIX + "1234567890abcdefghij1234567890"
    custom_secret = "agy-secret-value-xyz"
    parser = AgyOutputParser(REPO)
    feed(
        parser,
        {
            "event": "step_update",
            "step_update": {
                "step_type": "agent_response",
                "error": {"code": "RESOURCE_EXHAUSTED", "message": f"Quota exceeded ({api_key})"},
            },
        },
        {
            "event": "result",
            "result": {
                "status": "ERROR",
                "error_code": "RESOURCE_EXHAUSTED",
                "error": {"message": f"429 quota exceeded for {api_key}"},
            },
        },
    )
    parser.feed_stderr(f"failed with {custom_secret} and {api_key}\n", secrets=[custom_secret])

    assert parser.is_error is True
    assert parser.error_subtype == "RESOURCE_EXHAUSTED"
    assert parser.error_text is not None
    assert api_key not in parser.error_text
    assert "***" in parser.error_text
    joined = "\n".join(parser.error_details)
    assert "RESOURCE_EXHAUSTED" in joined
    assert "quota exceeded" in joined
    assert api_key not in joined
    assert custom_secret not in parser.stderr_text
    assert api_key not in parser.stderr_text


def test_agy_error_event_and_success_clears_error_subtype() -> None:
    err_parser = AgyOutputParser(REPO)
    feed(
        err_parser,
        {
            "event": "error",
            "error": {"code": "UNAVAILABLE", "message": "Service unavailable (503)"},
        },
    )
    assert err_parser.is_error is True
    assert err_parser.error_subtype == "UNAVAILABLE"
    assert err_parser.error_details == ["UNAVAILABLE | Service unavailable (503)"]

    ok_parser = AgyOutputParser(REPO)
    feed(
        ok_parser,
        {
            "event": "step_update",
            "step_update": {"error": {"code": "UNAVAILABLE", "message": "503 Service Unavailable"}},
        },
        {"event": "result", "result": {"status": "SUCCESS", "response": "ok"}},
    )
    assert ok_parser.is_error is False
    assert ok_parser.error_subtype is None
    assert ok_parser.error_details == []


def test_agy_nested_error_objects_are_flattened() -> None:
    parser = AgyOutputParser(REPO)
    feed(
        parser,
        {
            "event": "error",
            "error": {"status": "FAILED", "error": {"code": 503, "message": "Overloaded"}},
        },
        {
            "event": "error",
            "error": {"error": {"code": 429, "message": "Too many"}},
        },
    )
    assert parser.error_details == [
        "FAILED | code=503 | Overloaded",
        "code=429 | Too many",
    ]


def test_agy_explicit_secrets_redacted_in_stream_json_error_metadata() -> None:
    custom_secret = "my-custom-agy-auth-token-xyz"
    parser = AgyOutputParser(REPO)
    parser.set_secrets([custom_secret])
    feed(
        parser,
        {
            "event": "step_update",
            "step_update": {"error": {"code": "UNAVAILABLE", "message": f"failed {custom_secret}"}},
        },
        {
            "event": "result",
            "result": {"status": "ERROR", "error": f"denied for {custom_secret}"},
        },
    )
    assert parser.error_text is not None
    assert custom_secret not in parser.error_text
    assert "***" in parser.error_text
    assert all(custom_secret not in item for item in parser.error_details)

    feed_secret = "my-agy-feed-secret-999"
    parser2 = AgyOutputParser(REPO)
    parser2.feed(
        json.dumps({"event": "error", "error": {"code": "UNAVAILABLE", "message": f"boom {feed_secret}"}}),
        secrets=[feed_secret],
    )
    assert parser2.error_text is not None
    assert feed_secret not in parser2.error_text
    assert all(feed_secret not in item for item in parser2.error_details)


def test_agy_numeric_error_code_sets_error_subtype() -> None:
    err_parser = AgyOutputParser(REPO)
    feed(err_parser, {"event": "error", "error": {"code": 429, "message": "Too many"}})
    assert err_parser.error_subtype == "429"

    res_parser = AgyOutputParser(REPO)
    feed(res_parser, {"event": "result", "result": {"status": "ERROR", "error": {"code": 503, "message": "Down"}}})
    assert res_parser.error_subtype == "503"

    step_parser = AgyOutputParser(REPO)
    feed(step_parser, {"event": "step_update", "step_update": {"error": {"code": 500, "message": "Boom"}}})
    assert step_parser.error_subtype == "500"

    bool_parser = AgyOutputParser(REPO)
    feed(bool_parser, {"event": "error", "error": {"code": True, "message": "Ignored bool"}})
    assert bool_parser.error_subtype is None


def _deny_of(step: dict[str, object]) -> set[str]:
    command = AgyAdapter().build_command(step, "Go", CommandPolicy(write_deny=("git push --force",)))
    return set(_settings_from_args(shlex.split(command))["permissions"]["deny"])


def test_card_job_denies_only_the_fixed_blocks_in_reading_and_writing() -> None:
    for can_write in (False, True):
        # Even a restricted step: agy has no per-agent selection, only the 21 fixed blocks (D5).
        deny = _deny_of({"name": "Dev", "can_write": can_write, "card_job": True, "restricted": True, "actions": []})
        assert set(AGY_MCP_DENIED) <= deny
        assert {"mcp(agentic-dev:approve_epic)", "mcp(agentic-dev:create_agent)", "mcp(agentic-dev:delete_card)"} <= deny
        assert not [d for d in deny if d.startswith("mcp(agentic-dev:") and d not in AGY_MCP_DENIED]


def test_non_card_agy_steps_keep_the_three_legacy_denials() -> None:
    deny = _deny_of({"name": "Dev", "can_write": True})
    assert {d for d in deny if d.startswith("mcp(")} == set(AGY_LEGACY_MCP_DENIED)
    assert "mcp(agentic-dev:approve_epic)" not in deny
