"""Tests for the mirrored backend conservative fallback classifier and Runner parity (RF-11, RF-12, D3, D14)."""

import json
from pathlib import Path
from typing import Any

import pytest

from app.services.fallback_errors import MAX_SUMMARY_CHARS, classify_failure_text, classify_pre_v16_failure

SHARED_FIXTURE = Path(__file__).resolve().parents[2] / "contracts" / "fallback-cases.json"
SHARED_CASES: list[dict[str, Any]] = json.loads(SHARED_FIXTURE.read_text(encoding="utf-8"))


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


def test_pre_v16_failure_classification_and_exclusions() -> None:
    eligible = classify_pre_v16_failure(error="HTTP 429 Too Many Requests", output="")
    assert eligible is not None
    assert eligible.reason_code == "quota_or_rate_limit"

    assert classify_pre_v16_failure(error="HTTP 429 Too Many Requests", outcome="error") is None
    assert classify_pre_v16_failure(error="HTTP 503 Service Unavailable", permission_denied=True) is None
    assert classify_pre_v16_failure(error="rate_limit_error", format_error=True) is None
    assert classify_pre_v16_failure(error="overloaded_error", cancelled=True) is None
    assert classify_pre_v16_failure(error="model_not_found", connection_lost=True) is None
    assert classify_pre_v16_failure(error="Agent exited with code 1", output="generic failure") is None


@pytest.mark.parametrize(
    "output",
    [
        "I updated the test for HTTP 429 Too Many Requests and rate limiting.",
        "Implemented check returning 401 Unauthorized when token is missing.",
        "Documented fallback for model_not_found and 503 Service Unavailable.",
        "Explained billing error handling and overloaded retries in README.",
    ],
)
def test_pre_v16_ignores_free_form_output_for_generic_errors(output: str) -> None:
    assert classify_pre_v16_failure(error="Agent exited with code 1", output=output) is None


@pytest.mark.parametrize(
    "prose",
    [
        "Revisei o PR. O mock retorna HTTP 429 Too Many Requests; corrigir o fixture.",
        "Implementei retorno 401 Unauthorized quando o token falta.",
        "Documentei o fallback para 503 Service Unavailable.",
        "A API do servico ficou overloaded nos testes locais.",
    ],
)
def test_pre_v16_ignores_agent_prose_in_reported_error_message(prose: str) -> None:
    # Real Runner format (executor.py `AgentFailed`): the suffix is the agent's free-form output.
    assert classify_pre_v16_failure(error=f"Agent 'dev' reported an error: {prose}") is None


def test_pre_v16_keeps_cli_api_error_in_reported_error_message() -> None:
    trigger = classify_pre_v16_failure(
        error="Agent 'dev' reported an error: API Error: 429 rate_limit_error: Too Many Requests"
    )
    assert trigger is not None
    assert trigger.reason_code == "quota_or_rate_limit"


def test_summary_redacts_secret_like_tokens_and_truncates() -> None:
    api_key = "sk-ant-api03-1234567890abcdef1234567890"
    trigger = classify_pre_v16_failure(
        error=f"HTTP 401 Unauthorized using {api_key} " + ("z" * 400),
    )
    assert trigger is not None
    assert trigger.reason_code == "auth_invalid_or_expired"
    assert api_key not in trigger.summary_pt_br
    assert "***" in trigger.summary_pt_br
    assert len(trigger.summary_pt_br) <= MAX_SUMMARY_CHARS


def test_summary_redacts_google_keys_headers_query_and_url_creds() -> None:
    google_key = "AIzaSyD1234567890abcdefghijklmnopqrstuv"
    bearer = "eyJhbGciOiJIUzI1NiJ9.payload.sig"
    basic = "dXNlcjpwYXNz"
    trigger = classify_pre_v16_failure(
        error=(
            f"HTTP 401 Unauthorized {google_key} Authorization: Bearer {bearer} "
            f"Authorization: Basic {basic} https://user:s3cr3t@host/v1?key=k1&api_key=k2&access_token=t1&token=t2"
        ),
    )
    assert trigger is not None
    assert trigger.reason_code == "auth_invalid_or_expired"
    for leaked in (google_key, bearer, basic, "user:s3cr3t", "k1", "k2", "t1", "t2"):
        assert leaked not in trigger.summary_pt_br
    assert "Authorization: Bearer ***" in trigger.summary_pt_br
    assert "Authorization: Basic ***" in trigger.summary_pt_br
    assert "https://***@host/v1?key=***" in trigger.summary_pt_br
