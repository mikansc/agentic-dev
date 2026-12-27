"""Issue #474: test fixtures must not carry credential-shaped literals that trip GitGuardian."""

import base64
import json
import re
from pathlib import Path

import pytest

from agentic_runner.verdict import _AUTH_HEADER_RE, _SECRET_LIKE, _URL_CRED_RE
from tests.conftest import (
    FAKE_ANTHROPIC_KEY,
    FAKE_AWS_KEY,
    FAKE_GITHUB_TOKEN,
    FAKE_GOOGLE_KEY,
    FAKE_JWT,
    FAKE_URL_CREDENTIALS,
    credential_url,
)

TESTS_DIR = Path(__file__).parent
CONTRACTS_DIR = TESTS_DIR.parents[1] / "contracts"
SCANNED_SUFFIXES = {".py", ".json"}

# Patterns are assembled from parts so this file never matches itself.
LITERAL_CREDENTIAL_PATTERNS = {
    # A base64url JWT header (or a prefix of one, as the split-secret tests need), with or without `Bearer`.
    "jwt": re.compile("ey" + "J" + r"[A-Za-z0-9_-]{4,}"),
    # Anthropic/OpenAI-style keys, including a bare Anthropic prefix.
    "sk_key": re.compile(r"\bs" + r"k-(?:an" + r"t-|[A-Za-z0-9_-]{16,})"),
    "google_key": re.compile("AI" + "za" + r"[0-9A-Za-z_-]{35}"),
    "github_token": re.compile(r"\bgh" + r"[pousr]_[A-Za-z0-9]{8,}"),
    "slack_token": re.compile(r"\bxo" + r"x[baprs]-[A-Za-z0-9-]{4,}"),
    "aws_key": re.compile("AK" + "IA" + r"[0-9A-Z]{16}"),
    # A URL with inline user and password, also when the password is an f-string placeholder.
    "url_credentials": re.compile(r"[a-zA-Z]*:" + r"//[^/\s:@\"']+:[^/\s@\"']+@"),
}


def _scanned_files() -> list[Path]:
    """Runner test sources/fixtures plus the shared fallback contracts, which both suites read (issue #460)."""
    tests = [p for p in sorted(TESTS_DIR.rglob("*")) if p.suffix in SCANNED_SUFFIXES and "__pycache__" not in p.parts]
    return [*tests, *sorted(CONTRACTS_DIR.glob("fallback*.json"))]


def _label(path: Path) -> str:
    return str(path.relative_to(TESTS_DIR) if path.is_relative_to(TESTS_DIR) else path.relative_to(CONTRACTS_DIR.parent))


def _offenders() -> list[str]:
    return [
        f"{_label(path)}:{lineno}:{kind}"
        for path in _scanned_files()
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        for kind, pattern in LITERAL_CREDENTIAL_PATTERNS.items()
        if pattern.search(line)
    ]


def test_runner_tests_have_no_literal_credentials() -> None:
    assert _offenders() == []


def test_scan_covers_the_shared_fallback_contracts() -> None:
    scanned = {path.name for path in _scanned_files()}
    assert {"fallback-cases.json", "fallback-mirror-cases.json"} <= scanned


@pytest.mark.parametrize(
    ("kind", "value"),
    [
        ("jwt", FAKE_JWT),
        ("sk_key", FAKE_ANTHROPIC_KEY),
        ("google_key", FAKE_GOOGLE_KEY),
        ("github_token", FAKE_GITHUB_TOKEN),
        ("aws_key", FAKE_AWS_KEY),
        ("url_credentials", credential_url("s3cr3t", "host")),
    ],
)
def test_guard_catches_each_fake_if_written_as_a_literal(kind: str, value: str) -> None:
    """Negative check: pasting a runtime-built fake back as a literal would make the scan above fail."""
    assert LITERAL_CREDENTIAL_PATTERNS[kind].search(f'x = "{value}"')


def test_fake_jwt_is_a_three_part_token_with_an_hs256_header() -> None:
    header, payload, signature = FAKE_JWT.split(".")
    assert json.loads(base64.urlsafe_b64decode(header + "=" * (-len(header) % 4))) == {"alg": "HS256"}
    assert (payload, signature) == ("payload", "sig")


@pytest.mark.parametrize("value", [FAKE_ANTHROPIC_KEY, FAKE_GOOGLE_KEY, FAKE_GITHUB_TOKEN, FAKE_AWS_KEY])
def test_token_fakes_match_the_runner_redactor_in_full(value: str) -> None:
    """The redaction tests only prove something if the redactor recognizes the whole fake."""
    assert _SECRET_LIKE.fullmatch(value)


def test_bearer_and_url_fakes_match_the_runner_redactor() -> None:
    auth = _AUTH_HEADER_RE.search(f"Authorization: Bearer {FAKE_JWT}")
    assert auth is not None and auth.end() == len(f"Authorization: Bearer {FAKE_JWT}")
    url = _URL_CRED_RE.search(credential_url("s3cr3t", "example.com/path"))
    assert url is not None and url.group(2) == FAKE_URL_CREDENTIALS
