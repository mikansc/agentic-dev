"""PR evidence gate (issue #493).

A PR that adds or changes test files must carry the `## Verificação negativa` section in its body, filled in
(.agents/rules/backend-tests.md, .agents/rules/frontend-tests.md). Standard library only.

Usage (CI): PR_BODY="<body>" python scripts/pr_evidence.py origin/main
"""

from __future__ import annotations

import fnmatch
import os
import re
import subprocess
import sys
import unicodedata

SECTION = "Verificação negativa"

# `*` in fnmatch also crosses `/`, which is what we want for the nested test directories.
TEST_PATTERNS = (
    "frontend/src/*.test.ts",
    "frontend/src/*.test.tsx",
    "frontend/src/*.spec.ts",
    "frontend/src/*.spec.tsx",
    "backend/tests/*test_*.py",
    "runner/tests/*test_*.py",
    "mcp-server/tests/*test_*.py",
)

_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_FENCE = re.compile(r"^(```|~~~).*?^\1[^\n]*$", re.DOTALL | re.MULTILINE)
_HEADING = re.compile(r"^(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*$")
_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(\S.*)$")
_NOT_APPLICABLE_PREFIX = re.compile(r"^\W*n[aã]o se aplica\s*:", re.IGNORECASE)
_NOT_APPLICABLE = re.compile(r"^\W*n[aã]o se aplica\s*:\s*\S", re.IGNORECASE)


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def is_test_file(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    for pattern in TEST_PATTERNS:
        if not fnmatch.fnmatchcase(path, pattern):
            continue
        # backend|runner|mcp-server: only test_*.py files; the pattern above also needs the basename to match.
        if pattern.endswith(".py") and not (name.startswith("test_") and name.endswith(".py")):
            continue
        return True
    return False


def has_negative_verification(body: str | None) -> bool:
    """True when the body has a level-2 `Verificação negativa` section with a list item or `Não se aplica: <motivo>`."""
    text = _FENCE.sub("", _COMMENT.sub("", (body or "").replace("\r\n", "\n")))
    target = _fold(SECTION)
    inside = False
    for line in text.split("\n"):
        heading = _HEADING.match(line)
        if heading:
            if inside and len(heading.group(1)) > 2:
                continue  # a sub-heading (###...) stays inside the section
            if inside:
                return False
            inside = len(heading.group(1)) == 2 and _fold(heading.group(2).strip()) == target
            continue
        if not inside:
            continue
        item = _ITEM.match(line)
        content = item.group(1) if item else line.strip()
        if _NOT_APPLICABLE_PREFIX.match(content):
            # same verdict with or without a list marker: a reason is required
            if _NOT_APPLICABLE.match(content):
                return True
            continue
        if item and content.strip(" \t[]xX*_`"):
            return True
    return False


def changed_test_files(base: str) -> list[str]:
    """Test files added/changed/renamed in `base...HEAD` (deletions do not count)."""
    out = subprocess.run(
        ["git", "diff", "--name-only", "-z", "--diff-filter=d", f"{base}...HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return [p for p in out.split("\0") if p and is_test_file(p)]


def main(argv: list[str]) -> int:
    base = argv[1] if len(argv) > 1 else "origin/main"
    tests = changed_test_files(base)
    if not tests:
        print("PR evidence: no test file changed; nothing to verify.")
        return 0
    if has_negative_verification(os.environ.get("PR_BODY")):
        print(f"PR evidence: '## {SECTION}' found for {len(tests)} changed test file(s).")
        return 0
    listed = "\n".join(f"  - {p}" for p in tests)
    print(
        f"::error title=PR evidence::The PR changes test files but its body has no filled '## {SECTION}' section.\n"
        f"Changed test files:\n{listed}\n"
        f"Add '## {SECTION}' to the PR body with one list item per test (what was removed and that it failed), "
        f"or 'Não se aplica: <motivo>'. Editing the body re-runs this check."
    )
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
