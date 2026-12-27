"""Conventions of the Alembic migrations (.agents/rules/backend-migrations.md): a JSON/JSONB column bound through
`sa.text(...)` needs `sa.bindparam(<name>, type_=...)`; binding `json.dumps(...)` into an untyped `sa.text` bind
reaches PostgreSQL as text and fails (issue #450). SQLite hides the problem, so the source is checked."""

import ast
import re
from pathlib import Path

import pytest

RULE = ".agents/rules/backend-migrations.md"
VERSIONS = Path(__file__).parent.parent / "alembic" / "versions"
EXCEPTION = re.compile(r"#\s*json-dumps-text-column:\s*\S")


def _is_dumps(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    return (isinstance(func, ast.Attribute) and func.attr == "dumps" and isinstance(func.value, ast.Name)
            and func.value.id == "json") or (isinstance(func, ast.Name) and func.id == "dumps")


def _has_dumps(node: ast.AST) -> bool:
    return any(_is_dumps(child) for child in ast.walk(node))


def _call_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Call):
        func = node.func
        if isinstance(func, ast.Attribute):
            return func.attr
        if isinstance(func, ast.Name):
            return func.id
    return None


def _typed_bindparam_keys(scope: ast.AST) -> set[str]:
    keys: set[str] = set()
    for node in ast.walk(scope):
        if _call_name(node) == "bindparam" and isinstance(node, ast.Call):
            has_type = any(kw.arg == "type_" for kw in node.keywords) or len(node.args) >= 3
            if has_type and node.args and isinstance(node.args[0], ast.Constant):
                keys.add(str(node.args[0].value))
    return keys


def _assignments(scope: ast.AST) -> dict[str, ast.AST]:
    found: dict[str, ast.AST] = {}
    for node in ast.walk(scope):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            found[node.targets[0].id] = node.value
    return found


def _excused(lines: list[str], *nodes: ast.AST) -> bool:
    for node in nodes:
        start, end = node.lineno, getattr(node, "end_lineno", node.lineno)
        if any(EXCEPTION.search(lines[n - 1]) for n in range(start, end + 1) if n <= len(lines)):
            return True
    return False


def _scopes(tree: ast.Module) -> list[ast.AST]:
    scopes: list[ast.AST] = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)]
    return scopes or [tree]


def violations(source: str) -> list[str]:
    """Where the migration `source` binds json.dumps(...) into sa.text without a typed sa.bindparam."""
    tree = ast.parse(source)
    lines = source.splitlines()
    found: list[str] = []
    for scope in _scopes(tree):
        names = _assignments(scope)
        typed = _typed_bindparam_keys(scope)
        for node in ast.walk(scope):
            if not isinstance(node, ast.Call):
                continue
            if _call_name(node) == "bindparams":
                for kw in node.keywords:
                    if kw.arg and kw.arg not in typed and _has_dumps(kw.value) and not _excused(lines, kw.value, node):
                        found.append(f"line {kw.value.lineno}: .bindparams({kw.arg}=json.dumps(...)) without a typed sa.bindparam")
                continue
            if _call_name(node) != "execute" or len(node.args) < 2:
                continue
            statement, params = node.args[0], node.args[1]
            if isinstance(statement, ast.Name):
                statement = names.get(statement.id, statement)
            if not any(_call_name(n) == "text" for n in ast.walk(statement)):
                continue
            if isinstance(params, ast.Name):
                params = names.get(params.id, params)
            if not isinstance(params, ast.Dict):
                continue
            for key, value in zip(params.keys, params.values, strict=True):
                name = str(key.value) if isinstance(key, ast.Constant) else None
                if name in typed or not _has_dumps(value):
                    continue
                if not _excused(lines, value, node):
                    found.append(f"line {value.lineno}: json.dumps(...) bound to {name!r} in sa.text without a typed sa.bindparam")
    return found


def test_migrations_do_not_bind_json_dumps_into_untyped_text() -> None:
    files = sorted(VERSIONS.glob("*.py"))
    assert files, "no migrations found in backend/alembic/versions"
    broken = {path.name: found for path in files if (found := violations(path.read_text(encoding="utf-8")))}
    assert broken == {}, f"see {RULE}"


UNTYPED_EXECUTE = """
import json
import sqlalchemy as sa
def upgrade():
    bind.execute(sa.text("UPDATE t SET ids = :ids"), {"ids": json.dumps([1])})
"""
UNTYPED_VIA_NAMES = """
import json
import sqlalchemy as sa
def upgrade():
    stmt = sa.text("UPDATE t SET ids = :ids")
    params = {"ids": json.dumps([1])}
    bind.execute(stmt, params)
"""
UNTYPED_BINDPARAMS = """
import json
import sqlalchemy as sa
def upgrade():
    op.execute(sa.text("UPDATE t SET ids = :ids").bindparams(ids=json.dumps([1])))
"""
TYPED = """
import json
import sqlalchemy as sa
def upgrade():
    stmt = sa.text("UPDATE t SET ids = :ids").bindparams(sa.bindparam("ids", type_=JSON))
    bind.execute(stmt, {"ids": [1]})
    bind.execute(stmt, {"ids": json.dumps([1])})
"""
EXCUSED = """
import json
import sqlalchemy as sa
def upgrade():
    bind.execute(sa.text("UPDATE t SET note = :n"), {"n": json.dumps([1])})  # json-dumps-text-column: TEXT column
"""
EMPTY_EXCUSE = """
import json
import sqlalchemy as sa
def upgrade():
    bind.execute(sa.text("UPDATE t SET note = :n"), {"n": json.dumps([1])})  # json-dumps-text-column:
"""
PLAIN_VALUES = """
import sqlalchemy as sa
def upgrade():
    bind.execute(sa.text("UPDATE t SET a = :a"), {"a": "x"})
"""


@pytest.mark.parametrize(
    ("source", "count"),
    [
        (UNTYPED_EXECUTE, 1),
        (UNTYPED_VIA_NAMES, 1),
        (UNTYPED_BINDPARAMS, 1),
        (TYPED, 0),
        (EXCUSED, 0),
        (EMPTY_EXCUSE, 1),
        (PLAIN_VALUES, 0),
    ],
    ids=["execute", "via-names", "bindparams", "typed", "excused", "empty-excuse", "plain"],
)
def test_violations_detects_untyped_json_dumps_binds(source: str, count: int) -> None:
    assert len(violations(source)) == count
