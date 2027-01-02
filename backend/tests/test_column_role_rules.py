"""No business rule of the backend reads the key of the initial or final column (issue #681).

The initial and final columns of a board are the ones with that `role`. The keys `backlog` and `production` only
name the columns a NEW board starts with, so they may appear only in the files that build or seed those boards.
"""

import ast
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"
FIXED_KEYS = {"backlog", "production"}
DEFAULT_KEY_NAMES = {"DEFAULT_INITIAL_KEY", "DEFAULT_FINAL_KEY"}
REMOVED_NAMES = {"INITIAL_KEY", "FINAL_KEY"}
# Where the default keys are allowed: the board defaults, the settings that list them and the demo data.
ALLOWLIST = {
    "app/models/enums.py": "defines the keys of the columns of a new board",
    "app/models/__init__.py": "re-exports them",
    "app/schemas/app_settings.py": "auto-advance defaults are keyed by the columns of a new board",
    "app/seed.py": "demo data lives in the default columns",
}


def _violations(source: str, *, allow_default_names: bool) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Constant) and node.value in FIXED_KEYS:
            found.append((node.lineno, f"literal {node.value!r}"))
        names = [node.id] if isinstance(node, ast.Name) else [a.name for a in node.names] if isinstance(
            node, ast.ImportFrom
        ) else []
        for name in names:
            if name in REMOVED_NAMES or (name in DEFAULT_KEY_NAMES and not allow_default_names):
                found.append((getattr(node, "lineno", 0), f"name {name}"))
    return found


def test_the_scanner_catches_rules_by_key() -> None:
    # Negative check: the guard fails on the code it exists to forbid.
    assert _violations("if card.column == 'production': ...", allow_default_names=False)
    assert _violations("from app.models import FINAL_KEY", allow_default_names=True)
    assert _violations("x = DEFAULT_INITIAL_KEY", allow_default_names=False)
    assert not _violations("x = DEFAULT_INITIAL_KEY", allow_default_names=True)
    assert not _violations("if column.role == ColumnRole.FINAL: ...", allow_default_names=False)


def test_no_business_rule_compares_the_key_of_the_initial_or_final_column() -> None:
    offenders = []
    for path in sorted(APP.rglob("*.py")):
        relative = f"app/{path.relative_to(APP).as_posix()}"
        for line, what in _violations(path.read_text(), allow_default_names=relative in ALLOWLIST):
            if relative in ALLOWLIST and what.startswith("literal"):
                continue
            offenders.append(f"{relative}:{line} {what}")
    assert offenders == [], "use the role of the board's column (board_service.initial_column/final_column):\n" + "\n".join(
        offenders
    )


def test_the_allowlist_has_no_stale_entries() -> None:
    for relative in ALLOWLIST:
        source = (APP.parent / relative).read_text()
        assert any(name in source for name in DEFAULT_KEY_NAMES), f"{relative} no longer needs to be allowlisted"
