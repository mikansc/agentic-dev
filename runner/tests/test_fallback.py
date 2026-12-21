"""Tests for the conservative two-phase fallback failure classifier (RF-11, RF-12, D3)."""

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from agentic_runner.fallback import MAX_SUMMARY_CHARS, classify_failure, classify_failure_text
from agentic_runner.harnesses.agy import AgyOutputParser
from agentic_runner.tools.agent_output import AgentOutputParser

FIXTURE_PATH = Path(__file__).resolve().parents[2] / "contracts" / "fallback-cases.json"
SHARED_CASES: list[dict[str, Any]] = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", SHARED_CASES, ids=[c["id"] for c in SHARED_CASES])
def test_shared_fallback_cases(case: dict[str, Any]) -> None:
    trigger = classify_failure_text(
        error_subtype=case.get("error_subtype"),
        error_details=case.get("error_details", ()),
        error_text=case.get("error_text"),
        stderr_text=case.get("stderr_text"),
        output_text=case.get("output_text"),
        cancelled=bool(case.get("cancelled", False)),
        permission_denied=bool(case.get("permission_denied", False)),
        verdict_error=bool(case.get("verdict_error", False)),
        connection_lost=bool(case.get("connection_lost", False)),
        environment_error=bool(case.get("environment_error", False)),
        format_error=bool(case.get("format_error", False)),
    )
    expected = case["expected"]
    if expected is None:
        assert trigger is None
    else:
        assert trigger is not None
        assert trigger.reason_code == expected
        assert trigger.summary_pt_br
        assert len(trigger.summary_pt_br) <= MAX_SUMMARY_CHARS


@pytest.mark.parametrize(
    ("events", "stderr_line", "expected"),
    [
        (
            [{"type": "result", "subtype": "error_during_execution", "is_error": True, "errors": ["rate_limit_error: 429"]}],
            "",
            "quota_or_rate_limit",
        ),
        (
            [{"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "model_not_found"}],
            "",
            "model_unavailable_or_no_access",
        ),
        (
            [{"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "Invalid API key"}],
            "",
            "auth_invalid_or_expired",
        ),
        (
            [{"type": "error", "error": {"type": "overloaded_error", "message": "API overloaded"}}],
            "",
            "provider_or_model_unavailable",
        ),
        (
            [{"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "exit 1"}],
            "Error: HTTP 503 Service Unavailable\n",
            "provider_or_model_unavailable",
        ),
        (
            [
                {
                    "type": "result",
                    "subtype": "error_during_execution",
                    "is_error": True,
                    "result": "HTTP 429",
                    "permission_denials": [{"tool_name": "Write", "tool_input": {"file_path": "a.py"}}],
                }
            ],
            "",
            None,
        ),
        (
            [{"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "prompt is too long"}],
            "",
            None,
        ),
    ],
)
def test_claude_parser_classification(events: list[dict[str, Any]], stderr_line: str, expected: str | None) -> None:
    parser = AgentOutputParser()
    for event in events:
        parser.feed(json.dumps(event))
    if stderr_line:
        parser.feed_stderr(stderr_line)

    trigger = classify_failure(parser=parser, error_message="Agent 'Dev' exited with code 1")
    if expected is None:
        assert trigger is None
    else:
        assert trigger is not None
        assert trigger.reason_code == expected


@pytest.mark.parametrize(
    ("events", "stderr_line", "expected"),
    [
        (
            [
                {
                    "event": "result",
                    "result": {"status": "ERROR", "error_code": "RESOURCE_EXHAUSTED", "error": "Quota exceeded"},
                }
            ],
            "",
            "quota_or_rate_limit",
        ),
        (
            [
                {
                    "event": "result",
                    "result": {"status": "ERROR", "error": {"message": "Not authorized to use this model"}},
                }
            ],
            "",
            "model_unavailable_or_no_access",
        ),
        (
            [
                {
                    "event": "result",
                    "result": {"status": "ERROR", "error": "OAuth token has expired. Login required."},
                }
            ],
            "",
            "auth_invalid_or_expired",
        ),
        (
            [
                {
                    "event": "error",
                    "error": {"code": "UNAVAILABLE", "message": "503 Service Unavailable"},
                }
            ],
            "",
            "provider_or_model_unavailable",
        ),
        (
            [{"event": "result", "result": {"status": "ERROR", "error": "unknown"}}],
            "upstream timeout waiting for model response\n",
            "provider_or_model_unavailable",
        ),
        (
            [{"event": "result", "result": {"status": "ERROR", "error": "blocked by safety filter"}}],
            "",
            None,
        ),
    ],
)
def test_agy_parser_classification(events: list[dict[str, Any]], stderr_line: str, expected: str | None) -> None:
    parser = AgyOutputParser()
    for event in events:
        parser.feed(json.dumps(event))
    if stderr_line:
        parser.feed_stderr(stderr_line)

    trigger = classify_failure(parser=parser, error_message="Agent 'Reviewer' exited with code 1")
    if expected is None:
        assert trigger is None
    else:
        assert trigger is not None
        assert trigger.reason_code == expected


_AGENT_PROSE = [
    "Revisei o PR. O teste test_client falha porque o mock retorna HTTP 429 Too Many Requests; corrigir o fixture.",
    "Implementei retorno 401 Unauthorized quando o token falta.",
    "Documentei o fallback para 503 Service Unavailable.",
    "Ajustei os testes: a API do servico ficou overloaded nos testes locais.",
]


@pytest.mark.parametrize("status", ["ERROR", "FAILED", "MAX_STEPS", None])
@pytest.mark.parametrize("prose", _AGENT_PROSE)
def test_agy_free_form_response_never_feeds_allowlist(status: str | None, prose: str) -> None:
    result: dict[str, Any] = {"response": prose}
    if status is not None:
        result["status"] = status
    parser = AgyOutputParser()
    parser.feed(json.dumps({"event": "result", "result": result}))
    assert parser.is_error is True
    assert parser.error_text is None
    assert all(prose not in item for item in parser.error_details)

    reported = f"Agent 'Reviewer' reported an error: {parser.output[:500]}"
    assert classify_failure(parser=parser, error_message=reported) is None
    assert classify_failure(parser=parser, error_message="Agent 'Reviewer' exited with code 1") is None


@pytest.mark.parametrize("prose", _AGENT_PROSE)
def test_reported_error_message_suffix_is_untrusted(prose: str) -> None:
    assert classify_failure(error_message=f"Agent 'dev' reported an error: {prose}") is None


def test_reported_error_message_keeps_cli_api_error_and_structured_agy_error() -> None:
    cli = classify_failure(error_message="Agent 'dev' reported an error: API Error: 529 overloaded_error")
    assert cli is not None
    assert cli.reason_code == "provider_or_model_unavailable"

    parser = AgyOutputParser()
    parser.feed(
        json.dumps(
            {
                "event": "result",
                "result": {"status": "ERROR", "response": "Tentei de novo.", "error": "429 Too Many Requests"},
            }
        )
    )
    assert parser.error_text == "429 Too Many Requests"
    trigger = classify_failure(parser=parser, error_message=f"Agent 'dev' reported an error: {parser.output}")
    assert trigger is not None
    assert trigger.reason_code == "quota_or_rate_limit"


def test_exception_types_and_structural_flags_are_never_eligible() -> None:
    assert classify_failure(exc=asyncio.CancelledError(), error_message="HTTP 429 Too Many Requests") is None
    assert classify_failure(exc=FileNotFoundError("claude"), error_message="HTTP 503 Service Unavailable") is None
    assert classify_failure(verdict_error=True, error_message="rate limit exceeded") is None
    assert classify_failure(connection_lost=True, error_message="overloaded_error") is None
    assert classify_failure(environment_error=True, error_message="quota exceeded") is None
    assert classify_failure(format_error=True, error_message="invalid_api_key") is None


def test_summary_redacts_secrets_and_truncates_to_300_chars() -> None:
    custom_secret = "super-secret-provider-key-999"
    api_key = "sk-ant-api03-1234567890abcdef1234567890"
    long_error = f"HTTP 429 Too Many Requests token={custom_secret} key={api_key} " + ("x" * 500)
    trigger = classify_failure(error_message=long_error, secrets=[custom_secret])
    assert trigger is not None
    assert trigger.reason_code == "quota_or_rate_limit"
    assert custom_secret not in trigger.summary_pt_br
    assert api_key not in trigger.summary_pt_br
    assert "***" in trigger.summary_pt_br
    assert len(trigger.summary_pt_br) <= MAX_SUMMARY_CHARS


def test_nested_json_error_payloads_classify_in_both_parsers() -> None:
    claude = AgentOutputParser()
    claude.feed(
        json.dumps(
            {
                "type": "error",
                "error": {"status": "ERROR", "error": {"code": 429, "message": "Quota exceeded"}},
            }
        )
    )
    trigger = classify_failure(parser=claude, error_message="Agent exited with code 1")
    assert trigger is not None
    assert trigger.reason_code == "quota_or_rate_limit"

    claude_no_sibling = AgentOutputParser()
    claude_no_sibling.feed(json.dumps({"type": "error", "error": {"error": {"code": 429, "message": "Too many"}}}))
    trigger_no_sibling = classify_failure(parser=claude_no_sibling, error_message="Agent exited with code 1")
    assert trigger_no_sibling is not None
    assert trigger_no_sibling.reason_code == "quota_or_rate_limit"

    agy = AgyOutputParser()
    agy.feed(
        json.dumps(
            {
                "event": "error",
                "error": {"status": "FAILED", "error": {"code": 503, "message": "Overloaded"}},
            }
        )
    )
    agy_trigger = classify_failure(parser=agy, error_message="Agent exited with code 1")
    assert agy_trigger is not None
    assert agy_trigger.reason_code == "provider_or_model_unavailable"


def test_transient_error_cleared_on_success_is_not_classified() -> None:
    agy = AgyOutputParser()
    agy.feed(
        json.dumps(
            {
                "event": "step_update",
                "step_update": {"error": {"code": "UNAVAILABLE", "message": "503 Service Unavailable"}},
            }
        )
    )
    agy.feed(json.dumps({"event": "result", "result": {"status": "SUCCESS", "response": "done"}}))
    assert classify_failure(parser=agy, error_message="Agent exited with code 1") is None
