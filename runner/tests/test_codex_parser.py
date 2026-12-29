"""Unit tests for `CodexOutputParser` over versioned `codex exec --json` fixtures (epic 0a700664, D1)."""

import json
from pathlib import Path
from typing import Any

from agentic_runner.harnesses.codex import CodexOutputParser
from agentic_runner.tools.agent_output import MAX_STEP_TOOLS

FIXTURES = Path(__file__).parent / "fixtures" / "codex"
REPO = Path("/work/repo")
THREAD = "0199a213-81c0-7800-8aa1-bbab2a035a53"


def run_fixture(name: str, *, model: str | None = "gpt-5.4") -> tuple[CodexOutputParser, list[str | None]]:
    parser = CodexOutputParser(REPO, model=model)
    shown = [parser.feed(line) for line in (FIXTURES / name).read_text().splitlines(keepends=True)]
    return parser, shown


def event(**fields: Any) -> str:
    return json.dumps(fields) + "\n"


def test_success_reports_session_answer_usage_and_reasoning_in_the_live_log() -> None:
    parser, shown = run_fixture("success.jsonl")

    assert parser.session_id == THREAD
    assert (parser.has_result, parser.is_error, parser.error_text) == (True, False, None)
    assert parser.output == "Olá! Tudo pronto."
    assert shown == [None, None, "💭 Planning the answer\n", "Olá! Tudo pronto.\n", None]

    usage = parser.usage
    assert usage is not None
    assert usage["state"] == "complete"
    # input 1200 includes 800 cached: the platform prices them apart (D21).
    assert (usage["input_tokens"], usage["cache_read_tokens"], usage["cache_write_tokens"]) == (400, 800, 0)
    assert (usage["output_tokens"], usage["reasoning_tokens"]) == (150, 64)
    assert usage["cost_usd"] is None
    assert usage["num_turns"] == 1
    assert isinstance(usage["duration_ms"], int) and usage["duration_ms"] >= 0
    assert usage["models"][0]["model"] == "gpt-5.4"
    assert usage["models"][0]["cost_usd"] is None


def test_tools_become_live_log_lines_steps_and_tool_targets() -> None:
    parser, shown = run_fixture("tools.jsonl")

    # the shell wrapper is gone and the started/completed pair of one item counts as one tool call
    assert [s for s in shown if s is not None] == [
        "💭 Inspecting the repository\n",
        "⚙ Bash: cat src/app.py\n",
        "Vou editar o arquivo.\n",
        "⚙ Edit: src/app.py\n",
        "⚙ mcp__agentic-dev__get_card\n",
        "⚙ WebSearch: python shlex split\n",
        "Feito: app.py atualizado.\n",
    ]
    assert parser.output == "Feito: app.py atualizado."
    usage = parser.usage
    assert usage is not None
    assert [[(t["name"], t["target"]) for t in step["tools"]] for step in usage["steps"]] == [
        [("Bash", "cat src/app.py")],
        [("Edit", "src/app.py"), ("mcp__agentic-dev__get_card", None), ("WebSearch", None)],
        [],
    ]
    assert [step["text_chars"] for step in usage["steps"]] == [0, len("Vou editar o arquivo."), len("Feito: app.py atualizado.")]
    assert usage["tool_signature"]
    assert (usage["input_tokens"], usage["cache_read_tokens"]) == (1000, 4000)


def test_failure_reports_error_text_and_no_usage() -> None:
    parser, _ = run_fixture("failure.jsonl")

    assert parser.is_error is True
    assert parser.has_result is False
    assert parser.error_text == "stream disconnected before completion"
    assert parser.output == "stream disconnected before completion"
    assert parser.usage is None
    assert parser.session_id == THREAD


def test_a_transient_error_followed_by_a_completed_turn_is_not_a_failure() -> None:
    parser = CodexOutputParser(REPO)
    parser.feed(event(type="error", message="Reconnecting... 1/5"))
    assert parser.is_error is True
    parser.feed(event(type="item.completed", item={"id": "i", "type": "agent_message", "text": "ok"}))
    parser.feed(event(type="turn.completed", usage={"input_tokens": 1, "output_tokens": 1}))

    assert (parser.is_error, parser.error_text, parser.error_details, parser.output) == (False, None, [], "ok")


def test_resume_keeps_the_thread_and_reports_the_new_turn() -> None:
    parser, _ = run_fixture("resume.jsonl")

    assert parser.session_id == THREAD
    assert parser.output == "Continuando de onde paramos."
    assert parser.usage is not None and parser.usage["input_tokens"] == 300


def test_unknown_events_and_items_are_ignored() -> None:
    parser = CodexOutputParser(REPO)
    lines = [
        event(type="thread.started", thread_id="t1"),
        event(type="brand.new.event", x=1),
        event(type="item.completed", item={"id": "a", "type": "hologram", "text": "?"}),
        event(type="item.started", item="not-a-dict"),
        event(type="item.completed", item={"id": "b", "type": "agent_message", "text": {"nested": True}}),
        event(type="item.completed", item={"id": "c", "type": "agent_message", "text": "final"}),
        event(type="turn.completed", usage="garbage"),
    ]
    shown = [parser.feed(line) for line in lines]

    assert shown[:5] == [None] * 5
    assert (parser.is_error, parser.output, parser.has_result) == (False, "final", True)
    assert parser.usage is not None and parser.usage["input_tokens"] == 0


def test_the_output_that_is_not_jsonl_is_a_clear_error() -> None:
    parser = CodexOutputParser(REPO)
    assert parser.feed("Error: unexpected argument '--json' found\n") == "Error: unexpected argument '--json' found\n"

    assert parser.is_error is True
    assert parser.error_text is not None
    assert parser.error_text.startswith("Saída inesperada do Codex")
    assert "unexpected argument '--json'" in parser.error_text
    assert parser.output == "Error: unexpected argument '--json' found"


def test_a_banner_before_the_first_event_is_not_an_error() -> None:
    parser = CodexOutputParser(REPO)
    parser.feed("Reading prompt from stdin...\n")
    assert parser.is_error is True  # until an event proves the stream is JSONL
    parser.feed(event(type="thread.started", thread_id="t1"))

    assert (parser.is_error, parser.error_text, parser.session_id) == (False, None, "t1")


def test_secrets_are_redacted_from_errors_and_stderr() -> None:
    parser = CodexOutputParser(REPO)
    parser.feed(event(type="turn.failed", error={"message": "bad key sk-secret-123"}), ["sk-secret-123"])
    parser.feed_stderr("token sk-secret-123 rejected\n", ["sk-secret-123"])

    assert parser.error_text is not None and "sk-secret-123" not in parser.error_text
    assert "sk-secret-123" not in parser.stderr_text


def test_tools_per_step_are_capped() -> None:
    parser = CodexOutputParser(REPO)
    for i in range(MAX_STEP_TOOLS + 5):
        parser.feed(event(type="item.completed", item={"id": f"t{i}", "type": "web_search", "query": "q"}))
    parser.feed(event(type="turn.completed", usage={}))

    usage = parser.usage
    assert usage is not None
    assert len(usage["steps"][0]["tools"]) == MAX_STEP_TOOLS
    assert usage["truncated"] is True
