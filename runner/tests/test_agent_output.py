import json
from pathlib import Path
from typing import Any

from agentic_runner.tools.agent_output import AgentOutputParser, format_denials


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
