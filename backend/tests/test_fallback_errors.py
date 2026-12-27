"""Tests for the mirrored backend conservative fallback classifier and Runner parity (RF-11, RF-12, D3, D14)."""

import json
from pathlib import Path
from typing import Any

import pytest

from app.services.fallback_errors import MAX_SUMMARY_CHARS, classify_failure_text, classify_pre_v17_failure

# Credential-shaped fake assembled at runtime so no credential literal sits in the repo (issue #460).
FAKE_ANTHROPIC_KEY = "sk-" + "ant-" + "api03-" + "1234567890abcdef1234567890"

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


def test_pre_v17_failure_classification_and_exclusions() -> None:
    eligible = classify_pre_v17_failure(error="HTTP 429 Too Many Requests", output="")
    assert eligible is not None
    assert eligible.reason_code == "quota_or_rate_limit"

    assert classify_pre_v17_failure(error="HTTP 429 Too Many Requests", outcome="error") is None
    assert classify_pre_v17_failure(error="HTTP 503 Service Unavailable", permission_denied=True) is None
    assert classify_pre_v17_failure(error="rate_limit_error", format_error=True) is None
    assert classify_pre_v17_failure(error="overloaded_error", cancelled=True) is None
    assert classify_pre_v17_failure(error="model_not_found", connection_lost=True) is None
    assert classify_pre_v17_failure(error="Agent exited with code 1", output="generic failure") is None


@pytest.mark.parametrize(
    "output",
    [
        "I updated the test for HTTP 429 Too Many Requests and rate limiting.",
        "Implemented check returning 401 Unauthorized when token is missing.",
        "Documented fallback for model_not_found and 503 Service Unavailable.",
        "Explained billing error handling and overloaded retries in README.",
    ],
)
def test_pre_v17_ignores_free_form_output_for_generic_errors(output: str) -> None:
    assert classify_pre_v17_failure(error="Agent exited with code 1", output=output) is None


def test_summary_redacts_corpus_secrets_and_truncates_end_to_end() -> None:
    # Guards the `redact_text` call in `_build_corpus`: the summary comes from the redacted corpus, not the raw text.
    custom_secret = "super-secret-provider-key-999"
    trigger = classify_failure_text(
        error_text=f"HTTP 429 Too Many Requests token={custom_secret} key={FAKE_ANTHROPIC_KEY} " + ("x" * 500),
        secrets=[custom_secret],
    )
    assert trigger is not None
    assert trigger.reason_code == "quota_or_rate_limit"
    assert custom_secret not in trigger.summary_pt_br
    assert FAKE_ANTHROPIC_KEY not in trigger.summary_pt_br
    assert "***" in trigger.summary_pt_br
    assert len(trigger.summary_pt_br) <= MAX_SUMMARY_CHARS


def test_error_subtype_is_redacted_before_matching_the_allowlist() -> None:
    # Guards the `redact_text` call on `cleaned_sub`: a subtype that is itself a configured secret must not match.
    assert classify_failure_text(error_subtype="RESOURCE_EXHAUSTED") is not None
    assert classify_failure_text(error_subtype="RESOURCE_EXHAUSTED", secrets=["RESOURCE_EXHAUSTED"]) is None
