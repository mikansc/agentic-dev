import json
from pathlib import Path
from typing import Any

from agentic_runner.tools.agent_output import AgentOutputParser, format_denials, merge_usage
from agentic_runner.tools.command_policy import requires_write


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


def test_result_usage_is_complete_and_normalized() -> None:
    parser = AgentOutputParser()
    feed(parser, assistant("m1", input_tokens=5, output_tokens=5), RESULT_WITH_USAGE)
    assert parser.usage == {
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
    assert parser.usage == {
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
