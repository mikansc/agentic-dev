"""extract_verdict / VERDICT_INSTRUCTION (feature 039, research R3, contracts/runner-protocol.md).

The cases in fixtures/verdict_cases.json have no backend copy: the cloud never parses the block, it
receives the already-parsed `outcome`/`outcome_reason`, so no parity check is needed.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from agentic_runner.verdict import (
    DEFAULT_ERROR_REASON,
    VerdictError,
    extract_verdict,
    redact_secret_like,
)
from tests.conftest import (
    FAKE_AWS_KEY,
    FAKE_BASIC_AUTH,
    FAKE_GITHUB_TOKEN,
    FAKE_GOOGLE_KEY,
    FAKE_JWT,
    credential_url,
)

# The fixture names credential-shaped values by placeholder (#474); they are filled in at load time.
_CASES_TEXT = (Path(__file__).parent / "fixtures" / "verdict_cases.json").read_text()
CASES: list[dict[str, Any]] = json.loads(_CASES_TEXT.replace("<FAKE_GITHUB_TOKEN>", FAKE_GITHUB_TOKEN))


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_shared_cases(case: dict[str, Any]) -> None:
    if case["kind"] == "absent":
        assert extract_verdict(case["output"]) is None
        return
    if case["kind"] == "invalid":
        with pytest.raises(VerdictError) as excinfo:
            extract_verdict(case["output"])
        assert case["detail_contains"] in str(excinfo.value)
        return
    verdict = extract_verdict(case["output"])
    assert verdict is not None
    assert verdict.status == case["status"]
    if "reason" in case:
        assert verdict.reason == case["reason"]
    if "reason_length" in case:
        assert verdict.reason is not None and len(verdict.reason) == case["reason_length"]
    for fragment in case.get("reason_contains", []):
        assert fragment in (verdict.reason or "")
    for fragment in case.get("reason_not_contains", []):
        assert fragment not in (verdict.reason or "")


def test_error_without_reason_uses_the_default_text() -> None:
    verdict = extract_verdict('<agent_status>{"status":"error"}</agent_status>')
    assert verdict is not None and verdict.reason == DEFAULT_ERROR_REASON


def test_last_valid_block_wins_even_with_a_later_invalid_one() -> None:
    output = (
        '<agent_status>{"status":"error","reason":"real"}</agent_status>'
        "<agent_status>not json</agent_status>"
    )
    verdict = extract_verdict(output)
    assert verdict is not None and verdict.reason == "real"


def test_invalid_block_ignored_when_no_valid_one_exists() -> None:
    with pytest.raises(VerdictError):
        extract_verdict("<agent_status>not json</agent_status>")


def test_long_reason_is_truncated_and_secret_redacted() -> None:
    long_secret = "sk-" + "a" * 40
    verdict = extract_verdict(f'<agent_status>{{"status":"error","reason":"{long_secret} {"z" * 600}"}}</agent_status>')
    assert verdict is not None and verdict.reason is not None
    assert len(verdict.reason) == 500
    assert long_secret not in verdict.reason
    assert "***" in verdict.reason


def test_redact_secret_like_covers_common_tokens() -> None:
    text = f"{FAKE_GITHUB_TOKEN} and {FAKE_AWS_KEY} and agd_pat_abcdef123"
    redacted = redact_secret_like(text)
    assert FAKE_GITHUB_TOKEN not in redacted
    assert FAKE_AWS_KEY not in redacted
    assert "agd_pat_abcdef123" not in redacted
    assert redacted.count("***") == 3


def test_redact_secret_like_covers_google_keys_headers_query_and_url_creds() -> None:
    google_key = FAKE_GOOGLE_KEY
    bearer = FAKE_JWT
    basic = FAKE_BASIC_AUTH
    text = (
        f"key={google_key} "
        f"Authorization: Bearer {bearer} "
        f"Authorization: Basic {basic} "
        + credential_url("s3cr3tpass", "example.com/v1/models?key=qkey1&api_key=qkey2&access_token=qtok1&token=qtok2")
    )
    redacted = redact_secret_like(text)
    for leaked in (google_key, bearer, basic, "user:s3cr3tpass", "s3cr3tpass", "qkey1", "qkey2", "qtok1", "qtok2"):
        assert leaked not in redacted
    assert "Authorization: Bearer ***" in redacted
    assert "Authorization: Basic ***" in redacted
    assert "https://***@example.com/v1/models?key=***&api_key=***&access_token=***&token=***" in redacted


def test_url_cred_regex_matches_bounded_scheme_and_avoids_quadratic_backtracking() -> None:
    """R2: keep `_URL_CRED_RE` aligned with backend's bounded scheme regex."""
    from agentic_runner.verdict import _URL_CRED_RE

    assert _URL_CRED_RE.pattern == r"\b([a-zA-Z][a-zA-Z0-9+.-]{0,31}://)([^/\s:@]+:[^/\s@]+)@"
    schemeless = "a" * 5000 + credential_url("pass", "example.com", scheme="")
    assert redact_secret_like(schemeless) == schemeless
