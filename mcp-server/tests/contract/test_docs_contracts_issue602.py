"""Regression gate for issue #602: docs-contracts must tell `422 validation_error` (ValidationFailed) apart from
FastAPI's native 422 (RequestValidationError, `{"detail": [...]}` without `code`)."""

import ast
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
RULE_FILE = REPO_ROOT / ".agents" / "rules" / "docs-contracts.md"
ERRORS_FILE = REPO_ROOT / "backend" / "app" / "services" / "errors.py"
MAIN_FILE = REPO_ROOT / "backend" / "app" / "main.py"
SOURCE_SECTION = "## Fonte de verdade por tipo de fato"
CHECKLIST_SECTION = "## Checklist de saída de PR de docs"


def _section(text: str, heading: str) -> str:
    body = text.split(heading, 1)[1]
    return body.split("\n## ", 1)[0]


def test_backend_still_has_two_distinct_422_shapes() -> None:
    errors_tree = ast.parse(ERRORS_FILE.read_text(encoding="utf-8"))
    validation_failed = next(
        node for node in ast.walk(errors_tree) if isinstance(node, ast.ClassDef) and node.name == "ValidationFailed"
    )
    attrs = {
        target.id: stmt.value.value
        for stmt in validation_failed.body
        if isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Constant)
        for target in stmt.targets
        if isinstance(target, ast.Name)
    }
    assert attrs == {"status_code": 422, "code": "validation_error"}

    main = MAIN_FILE.read_text(encoding="utf-8")
    assert "@app.exception_handler(RequestValidationError)" in main
    handler = main.split("@app.exception_handler(RequestValidationError)", 1)[1].split("@app.", 1)[0]
    assert '"code"' not in handler, "RequestValidationError handler now emits a code; revisit issue #602"


def test_docs_contracts_rule_distinguishes_validation_failed_from_request_validation_error() -> None:
    rule = RULE_FILE.read_text(encoding="utf-8")
    for section_heading in (SOURCE_SECTION, CHECKLIST_SECTION):
        section = _section(rule, section_heading)
        for token in ("ValidationFailed", "RequestValidationError", "validation_error"):
            assert token in section, f"{section_heading!r} does not mention {token}"
    source = _section(rule, SOURCE_SECTION)
    for reference in ("backend/app/services/errors.py", "backend/app/main.py"):
        assert reference in source, f"{SOURCE_SECTION!r} does not reference {reference}"
