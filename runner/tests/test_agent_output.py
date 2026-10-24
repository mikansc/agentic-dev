import json
from typing import Any

from agentic_runner.tools.agent_output import AgentOutputParser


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
