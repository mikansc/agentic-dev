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


Env = dict[str, ast.AST]


def _dumps_aliases(tree: ast.Module) -> tuple[set[str], set[str]]:
    """Names bound to the json module and to json.dumps (`import json as j`, `from json import dumps as d`)."""
    modules, funcs = {"json"}, {"dumps"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules |= {a.asname or a.name for a in node.names if a.name == "json"}
        elif isinstance(node, ast.ImportFrom) and node.module == "json":
            funcs |= {a.asname or a.name for a in node.names if a.name == "dumps"}
    return modules, funcs


def _own_nodes(scope: ast.AST) -> list[ast.AST]:
    """Nodes of `scope` without descending into nested functions/lambdas/classes (each is its own scope)."""
    out: list[ast.AST] = []
    stack = list(ast.iter_child_nodes(scope))
    while stack:
        node = stack.pop()
        out.append(node)
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda | ast.ClassDef):
            stack.extend(ast.iter_child_nodes(node))
    return out


def _call_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Call):
        func = node.func
        if isinstance(func, ast.Attribute):
            return func.attr
        if isinstance(func, ast.Name):
            return func.id
    return None


def _assignments(scope: ast.AST) -> Env:
    found: Env = {}
    for node in _own_nodes(scope):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            found[node.targets[0].id] = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            found[node.target.id] = node.value
    return found


def _resolve(node: ast.AST, env: Env) -> ast.AST:
    seen: set[str] = set()
    while isinstance(node, ast.Name) and node.id in env and node.id not in seen:
        seen.add(node.id)
        node = env[node.id]
    return node


def _has_dumps(node: ast.AST, env: Env, aliases: tuple[set[str], set[str]], seen: frozenset[str] = frozenset()) -> bool:
    """Whether `node` is or derives from json.dumps(...), following variables assigned in the scope."""
    modules, funcs = aliases
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            func = child.func
            if isinstance(func, ast.Attribute) and func.attr == "dumps" and isinstance(func.value, ast.Name) and func.value.id in modules:
                return True
            if isinstance(func, ast.Name) and func.id in funcs:
                return True
        if isinstance(child, ast.Name) and child.id in env and child.id not in seen:
            if _has_dumps(env[child.id], env, aliases, seen | {child.id}):
                return True
    return False


def _typed_bindparam_keys(statement: ast.AST) -> set[str]:
    keys: set[str] = set()
    for node in ast.walk(statement):
        if _call_name(node) == "bindparam" and isinstance(node, ast.Call):
            has_type = any(kw.arg == "type_" for kw in node.keywords) or len(node.args) >= 3
            if has_type and node.args and isinstance(node.args[0], ast.Constant):
                keys.add(str(node.args[0].value))
    return keys


def _excused(lines: list[str], *nodes: ast.AST) -> bool:
    for node in nodes:
        start, end = node.lineno, getattr(node, "end_lineno", node.lineno)
        if any(EXCEPTION.search(lines[n - 1]) for n in range(start, end + 1) if n <= len(lines)):
            return True
    return False


def _param_items(params: ast.AST, env: Env) -> list[tuple[str | None, ast.AST]]:
    """(name, value) of every bound parameter: dict literals, dict(k=...), and lists/tuples of them."""
    params = _resolve(params, env)
    if isinstance(params, ast.List | ast.Tuple):
        return [item for element in params.elts for item in _param_items(element, env)]
    if isinstance(params, ast.Dict):
        return [(str(k.value) if isinstance(k, ast.Constant) else None, v) for k, v in zip(params.keys, params.values, strict=True)]
    if isinstance(params, ast.Call) and _call_name(params) == "dict":
        return [(kw.arg, kw.value) for kw in params.keywords]
    return []


def _scopes(tree: ast.Module) -> list[tuple[ast.AST, Env]]:
    """Every scope (module and each function, nested included) once, with the variables visible from it."""
    out: list[tuple[ast.AST, Env]] = []

    def visit(scope: ast.AST, outer: Env) -> None:
        env = {**outer, **_assignments(scope)}
        out.append((scope, env))
        for node in _own_nodes(scope):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                visit(node, env)

    visit(tree, {})
    return out


def violations(source: str) -> list[str]:
    """Where the migration `source` binds json.dumps(...) into sa.text without a typed sa.bindparam.

    Covered: execute(stmt, params) with params a dict literal, dict(k=...), a list/tuple of those, or `parameters=`;
    `.bindparams(k=...)`; variables assigned from json.dumps; `import json as j` / `from json import dumps`;
    module level and nested functions (each scope once). The typed bindparam must belong to the very statement.
    Not covered (dynamic, would need execution): params built by calls, comprehensions or mutation after assignment.
    """
    tree = ast.parse(source)
    lines = source.splitlines()
    aliases = _dumps_aliases(tree)
    found: list[str] = []
    for scope, env in _scopes(tree):
        for node in _own_nodes(scope):
            if not isinstance(node, ast.Call):
                continue
            if _call_name(node) == "bindparams" and isinstance(node.func, ast.Attribute):
                typed = _typed_bindparam_keys(_resolve(node.func.value, env)) | _typed_bindparam_keys(node)
                for kw in node.keywords:
                    if kw.arg and kw.arg not in typed and _has_dumps(kw.value, env, aliases) and not _excused(lines, kw.value, node):
                        found.append(f"line {kw.value.lineno}: .bindparams({kw.arg}=json.dumps(...)) without a typed sa.bindparam")
                continue
            if _call_name(node) != "execute" or not node.args:
                continue
            params = node.args[1] if len(node.args) > 1 else next((kw.value for kw in node.keywords if kw.arg == "parameters"), None)
            if params is None:
                continue
            statement = _resolve(node.args[0], env)
            if not any(_call_name(n) == "text" for n in ast.walk(statement)):
                continue
            typed = _typed_bindparam_keys(statement)
            for name, value in _param_items(params, env):
                if name in typed or not _has_dumps(value, env, aliases):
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
# The shape that broke 0051 on PostgreSQL (issue #450) and its fix.
ORIGINAL_0051 = """
import json
import sqlalchemy as sa
def upgrade():
    bind = op.get_bind()
    for decision_id, repo_ids in rows:
        bind.execute(
            sa.text("UPDATE tech_decision_versions SET repository_ids = :repo_ids WHERE decision_id = :id"),
            {"repo_ids": json.dumps(repo_ids), "id": decision_id},
        )
"""
FIXED_0051 = """
import json
import sqlalchemy as sa
JSON_TYPE = sa.JSON().with_variant(JSONB(), "postgresql")
def upgrade():
    bind = op.get_bind()
    stmt = sa.text("UPDATE tech_decision_versions SET repository_ids = :repo_ids WHERE decision_id = :id").bindparams(
        sa.bindparam("repo_ids", type_=JSON_TYPE)
    )
    for decision_id, repo_ids in rows:
        bind.execute(stmt, {"repo_ids": repo_ids, "id": decision_id})
"""
LIST_OF_DICTS = """
import json
import sqlalchemy as sa
def upgrade():
    bind.execute(sa.text("UPDATE t SET ids = :ids"), [{"ids": json.dumps([1])}, {"ids": json.dumps([2])}])
"""
VARIABLE_VALUE = """
import json
import sqlalchemy as sa
def upgrade():
    payload = json.dumps([1])
    bind.execute(sa.text("UPDATE t SET ids = :ids"), {"ids": payload})
"""
DICT_CALL = """
import json
import sqlalchemy as sa
def upgrade():
    bind.execute(sa.text("UPDATE t SET ids = :ids"), dict(ids=json.dumps([1])))
"""
PARAMETERS_KEYWORD = """
import json
import sqlalchemy as sa
def upgrade():
    bind.execute(sa.text("UPDATE t SET ids = :ids"), parameters={"ids": json.dumps([1])})
"""
IMPORT_ALIAS = """
import json as j
import sqlalchemy as sa
def upgrade():
    bind.execute(sa.text("UPDATE t SET ids = :ids"), {"ids": j.dumps([1])})
"""
FROM_IMPORT_ALIAS = """
from json import dumps as to_json
import sqlalchemy as sa
def upgrade():
    bind.execute(sa.text("UPDATE t SET ids = :ids"), {"ids": to_json([1])})
"""
TYPED_OTHER_STATEMENT = """
import json
import sqlalchemy as sa
def upgrade():
    typed = sa.text("UPDATE a SET ids = :ids").bindparams(sa.bindparam("ids", type_=JSON))
    bind.execute(typed, {"ids": json.dumps([1])})
    bind.execute(sa.text("UPDATE b SET ids = :ids"), {"ids": json.dumps([1])})
"""
MODULE_LEVEL = """
import json
import sqlalchemy as sa
def upgrade():
    pass
bind.execute(sa.text("UPDATE t SET ids = :ids"), {"ids": json.dumps([1])})
"""
NESTED_FUNCTION = """
import json
import sqlalchemy as sa
def upgrade():
    def inner():
        bind.execute(sa.text("UPDATE t SET ids = :ids"), {"ids": json.dumps([1])})
    inner()
"""
TYPED_VARIABLE_VALUE = """
import json
import sqlalchemy as sa
def upgrade():
    payload = json.dumps([1])
    stmt = sa.text("UPDATE t SET ids = :ids").bindparams(sa.bindparam("ids", type_=JSON))
    bind.execute(stmt, {"ids": payload})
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
        (ORIGINAL_0051, 1),
        (FIXED_0051, 0),
        (LIST_OF_DICTS, 2),
        (VARIABLE_VALUE, 1),
        (DICT_CALL, 1),
        (PARAMETERS_KEYWORD, 1),
        (IMPORT_ALIAS, 1),
        (FROM_IMPORT_ALIAS, 1),
        (TYPED_OTHER_STATEMENT, 1),
        (MODULE_LEVEL, 1),
        (NESTED_FUNCTION, 1),
        (TYPED_VARIABLE_VALUE, 0),
    ],
    ids=[
        "execute", "via-names", "bindparams", "typed", "excused", "empty-excuse", "plain", "original-0051", "fixed-0051",
        "list-of-dicts", "variable-value", "dict-call", "parameters-keyword", "import-alias", "from-import-alias",
        "typed-other-statement", "module-level", "nested-function-once", "typed-variable-value",
    ],
)
def test_violations_detects_untyped_json_dumps_binds(source: str, count: int) -> None:
    assert len(violations(source)) == count
