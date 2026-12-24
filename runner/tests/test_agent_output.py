import json
from pathlib import Path
from typing import Any

import pytest

from agentic_runner.tools import agent_output
from agentic_runner.tools.agent_output import (
    MAX_STEP_TOOLS,
    MAX_STEPS,
    MAX_TOOL_TARGET_CHARS,
    AgentOutputParser,
    StderrBuffer,
    format_denials,
    merge_usage,
)
from agentic_runner.tools.command_policy import requires_write
from tests.conftest import (
    FAKE_ANTHROPIC_KEY,
    FAKE_ANTHROPIC_KEY_PREFIX,
    FAKE_ANTHROPIC_KEY_SUFFIX,
    FAKE_JWT,
    FAKE_JWT_HEADER,
    FAKE_URL_CREDENTIALS,
    FAKE_URL_PASSWORD,
    OPENAI_PROJECT_KEY_PREFIX,
)


def feed(parser: AgentOutputParser, *events: dict[str, Any] | str) -> list[str | None]:
    return [parser.feed(e if isinstance(e, str) else json.dumps(e) + "\n") for e in events]


def tool(name: str, **tool_input: Any) -> dict[str, Any]:
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": tool_input}]}}


def test_result_event_is_the_answer_and_skills_are_collected_in_order() -> None:
    parser = AgentOutputParser()
    shown = feed(
        parser,
        {"type": "system", "subtype": "init"},
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "Thinking"}]}},
        tool("Skill", skill="review"),
        tool("Read", file_path="a.py"),
        tool("Skill", command="review"),
        {"type": "user", "message": {"content": []}},
        {"type": "result", "subtype": "success", "is_error": False, "result": "Final answer\n"},
    )
    assert parser.mode == "json"
    assert parser.output == "Final answer"
    assert parser.skills_called == ["review", "review"]
    assert parser.is_error is False
    assert shown == [None, "Thinking\n", "⚙ Skill: review\n", "⚙ Read\n", "⚙ Skill: review\n", None, None]


def test_error_result_marks_failure() -> None:
    parser = AgentOutputParser()
    feed(parser, {"type": "result", "subtype": "error_max_turns", "is_error": True, "result": ""})
    assert parser.is_error is True


def test_without_result_falls_back_to_assistant_text() -> None:
    parser = AgentOutputParser()
    feed(parser, {"type": "assistant", "message": {"content": [{"type": "text", "text": "partial"}]}})
    assert parser.output == "partial"


def test_plain_output_is_the_answer() -> None:
    parser = AgentOutputParser()
    shown = feed(parser, "\n", "hello\n", '{"type": "result", "result": "ignored"}\n', "world\n")
    assert parser.mode == "raw"
    assert parser.output == 'hello\n{"type": "result", "result": "ignored"}\nworld'
    assert parser.skills_called == []
    assert shown[1] == "hello\n"


def test_non_json_lines_in_json_mode_are_logged() -> None:
    parser = AgentOutputParser()
    shown = feed(parser, {"type": "system"}, "warning: something\n")
    assert shown == [None, "warning: something\n"]


def denial(tool_name: str, **tool_input: Any) -> dict[str, Any]:
    return {"tool_name": tool_name, "tool_use_id": "toolu_1", "tool_input": tool_input}


def test_permission_denials_are_collected_from_the_result() -> None:
    parser = AgentOutputParser()
    denials = [denial("Write", file_path="/repo/a.md"), denial("Bash", command="git push"), "junk"]
    feed(parser, {"type": "result", "subtype": "success", "result": "ok", "permission_denials": denials})
    assert parser.permission_denials == denials[:2]
    assert not parser.is_error


def test_no_denials_without_the_field_or_without_stream_json() -> None:
    parser = AgentOutputParser()
    feed(parser, {"type": "result", "subtype": "success", "result": "ok"})
    assert parser.permission_denials == []
    raw = AgentOutputParser()
    feed(raw, "plain output\n")
    assert raw.permission_denials == []


def test_denials_are_formatted_relative_to_the_repo(tmp_path: Path) -> None:
    denials = [
        denial("Write", file_path=str(tmp_path / "specs/x/spec.md")),
        denial("Bash", command="git push origin main"),
        denial("NotebookEdit", notebook_path=str(tmp_path / "nb.ipynb")),
        denial("Write", file_path="/tmp/outside.txt"),
        denial("WebFetch"),
    ]
    assert format_denials(denials, tmp_path) == (
        "Denied 5 action(s): Write specs/x/spec.md; Bash git push origin main; NotebookEdit nb.ipynb; "
        "Write /tmp/outside.txt; WebFetch"
    )


def test_denied_commands_that_require_write_access_say_so(tmp_path: Path) -> None:
    denials = [
        denial("Bash", command="git push origin main"),
        denial("Bash", command="git status && rtk gh pr create --fill"),
        denial("Bash", command="rtk git status"),
        denial("Write", file_path=str(tmp_path / "a.md")),
    ]
    assert format_denials(denials, tmp_path, requires_write) == (
        "Denied 4 action(s): Bash git push origin main (exige agente com escrita); "
        "Bash git status && rtk gh pr create --fill (exige agente com escrita); Bash rtk git status; Write a.md"
    )
    assert "exige" not in format_denials(denials, tmp_path)


def test_denial_list_is_capped(tmp_path: Path) -> None:
    assert format_denials([denial("Bash", command="x" * 300)], tmp_path) == f"Denied 1 action(s): Bash {'x' * 200}"
    many = format_denials([denial("Bash", command=f"cmd{i}") for i in range(25)], tmp_path)
    assert many.startswith("Denied 25 action(s): Bash cmd0; ")
    assert many.endswith("; Bash cmd19; … (+5 more)")


def test_init_event_exposes_the_session_id_without_changing_the_rest() -> None:
    parser = AgentOutputParser()
    shown = feed(
        parser,
        {"type": "system", "subtype": "init", "session_id": "abc"},
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "Hi"}]}},
        {"type": "result", "subtype": "success", "is_error": False, "result": "done", "session_id": "abc"},
    )
    assert parser.session_id == "abc"
    assert shown == [None, "Hi\n", None]
    assert (parser.output, parser.is_error, parser.error_text) == ("done", False, None)


def test_session_id_is_none_without_init_event() -> None:
    parser = AgentOutputParser()
    feed(parser, {"type": "system", "subtype": "other", "session_id": "x"}, {"type": "result", "result": "ok"})
    assert parser.session_id is None
    raw = AgentOutputParser()
    feed(raw, "plain\n")
    assert raw.session_id is None


def test_error_result_exposes_its_text() -> None:
    parser = AgentOutputParser()
    feed(parser, {"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "No conversation found with session ID: x"})
    assert parser.has_result is True
    assert parser.error_text == "No conversation found with session ID: x"
    assert AgentOutputParser().has_result is False


# ---------- usage (feature 020) ----------


def assistant(message_id: str, model: str = "claude-opus-5-5", **usage: int) -> dict[str, Any]:
    return {
        "type": "assistant",
        "message": {"id": message_id, "model": model, "content": [{"type": "text", "text": "…"}], "usage": usage},
    }


RESULT_WITH_USAGE: dict[str, Any] = {
    "type": "result", "subtype": "success", "is_error": False, "result": "done",
    "usage": {"input_tokens": 1200, "output_tokens": 3400, "cache_read_input_tokens": 85000,
              "cache_creation_input_tokens": 9100},
    "total_cost_usd": 0.4213, "duration_ms": 61234, "num_turns": 7,
    "modelUsage": {
        "claude-opus-5-5": {"inputTokens": 1100, "outputTokens": 3300, "cacheReadInputTokens": 85000,
                            "cacheCreationInputTokens": 9100, "costUSD": 0.4101, "contextWindow": 200000},
        "claude-haiku-5-5": {"inputTokens": 100, "outputTokens": 100, "costUSD": 0.0112},
    },
}


STEP_KEYS = ("steps", "output_chars", "output_kind", "tool_signature", "truncated")


def totals(parser: AgentOutputParser) -> dict[str, Any] | None:
    """The usage without the additive per-step fields (covered by the steps tests below)."""
    usage = parser.usage
    return None if usage is None else {k: v for k, v in usage.items() if k not in STEP_KEYS}


def test_result_usage_is_complete_and_normalized() -> None:
    parser = AgentOutputParser()
    feed(parser, assistant("m1", input_tokens=5, output_tokens=5), RESULT_WITH_USAGE)
    assert totals(parser) == {
        "state": "complete",
        "input_tokens": 1200, "output_tokens": 3400, "cache_read_tokens": 85000, "cache_write_tokens": 9100,
        "cost_usd": 0.4213, "duration_ms": 61234, "num_turns": 7,
        "models": [
            {"model": "claude-opus-5-5", "input_tokens": 1100, "output_tokens": 3300,
             "cache_read_tokens": 85000, "cache_write_tokens": 9100, "cost_usd": 0.4101},
            {"model": "claude-haiku-5-5", "input_tokens": 100, "output_tokens": 100,
             "cache_read_tokens": 0, "cache_write_tokens": 0, "cost_usd": 0.0112},
        ],
    }


def test_without_result_usage_is_partial_and_each_message_counts_once() -> None:
    parser = AgentOutputParser()
    tokens = {"input_tokens": 10, "output_tokens": 20, "cache_read_input_tokens": 30, "cache_creation_input_tokens": 40}
    # Claude Code repeats a message's usage on every event of that message (one per content block).
    feed(parser, assistant("m1", **tokens), assistant("m1", **tokens), assistant("m1", **tokens),
         assistant("m2", model="claude-haiku-5-5", input_tokens=1, output_tokens=2))
    assert totals(parser) == {
        "state": "partial",
        "input_tokens": 11, "output_tokens": 22, "cache_read_tokens": 30, "cache_write_tokens": 40,
        "cost_usd": None, "duration_ms": None, "num_turns": None,
        "models": [
            {"model": "claude-opus-5-5", "input_tokens": 10, "output_tokens": 20,
             "cache_read_tokens": 30, "cache_write_tokens": 40, "cost_usd": None},
            {"model": "claude-haiku-5-5", "input_tokens": 1, "output_tokens": 2,
             "cache_read_tokens": 0, "cache_write_tokens": 0, "cost_usd": None},
        ],
    }


def test_raw_output_and_json_without_usage_have_no_usage() -> None:
    raw = AgentOutputParser()
    feed(raw, "hello\n")
    assert raw.usage is None
    plain = AgentOutputParser()
    feed(plain, {"type": "assistant", "message": {"content": [{"type": "text", "text": "hi"}]}},
         {"type": "result", "subtype": "success", "result": "hi"})
    assert plain.usage is None


def test_invalid_numbers_are_sanitized() -> None:
    parser = AgentOutputParser()
    feed(parser, {**RESULT_WITH_USAGE, "usage": {"input_tokens": -5, "output_tokens": "x"},
                  "total_cost_usd": -1, "modelUsage": None})
    usage = parser.usage
    assert usage is not None
    assert (usage["input_tokens"], usage["output_tokens"], usage["cost_usd"], usage["models"]) == (0, 0, None, [])


def test_merge_usage_sums_attempts() -> None:
    complete = AgentOutputParser()
    feed(complete, RESULT_WITH_USAGE)
    partial = AgentOutputParser()
    feed(partial, assistant("m1", input_tokens=1, output_tokens=1))
    assert merge_usage(None, None) is None
    assert merge_usage(complete.usage, None) == complete.usage
    both = merge_usage(complete.usage, complete.usage)
    assert both is not None
    assert (both["state"], both["input_tokens"], both["cost_usd"], both["num_turns"]) == ("complete", 2400, 0.8426, 14)
    assert both["models"][0]["cost_usd"] == 0.8202
    mixed = merge_usage(partial.usage, complete.usage)
    assert mixed is not None
    assert (mixed["state"], mixed["input_tokens"], mixed["cost_usd"]) == ("partial", 1201, None)
    assert all(m["cost_usd"] is None for m in mixed["models"])
    assert mixed["models"][0]["input_tokens"] == 1101


# ---------- usage.steps (ADR D3, D4) ----------

REPO = Path("/work/repo")


def message(message_id: str, *blocks: dict[str, Any], model: str = "claude-opus-5-5", **usage: int) -> dict[str, Any]:
    return {"type": "assistant", "message": {"id": message_id, "model": model, "content": list(blocks), "usage": usage}}


def use(name: str, block_id: str = "t", **tool_input: Any) -> dict[str, Any]:
    return {"type": "tool_use", "id": block_id, "name": name, "input": tool_input}


def text(value: str) -> dict[str, Any]:
    return {"type": "text", "text": value}


def steps_of(parser: AgentOutputParser) -> list[dict[str, Any]]:
    usage = parser.usage
    assert usage is not None
    return usage["steps"]  # type: ignore[no-any-return]


def test_one_step_per_message_id_with_tokens_text_and_tools() -> None:
    parser = AgentOutputParser(REPO)
    tokens: dict[str, Any] = {"input_tokens": 10, "output_tokens": 20, "cache_read_input_tokens": 30, "cache_creation_input_tokens": 40}
    feed(
        parser,
        message("m1", text("hello"), **tokens),
        message("m1", use("Bash", "t1", command='git commit -m "texto"'), **tokens),
        message("m1", use("Read", "t2", file_path="/work/repo/a.py"), use("Skill", "t3", skill="review"), **tokens),
        message("m2", use("Read", "t4", file_path="/etc/passwd"), model="claude-haiku-5-5", input_tokens=1),
    )
    assert steps_of(parser) == [
        {"position": 1, "model": "claude-opus-5-5", "input_tokens": 10, "output_tokens": 20, "cache_read_tokens": 30,
         "cache_write_tokens": 40, "text_chars": 5, "origin": None,
         "tools": [{"name": "Bash", "target": "git commit"}, {"name": "Read", "target": "a.py"},
                   {"name": "Skill", "target": None}]},
        {"position": 2, "model": "claude-haiku-5-5", "input_tokens": 1, "output_tokens": 0, "cache_read_tokens": 0,
         "cache_write_tokens": 0, "text_chars": 0, "origin": None, "tools": [{"name": "Read", "target": "(fora do repo)"}]},
    ]


def test_repeated_events_of_a_tool_call_are_not_duplicated() -> None:
    parser = AgentOutputParser(REPO)
    feed(parser, message("m1", use("Bash", "t1", command="ls"), input_tokens=1),
         message("m1", use("Bash", "t1", command="ls"), input_tokens=1))
    assert steps_of(parser)[0]["tools"] == [{"name": "Bash", "target": "ls"}]


def test_usage_carries_output_size_kind_and_sorted_tool_signature() -> None:
    parser = AgentOutputParser(REPO)
    feed(parser, message("m1", use("Read", "a", file_path="x"), use("Bash", "b", command="ls"), input_tokens=1),
         message("m2", use("Read", "c", file_path="y"), input_tokens=1),
         {"type": "result", "subtype": "success", "result": "## Resumo\nok", "usage": {"input_tokens": 2}})
    usage = parser.usage
    assert usage is not None
    assert (usage["state"], usage["output_chars"], usage["output_kind"], usage["truncated"]) == ("complete", 12, "markdown", False)
    assert usage["tool_signature"] == ["Bash", "Read"]


def test_output_kind_is_json_markdown_or_text() -> None:
    def kind(result: str) -> Any:
        parser = AgentOutputParser(REPO)
        feed(parser, message("m1", input_tokens=1), {"type": "result", "subtype": "success", "result": result})
        return (parser.usage or {})["output_kind"]

    assert kind('{"a": 1}') == "json"
    assert kind("{not json") == "text"
    assert kind("# Título\ncorpo") == "markdown"
    assert kind("só texto livre") == "text"


def test_no_prompt_or_raw_text_in_the_usage() -> None:
    parser = AgentOutputParser(REPO)
    feed(parser, message("m1", text("SEGREDO-NA-RESPOSTA"), use("Bash", "t", command="curl -H 'Authorization: SEGREDO' x"),
                         use("Write", "w", file_path="/work/repo/f", content="SEGREDO-CONTEUDO"), input_tokens=1))
    assert "SEGREDO" not in json.dumps(parser.usage)


def test_run_cut_before_result_reports_collected_steps_as_partial_without_cost() -> None:
    parser = AgentOutputParser(REPO)
    feed(parser, message("m1", use("Bash", "t", command="git status"), input_tokens=7, output_tokens=3))
    usage = parser.usage
    assert usage is not None
    assert (usage["state"], usage["cost_usd"], usage["input_tokens"]) == ("partial", None, 7)
    assert usage["steps"][0]["tools"] == [{"name": "Bash", "target": "git status"}]


def test_steps_beyond_the_cap_are_cut_and_marked_truncated() -> None:
    parser = AgentOutputParser(REPO)
    feed(parser, *(message(f"m{i}", input_tokens=1) for i in range(MAX_STEPS + 5)))
    usage = parser.usage
    assert usage is not None
    assert len(usage["steps"]) == MAX_STEPS and usage["truncated"] is True
    assert usage["steps"][-1]["position"] == MAX_STEPS
    assert usage["input_tokens"] == MAX_STEPS + 5  # the totals still count every message


def test_tools_per_step_and_target_length_are_capped() -> None:
    parser = AgentOutputParser(REPO)
    blocks = [use("Read", f"t{i}", file_path=f"f{i}") for i in range(MAX_STEP_TOOLS + 3)]
    feed(parser, message("m1", *blocks, input_tokens=1))
    assert len(steps_of(parser)[0]["tools"]) == MAX_STEP_TOOLS
    assert (parser.usage or {})["truncated"] is True

    long_path = AgentOutputParser(REPO)
    feed(long_path, message("m1", use("Read", "t", file_path="d/" + "x" * 500), input_tokens=1))
    target = steps_of(long_path)[0]["tools"][0]["target"]
    assert len(target) == MAX_TOOL_TARGET_CHARS and (long_path.usage or {})["truncated"] is True


def test_bash_steps_record_the_real_command_and_the_file_read() -> None:
    parser = AgentOutputParser(REPO)
    feed(
        parser,
        message(
            "m1",
            use("Bash", "t1", command="cd runner && uv run pytest -q"),
            use("Bash", "t2", command="cd src && sed -n '1,40p' a.py"),
            use("Bash", "t3", command="cat /etc/hosts"),
            use("Bash", "t4", command="cat $FILE"),
            use("Bash", "t5", command="git status && cd x && ls"),
            input_tokens=1,
        ),
    )
    targets = [t["target"] for t in steps_of(parser)[0]["tools"]]
    assert targets == ["uv run", "sed src/a.py", "cat (fora do repo)", "cat", "git status"]
    assert (parser.usage or {})["truncated"] is False


def test_a_read_cut_at_a_whole_path_marks_the_usage_truncated() -> None:
    parser = AgentOutputParser(REPO)
    files = " ".join(f"src/modulo_{i:02d}.py" for i in range(30))
    feed(parser, message("m1", use("Bash", "t", command=f"cat {files}"), input_tokens=1))
    target = steps_of(parser)[0]["tools"][0]["target"]
    assert len(target) <= MAX_TOOL_TARGET_CHARS and target.endswith(")") and " (+" in target
    assert (parser.usage or {})["truncated"] is True


def test_a_failing_step_record_does_not_break_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*args: Any) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr("agentic_runner.tools.agent_output.describe_target", boom)
    parser = AgentOutputParser(REPO)
    feed(parser, message("m1", use("Bash", "t", command="ls"), input_tokens=4),
         {"type": "result", "subtype": "success", "result": "ok"})
    assert parser.output == "ok"
    usage = parser.usage
    # The totals and the step's tokens survive; only the tool that failed to be summarized is missing.
    assert usage is not None and usage["input_tokens"] == 4
    assert steps_of(parser)[0]["input_tokens"] == 4 and steps_of(parser)[0]["tools"] == []


def test_merge_usage_concatenates_steps_and_renumbers_positions() -> None:
    first = AgentOutputParser(REPO)
    feed(first, message("m1", use("Bash", "t", command="ls"), input_tokens=1), message("m2", input_tokens=1))
    second = AgentOutputParser(REPO)
    feed(second, message("m1", use("Read", "r", file_path="a.py"), input_tokens=2),
         {"type": "result", "subtype": "success", "result": "## Resposta", "usage": {"input_tokens": 2}})
    merged = merge_usage(first.usage, second.usage)
    assert merged is not None
    assert [(s["position"], s["input_tokens"]) for s in merged["steps"]] == [(1, 1), (2, 1), (3, 2)]
    assert merged["tool_signature"] == ["Bash", "Read"]
    assert (merged["output_chars"], merged["output_kind"], merged["truncated"]) == (11, "markdown", False)
    # The inputs are not mutated.
    assert [s["position"] for s in second.usage["steps"]] == [1]  # type: ignore[index]


def test_merge_usage_with_steps_on_one_side_only_and_cap() -> None:
    plain = AgentOutputParser(REPO)
    feed(plain, {**RESULT_WITH_USAGE})
    stepped = AgentOutputParser(REPO)
    feed(stepped, message("m1", input_tokens=1))
    merged = merge_usage(plain.usage, stepped.usage)
    assert merged is not None and [s["position"] for s in merged["steps"]] == [1]
    assert merge_usage(plain.usage, plain.usage) is not None
    assert "steps" not in (merge_usage(plain.usage, plain.usage) or {})

    big = AgentOutputParser(REPO)
    feed(big, *(message(f"m{i}", input_tokens=1) for i in range(MAX_STEPS)))
    capped = merge_usage(big.usage, big.usage)
    assert capped is not None and len(capped["steps"]) == MAX_STEPS and capped["truncated"] is True
    assert capped["steps"][-1]["position"] == MAX_STEPS


def test_error_metadata_capture_and_secret_redaction() -> None:
    secret_value = "my-custom-provider-token-12345"
    api_key = OPENAI_PROJECT_KEY_PREFIX + "1234567890abcdef1234567890"
    parser = AgentOutputParser(REPO)
    feed(
        parser,
        {"type": "assistant", "error": "rate_limit", "message": {"id": "m1", "content": []}},
        {
            "type": "result",
            "subtype": "error_during_execution",
            "is_error": True,
            "result": f"API call failed with key {api_key}",
            "errors": [
                {"type": "rate_limit_error", "message": f"429 Too Many Requests for {api_key}"},
                "quota exceeded",
            ],
        },
    )
    parser.feed_stderr(f"stderr token {secret_value} and {api_key}\n", secrets=[secret_value])

    assert parser.is_error is True
    assert parser.error_subtype == "rate_limit"
    assert parser.error_text is not None
    assert api_key not in parser.error_text
    assert "***" in parser.error_text
    joined_details = "\n".join(parser.error_details)
    assert "rate_limit_error" in joined_details
    assert "quota exceeded" in joined_details
    assert api_key not in joined_details
    assert secret_value not in parser.stderr_text
    assert api_key not in parser.stderr_text
    assert "***" in parser.stderr_text


def test_error_event_and_success_clears_error_subtype() -> None:
    err_parser = AgentOutputParser(REPO)
    feed(
        err_parser,
        {
            "type": "error",
            "error": {"type": "overloaded_error", "message": "Overloaded"},
        },
    )
    assert err_parser.is_error is True
    assert err_parser.error_subtype == "overloaded_error"
    assert err_parser.error_details == ["overloaded_error | Overloaded"]

    ok_parser = AgentOutputParser(REPO)
    feed(
        ok_parser,
        {"type": "assistant", "error": "rate_limit", "message": {"id": "m1", "content": []}},
        {"type": "result", "subtype": "success", "is_error": False, "result": "all good"},
    )
    assert ok_parser.is_error is False
    assert ok_parser.error_subtype is None
    assert ok_parser.error_details == []

    str_err_parser = AgentOutputParser(REPO)
    feed(str_err_parser, {"type": "error", "error": "overloaded_error"})
    assert str_err_parser.is_error is True
    assert str_err_parser.error_subtype == "overloaded_error"
    assert str_err_parser.error_details == ["overloaded_error"]


def test_stderr_buffer_is_bounded_and_keeps_latest_lines() -> None:
    parser = AgentOutputParser(REPO)
    parser.feed_stderr("A" * 10_000)
    parser.feed_stderr("B" * 10_000)
    assert len(parser.stderr_text) == 16_000
    assert parser.stderr_text.endswith("B" * 10_000)
    assert parser.stderr_text.startswith("A" * 6_000)


def test_stderr_buffer_redacts_secret_split_across_chunks() -> None:
    parser = AgentOutputParser(REPO)
    custom = "my-custom-split-secret-xyz"
    parser.feed_stderr(f"API failed with {FAKE_ANTHROPIC_KEY_PREFIX}")
    parser.feed_stderr(f"{FAKE_ANTHROPIC_KEY_SUFFIX}\n")
    parser.feed_stderr(f"and {FAKE_ANTHROPIC_KEY[:-10]}", secrets=[custom])
    parser.feed_stderr(f"{FAKE_ANTHROPIC_KEY[-10:]} plus my-custom-split-")
    parser.feed_stderr("secret-xyz\n")

    assert FAKE_ANTHROPIC_KEY not in parser.stderr_text
    assert FAKE_ANTHROPIC_KEY_SUFFIX not in parser.stderr_text
    assert "1234567890\n" not in parser.stderr_text
    assert custom not in parser.stderr_text
    assert "secret-xyz" not in parser.stderr_text
    assert parser.stderr_text.count("***") == 3


@pytest.mark.parametrize(
    ("first_chunk", "max_chars", "secrets", "forbidden"),
    [
        (
            f"{FAKE_ANTHROPIC_KEY} done\n",
            55,
            (),
            (FAKE_ANTHROPIC_KEY_PREFIX, FAKE_ANTHROPIC_KEY_SUFFIX, "03-1234567890"),
        ),
        (
            "my-super-custom-secret-token-xyz done\n",
            55,
            ("my-super-custom-secret-token-xyz",),
            ("my-super-custom-secret-token-xyz", "super-custom-secret-token-xyz"),
        ),
        (
            f"Authorization: Bearer {FAKE_JWT}\n",
            60,
            (),
            (FAKE_JWT_HEADER, "payload.sig"),
        ),
        (
            f"https://{FAKE_URL_CREDENTIALS}@host/v1?key=k123456\n",
            55,
            (),
            (FAKE_URL_CREDENTIALS, FAKE_URL_PASSWORD, "k123456"),
        ),
    ],
)
def test_stderr_buffer_redacts_before_rolling_eviction(
    first_chunk: str,
    max_chars: int,
    secrets: tuple[str, ...],
    forbidden: tuple[str, ...],
) -> None:
    buf = StderrBuffer(max_chars=max_chars)
    buf.feed(first_chunk, secrets=secrets)
    buf.feed("X" * 20)

    result = buf.text
    assert len(result) <= max_chars
    assert result.endswith("X" * 20)
    assert "***" in result
    for leaked in forbidden:
        assert leaked not in result


@pytest.mark.parametrize(
    ("first_chunk", "long_chunk", "max_chars", "secrets", "forbidden"),
    [
        (
            f"prefix {FAKE_ANTHROPIC_KEY_PREFIX}",
            f"{FAKE_ANTHROPIC_KEY_SUFFIX} " + "Z" * 13,
            40,
            (),
            (FAKE_ANTHROPIC_KEY_PREFIX, FAKE_ANTHROPIC_KEY_SUFFIX),
        ),
        (
            "token my-custom-",
            "long-split-secret-value " + "Z" * 16,
            40,
            ("my-custom-long-split-secret-value",),
            ("my-custom-long-split-secret-value", "long-split-secret-value"),
        ),
    ],
)
def test_stderr_buffer_redacts_split_secret_before_long_chunk_truncation(
    first_chunk: str,
    long_chunk: str,
    max_chars: int,
    secrets: tuple[str, ...],
    forbidden: tuple[str, ...],
) -> None:
    buf = StderrBuffer(max_chars=max_chars)
    buf.feed(first_chunk, secrets=secrets)
    buf.feed(long_chunk)

    result = buf.text
    assert len(result) <= max_chars
    assert result.endswith("Z" * 13)
    assert "***" in result
    for leaked in forbidden:
        assert leaked not in result


def test_stderr_buffer_redacts_secret_registered_after_feed_before_eviction() -> None:
    buf = StderrBuffer(max_chars=100)
    secret = "registered-later-secret-token"
    buf.feed(f"error with {secret}\n")
    buf.set_secrets([secret])

    assert secret not in buf.text
    assert "***" in buf.text


def test_stderr_buffer_redaction_cost_is_amortized_for_verbose_stderr(monkeypatch: pytest.MonkeyPatch) -> None:
    # R12: past `max_chars`, re-redacting the whole buffer on every line costs O(lines * max_chars).
    redacted_chars = 0
    original = agent_output.redact_text

    def counting_redact(text: str, secrets: Any = ()) -> str:
        nonlocal redacted_chars
        redacted_chars += len(text)
        return original(text, secrets)

    monkeypatch.setattr(agent_output, "redact_text", counting_redact)
    secret = "verbose-cli-secret-token-123"
    buf = StderrBuffer()
    lines = [f"line {i:06d} talking to provider with {secret} ok\n" for i in range(20_000)]
    fed_chars = sum(len(line) for line in lines)
    for line in lines:
        buf.feed(line, secrets=[secret])

    assert redacted_chars <= 3 * fed_chars
    result = buf.text
    assert len(result) <= 16_000
    assert result.endswith("line 019999 talking to provider with *** ok\n")
    assert secret not in result


@pytest.mark.parametrize("filler", [1, 7, 23, 60])
def test_stderr_buffer_compaction_never_leaks_secret_at_eviction_boundary(filler: int) -> None:
    max_chars = 50
    secret = "boundary-secret-value-xyz"
    buf = StderrBuffer(max_chars=max_chars)
    buf.set_secrets([secret])
    for _ in range(40):
        buf.feed("-" * filler)
        buf.feed(f"k={secret}\n")
        result = buf.text
        assert len(result) <= max_chars
        assert secret not in result
        for size in range(6, len(secret)):
            assert secret[:size] not in result
            assert secret[-size:] not in result


def test_nested_error_objects_are_flattened_with_depth_limit() -> None:
    parser = AgentOutputParser(REPO)
    feed(
        parser,
        {
            "type": "error",
            "error": {"status": "ERROR", "error": {"code": 429, "message": "Quota exceeded"}},
        },
        {
            "type": "error",
            "error": {"error": {"code": 503, "message": "Too many"}},
        },
    )
    assert parser.error_details == [
        "ERROR | code=429 | Quota exceeded",
        "code=503 | Too many",
    ]

    deep = AgentOutputParser(REPO)
    feed(
        deep,
        {
            "type": "error",
            "error": {"error": {"error": {"error": {"code": 503, "message": "deep"}}}},
        },
    )
    assert deep.error_details
    assert "503" in deep.error_details[0]


def test_explicit_secrets_redacted_in_stream_json_error_metadata() -> None:
    custom_secret = "my-custom-anthropic-auth-token-xyz"
    parser = AgentOutputParser(REPO)
    parser.set_secrets([custom_secret])
    feed(
        parser,
        {"type": "assistant", "error": f"rate_limit ({custom_secret})", "message": {"id": "m1", "content": []}},
        {
            "type": "result",
            "subtype": "error_during_execution",
            "is_error": True,
            "result": f"failed with {custom_secret}",
            "errors": [{"type": "rate_limit_error", "message": f"429 token={custom_secret}"}],
        },
    )
    assert parser.error_text is not None
    assert custom_secret not in parser.error_text
    assert "***" in parser.error_text
    assert parser.error_subtype is not None
    assert custom_secret not in parser.error_subtype
    assert all(custom_secret not in item for item in parser.error_details)

    feed_secret = "my-second-custom-token-abc"
    parser2 = AgentOutputParser(REPO)
    parser2.feed(
        json.dumps({"type": "error", "error": {"type": "overloaded_error", "message": f"bad {feed_secret}"}}),
        secrets=[feed_secret],
    )
    assert parser2.error_text is not None
    assert feed_secret not in parser2.error_text
    assert all(feed_secret not in item for item in parser2.error_details)


# ---------- the folder between commands (ADR D2) ----------


def bash(message_id: str, block_id: str, command: str, parent: str | None | object = None, **tool_input: Any) -> dict[str, Any]:
    event = message(message_id, use("Bash", block_id, command=command, **tool_input), input_tokens=1)
    if parent is not ABSENT:
        event["parent_tool_use_id"] = parent
    return event


def done(block_id: str, is_error: bool | None = None, parent: str | None | object = None) -> dict[str, Any]:
    block: dict[str, Any] = {"type": "tool_result", "tool_use_id": block_id, "content": "x"}
    if is_error is not None:
        block["is_error"] = is_error
    event: dict[str, Any] = {"type": "user", "message": {"role": "user", "content": [block]}}
    if parent is not ABSENT:
        event["parent_tool_use_id"] = parent
    return event


ABSENT = object()


def targets_of(parser: AgentOutputParser) -> list[str | None]:
    return [tool["target"] for step in steps_of(parser) for tool in step["tools"]]


def test_a_cd_in_one_call_moves_the_paths_of_the_next_calls() -> None:
    parser = AgentOutputParser(REPO)
    feed(
        parser,
        bash("m1", "t1", "cd backend"), done("t1"),
        bash("m2", "t2", "cat a.py"), done("t2"),
        bash("m3", "t3", "cd ../docs && cat b.md"), done("t3"),
        bash("m4", "t4", "cat c.md"), done("t4"),
    )
    assert targets_of(parser) == ["cd", "cat backend/a.py", "cat docs/b.md", "cat docs/c.md"]


def test_the_stream_of_a_real_run_is_followed_call_by_call() -> None:
    parser = AgentOutputParser(REPO)
    stream = (Path(__file__).parent / "fixtures" / "claude_cwd_stream.jsonl").read_text().splitlines()
    feed(parser, *stream)
    assert targets_of(parser) == [
        "cd",
        "cat backend/a.py",
        "cd",  # `cd missing` came back as an error
        "head backend/b.py",
        "cd",
        "cat c.py",  # `cd /etc` left the repository: Claude Code resets the shell to its root
        "cd",
        "cat",  # `cd $HOME/x` is unknown
        "cd",
        "cat docs/e.md",  # a static absolute `cd` makes it known again
    ]
    assert parser.output == "ok"


def test_a_cd_without_its_result_or_with_an_error_does_not_move_the_next_calls() -> None:
    failed = AgentOutputParser(REPO)
    feed(failed, bash("m1", "t1", "cd backend"), done("t1", is_error=True), bash("m2", "t2", "cat a.py"))
    assert targets_of(failed) == ["cd", "cat a.py"]
    explicit_ok = AgentOutputParser(REPO)
    feed(explicit_ok, bash("m1", "t1", "cd backend"), done("t1", is_error=False), bash("m2", "t2", "cat a.py"))
    assert targets_of(explicit_ok) == ["cd", "cat backend/a.py"]


def test_a_failed_cd_after_a_good_one_keeps_the_folder_the_shell_is_in() -> None:
    parser = AgentOutputParser(REPO)
    feed(
        parser,
        bash("m1", "t1", "cd backend"), done("t1"),
        bash("m2", "t2", "cd nope"), done("t2", is_error=True),
        bash("m3", "t3", "cat a.py"),
    )
    assert targets_of(parser)[-1] == "cat backend/a.py"


def test_a_cd_out_of_the_repository_goes_back_to_the_root_for_the_next_calls() -> None:
    parser = AgentOutputParser(REPO)
    feed(parser, bash("m1", "t1", "cd backend"), done("t1"), bash("m2", "t2", "cd /tmp"), done("t2"), bash("m3", "t3", "cat a.py"))
    assert targets_of(parser)[-1] == "cat a.py"


def test_a_dynamic_cd_leaves_the_folder_unknown_until_the_next_static_absolute_cd() -> None:
    parser = AgentOutputParser(REPO)
    feed(
        parser,
        bash("m1", "t1", 'cd "$(git rev-parse --show-toplevel)/x"'), done("t1"),
        bash("m2", "t2", "cat a.py"), done("t2"),
        bash("m3", "t3", "cd backend"), done("t3"),
        bash("m4", "t4", "cat b.py /etc/hosts"), done("t4"),
        bash("m5", "t5", "cat /work/repo/c.py"), done("t5"),
        bash("m6", "t6", "cd /work/repo/docs"), done("t6"),
        bash("m7", "t7", "cat d.md"),
    )
    assert targets_of(parser) == ["cd", "cat", "cd", "cat", "cat c.py", "cd", "cat docs/d.md"]


def test_subagent_commands_start_at_the_root_and_do_not_move_the_main_folder() -> None:
    parser = AgentOutputParser(REPO)
    feed(
        parser,
        bash("m1", "t1", "cd backend"), done("t1"),
        bash("s1", "u1", "cat a.py", parent="toolu_agent"),
        bash("s2", "u2", "cd docs", parent="toolu_agent"), done("u2", parent="toolu_agent"),
        bash("s3", "u3", "cat b.md", parent="toolu_agent"),
        bash("m2", "t2", "cat c.py"),
    )
    assert targets_of(parser) == ["cd", "cat a.py", "cd", "cat b.md", "cat backend/c.py"]


def test_events_without_the_parent_field_keep_every_command_at_the_root() -> None:
    parser = AgentOutputParser(REPO)
    feed(parser, bash("m1", "t1", "cd backend", parent=ABSENT), done("t1", parent=ABSENT), bash("m2", "t2", "cat a.py", parent=ABSENT))
    assert targets_of(parser) == ["cd", "cat a.py"]


def test_parallel_calls_after_a_cd_start_from_an_unknown_folder() -> None:
    parser = AgentOutputParser(REPO)
    feed(
        parser,
        message("m1", use("Bash", "t1", command="cd backend"), use("Bash", "t2", command="cat a.py"), input_tokens=1)
        | {"parent_tool_use_id": None},
        done("t1"), done("t2"),
        bash("m2", "t3", "cat b.py"),
    )
    assert targets_of(parser) == ["cd", "cat", "cat backend/b.py"]


def test_a_cd_that_runs_in_the_background_leaves_the_folder_unknown() -> None:
    parser = AgentOutputParser(REPO)
    feed(parser, bash("m1", "t1", "cd backend && sleep 1", run_in_background=True), done("t1"), bash("m2", "t2", "cat a.py"))
    assert targets_of(parser) == ["sleep", "cat"]


def test_a_command_that_does_not_move_the_folder_leaves_no_pending_change() -> None:
    parser = AgentOutputParser(REPO)
    feed(parser, bash("m1", "t1", "ls"), bash("m2", "t2", "cat a.py"))
    assert targets_of(parser) == ["ls", "cat a.py"]


def test_the_folder_is_followed_for_calls_beyond_the_tool_cap_of_a_message() -> None:
    parser = AgentOutputParser(REPO)
    blocks = [use("Bash", f"t{i}", command="ls") for i in range(MAX_STEP_TOOLS)] + [use("Bash", "tcd", command="cd backend")]
    feed(parser, message("m1", *blocks, input_tokens=1) | {"parent_tool_use_id": None}, done("tcd"), bash("m2", "t9", "cat a.py"))
    assert targets_of(parser)[-1] == "cat backend/a.py"


def test_without_a_repository_nothing_is_followed() -> None:
    parser = AgentOutputParser()
    feed(parser, bash("m1", "t1", "cd backend"), done("t1"), bash("m2", "t2", "cat a.py"))
    assert targets_of(parser) == ["cd", "cat"]


def test_a_failure_following_the_folder_does_not_stop_the_run_and_hides_only_later_paths(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def boom(*_args: Any) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr("agentic_runner.tools.agent_output.folder_after", boom)
    parser = AgentOutputParser(REPO)
    feed(
        parser,
        bash("m1", "t1", "cd backend"), done("t1"),
        bash("m2", "t2", "cat a.py"), done("t2"),
        {"type": "result", "subtype": "success", "result": "ok"},
    )
    assert targets_of(parser) == ["cd", "cat"]  # this command's own summary is intact; the next one lost the folder
    assert parser.output == "ok"


def test_a_failure_applying_the_result_does_not_stop_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    parser = AgentOutputParser(REPO)
    feed(parser, bash("m1", "t1", "cd backend"))

    class Exploding(dict[str, Any]):
        def pop(self, *_args: Any) -> None:
            raise RuntimeError("boom")

    parser._pending_cwd = Exploding(t1=Path("backend"))
    feed(parser, done("t1"), bash("m2", "t2", "cat a.py"), {"type": "result", "subtype": "success", "result": "ok"})
    assert targets_of(parser) == ["cd", "cat"] and parser.output == "ok"


@pytest.mark.parametrize(
    "event",
    [
        {"type": "user"},
        {"type": "user", "message": None},
        {"type": "user", "message": {"content": "um texto"}},
        {"type": "user", "message": {"content": [None, "x", {"type": "text"}, {"type": "tool_result"}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": ["x"]}]}},
    ],
)
def test_malformed_user_events_are_ignored(event: dict[str, Any]) -> None:
    parser = AgentOutputParser(REPO)
    assert feed(parser, event) == [None]
    feed(parser, bash("m1", "t1", "cat a.py"))
    assert targets_of(parser) == ["cat a.py"]


# ---------- the origin of a step: main agent or subagent (ADR D3, D10) ----------


def origins_of(parser: AgentOutputParser) -> list[str | None]:
    return [step["origin"] for step in steps_of(parser)]


def made_by(parent: Any, event: dict[str, Any]) -> dict[str, Any]:
    return event | {"parent_tool_use_id": parent}


def test_a_null_parent_is_the_main_agent_and_a_tool_use_id_is_a_subagent() -> None:
    parser = AgentOutputParser(REPO)
    feed(
        parser,
        made_by(None, message("m1", use("Task", "task1", prompt="x"), input_tokens=1)),
        made_by("task1", message("m2", use("Read", "t2", file_path="a.py"), input_tokens=2)),
        made_by(None, message("m3", text("done"), input_tokens=3)),
    )
    assert origins_of(parser) == ["main", "subagent", "main"]


def test_interleaved_parallel_subagents_each_keep_their_own_origin() -> None:
    parser = AgentOutputParser(REPO)
    feed(
        parser,
        made_by(None, message("m1", use("Task", "taskA", prompt="a"), use("Task", "taskB", prompt="b"), input_tokens=1)),
        made_by("taskA", message("a1", use("Read", "ta1", file_path="a.py"), input_tokens=1)),
        made_by("taskB", message("b1", use("Read", "tb1", file_path="b.py"), input_tokens=1)),
        made_by("taskA", message("a2", text("A"), input_tokens=1)),
        made_by("taskB", message("b2", text("B"), input_tokens=1)),
        made_by(None, message("m2", text("all done"), input_tokens=1)),
    )
    assert origins_of(parser) == ["main", "subagent", "subagent", "subagent", "subagent", "main"]


def test_the_events_of_one_message_keep_a_single_origin() -> None:
    parser = AgentOutputParser(REPO)
    feed(
        parser,
        made_by("task1", message("m1", text("hello"), input_tokens=1)),
        made_by("task1", message("m1", use("Read", "t1", file_path="a.py"), input_tokens=1)),
    )
    assert origins_of(parser) == ["subagent"]


@pytest.mark.parametrize("parent", [ABSENT, "", "   ", 7, True, ["task1"], {"id": "task1"}])
def test_a_missing_or_invalid_parent_leaves_the_origin_unknown(parent: Any) -> None:
    parser = AgentOutputParser(REPO)
    event = message("m1", text("hello"), input_tokens=1)
    feed(parser, event if parent is ABSENT else made_by(parent, event))
    assert origins_of(parser) == [None]


def test_a_later_event_can_tell_the_origin_the_first_one_did_not() -> None:
    parser = AgentOutputParser(REPO)
    feed(
        parser,
        message("m1", text("hello"), input_tokens=1),
        made_by("task1", message("m1", use("Read", "t1", file_path="a.py"), input_tokens=1)),
    )
    assert origins_of(parser) == ["subagent"]


def test_the_origin_survives_the_complete_usage_and_the_merge_of_two_runs() -> None:
    first, second = AgentOutputParser(REPO), AgentOutputParser(REPO)
    result = {"type": "result", "subtype": "success", "result": "ok", "usage": {"input_tokens": 1}}
    feed(first, made_by(None, message("m1", text("a"), input_tokens=1)), made_by("t", message("m2", text("b"), input_tokens=1)), result)
    feed(second, message("m3", text("c"), input_tokens=1), made_by(None, message("m4", text("d"), input_tokens=1)), result)
    merged = merge_usage(first.usage, second.usage)
    assert merged is not None
    assert [(step["position"], step["origin"]) for step in merged["steps"]] == [(1, "main"), (2, "subagent"), (3, None), (4, "main")]


def test_a_failure_reading_the_origin_keeps_the_step_and_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(_event: dict[str, Any]) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr("agentic_runner.tools.agent_output._step_origin", boom)
    parser = AgentOutputParser(REPO)
    feed(
        parser,
        made_by("task1", message("m1", use("Read", "t1", file_path="a.py"), input_tokens=5)),
        {"type": "result", "subtype": "success", "result": "ok"},
    )
    assert origins_of(parser) == [None]
    assert steps_of(parser)[0]["input_tokens"] == 5
    assert parser.output == "ok"
