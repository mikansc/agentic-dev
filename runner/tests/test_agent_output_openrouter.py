"""A stream whose assistant messages report every token counter as 0 (OpenRouter, AD-404, ADR D7).

The fixture is synthetic: it keeps the shape of a Claude Code `stream-json` run (events, ids, `usage`,
`parent_tool_use_id`) with no prompt, answer or tool content. The parser must keep the per-step zeros as they came
(the "não informado pelo provedor" mark is derived from them on read, ADR D6) and take the run's totals from `result`.
"""

import json
from pathlib import Path
from typing import Any

from agentic_runner.tools.agent_output import AgentOutputParser

FIXTURE = Path(__file__).parent / "fixtures" / "openrouter_stream.jsonl"
TOKEN_KEYS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")


def _lines() -> list[str]:
    return FIXTURE.read_text().splitlines()


def _parse(lines: list[str]) -> AgentOutputParser:
    parser = AgentOutputParser()
    for line in lines:
        parser.feed(line + "\n")
    return parser


def _steps(parser: AgentOutputParser) -> list[dict[str, Any]]:
    usage = parser.usage
    assert usage is not None
    steps: list[dict[str, Any]] = usage["steps"]
    return steps


def test_every_step_keeps_its_four_counters_at_zero() -> None:
    steps = _steps(_parse(_lines()))
    assert len(steps) == 4
    for step in steps:
        assert {key: step[key] for key in TOKEN_KEYS} == dict.fromkeys(TOKEN_KEYS, 0)


def test_the_origin_of_each_zeroed_step_is_still_read() -> None:
    steps = _steps(_parse(_lines()))
    assert [step["origin"] for step in steps] == ["main", "main", "subagent", "main"]
    assert [[tool["name"] for tool in step["tools"]] for step in steps] == [["Read"], ["Task"], ["Read"], []]


def test_the_totals_come_from_the_result_not_from_the_zeroed_steps() -> None:
    usage = _parse(_lines()).usage
    assert usage is not None
    assert usage["state"] == "complete"
    assert {key: usage[key] for key in TOKEN_KEYS} == {
        "input_tokens": 1500,
        "output_tokens": 300,
        "cache_read_tokens": 800,
        "cache_write_tokens": 200,
    }
    assert usage["cost_usd"] == 0.0123
    assert usage["models"][0]["input_tokens"] == 1500


def test_a_run_cut_before_the_result_reports_partial_zeros_and_keeps_the_steps() -> None:
    without_result = [line for line in _lines() if json.loads(line)["type"] != "result"]
    usage = _parse(without_result).usage
    assert usage is not None
    assert usage["state"] == "partial"
    assert {key: usage[key] for key in TOKEN_KEYS} == dict.fromkeys(TOKEN_KEYS, 0)
    assert len(usage["steps"]) == 4


def test_a_later_event_of_a_zeroed_message_that_carries_tokens_replaces_the_zeros() -> None:
    # Guards the reading D7 would fix: when the provider does send the counters in the normal stream, they are kept.
    lines = _lines()
    first = json.loads(lines[1])
    assert first["message"]["id"] == "msg_or_1"
    later = json.loads(lines[1])
    later["message"]["usage"] = {
        "input_tokens": 12,
        "output_tokens": 7,
        "cache_read_input_tokens": 3,
        "cache_creation_input_tokens": 1,
    }
    parser = _parse([lines[0], lines[1], json.dumps(later)])
    step = _steps(parser)[0]
    assert {key: step[key] for key in TOKEN_KEYS} == {
        "input_tokens": 12,
        "output_tokens": 7,
        "cache_read_tokens": 3,
        "cache_write_tokens": 1,
    }


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [text for item in value.values() for text in _strings(item)]
    if isinstance(value, list):
        return [text for item in value for text in _strings(item)]
    return []


def test_the_fixture_holds_no_raw_content() -> None:
    # Every free text a real stream would carry (assistant text, tool input, tool result, final result) is a
    # placeholder; any prompt, answer or tool output pasted into the fixture adds a string here and fails.
    found: set[str] = set()
    for line in _lines():
        event = json.loads(line)
        found.update(_strings(event.get("result")))
        content = (event.get("message") or {}).get("content") or []
        if isinstance(content, str):
            found.add(content)
            continue
        for block in content:
            for field in ("text", "input", "content"):
                found.update(_strings(block.get(field)))
    assert found == {"a.py", "b.py", "x", "ok", "done"}
