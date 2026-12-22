"""Issue #474: test fixtures must not carry credential-shaped literals that trip GitGuardian."""

import re
from pathlib import Path

TESTS_DIR = Path(__file__).parent

# Patterns are assembled from parts so this file never matches itself.
_JWT_PREFIX = "ey" + "J"
LITERAL_BEARER_JWT = re.compile(r"Bearer\s+" + _JWT_PREFIX + r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")


def test_runner_tests_have_no_literal_bearer_jwt() -> None:
    offenders = [
        f"{path.name}:{lineno}"
        for path in sorted(TESTS_DIR.rglob("*.py"))
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if LITERAL_BEARER_JWT.search(line)
    ]
    assert offenders == []
