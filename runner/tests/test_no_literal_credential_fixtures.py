"""Issue #474: test fixtures must not carry credential-shaped literals that trip GitGuardian."""

import re
from pathlib import Path

from tests.conftest import FAKE_JWT, FAKE_JWT_HEADER

TESTS_DIR = Path(__file__).parent
SCANNED_SUFFIXES = {".py", ".json"}

# Patterns are assembled from parts so this file never matches itself.
_JWT_PREFIX = "ey" + "J"
# A base64url JWT header (or a prefix of one, as the split-secret tests need), with or without `Bearer`.
LITERAL_JWT = re.compile(_JWT_PREFIX + r"[A-Za-z0-9_-]{4,}")


def test_runner_tests_have_no_literal_jwt() -> None:
    offenders = [
        f"{path.relative_to(TESTS_DIR)}:{lineno}"
        for path in sorted(TESTS_DIR.rglob("*"))
        if path.suffix in SCANNED_SUFFIXES and "__pycache__" not in path.parts
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if LITERAL_JWT.search(line)
    ]
    assert offenders == []


def test_fake_jwt_keeps_the_shape_the_redaction_tests_rely_on() -> None:
    """The runtime-built fake must stay a three-part JWT starting with the standard HS256 header."""
    assert FAKE_JWT_HEADER == "ey" + "JhbGciOiJIUzI1NiJ9"
    assert FAKE_JWT == f"{FAKE_JWT_HEADER}.payload.sig"
