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


NOT_LITERAL = object()


def _module_literal(tree: ast.Module, name: str) -> tuple[bool, object]:
    """(found, value) of the module-level `name = <literal>` / `name: T = <literal>`; value is NOT_LITERAL otherwise."""
    for node in tree.body:
        target, value = None, None
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target, value = node.targets[0], node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            target, value = node.target, node.value
        if isinstance(target, ast.Name) and target.id == name:
            try:
                return True, ast.literal_eval(value)
            except ValueError:
                return True, NOT_LITERAL
    return False, None


def chain_violations(files: dict[str, str]) -> list[str]:
    """Where the migrations (file name -> source) break the single linear Alembic chain (issue #632).

    Rules: `revision` is a string literal, unique and equal to the file name prefix (`0068_x.py` -> "0068");
    `down_revision` is a literal None, string or tuple of strings (merge) naming an existing revision; exactly one
    root (down_revision None) and one head (revision no one points to); every revision reaches the head.
    Not covered: `branch_labels` / `depends_on` and revisions computed at import time.
    """
    found: list[str] = []
    owners: dict[str, list[str]] = {}
    downs: dict[str, list[str]] = {}
    for name, source in sorted(files.items()):
        tree = ast.parse(source)
        has_rev, revision = _module_literal(tree, "revision")
        if not isinstance(revision, str) or not revision:
            found.append(f"{name}: revision {'is not a string literal' if has_rev else 'is missing'}")
            continue
        owners.setdefault(revision, []).append(name)
        if name.split("_", 1)[0] != revision:
            found.append(f"{name}: file prefix does not match revision {revision!r}")
        has_down, down = _module_literal(tree, "down_revision")
        if down is NOT_LITERAL:
            found.append(f"{name}: down_revision is not a literal")
            continue
        if not has_down:
            found.append(f"{name}: down_revision is missing")
            continue
        parents = [down] if isinstance(down, str) else list(down) if isinstance(down, tuple) else []
        if down is not None and (not parents or not all(isinstance(p, str) for p in parents)):
            found.append(f"{name}: down_revision must be None, a string or a tuple of strings")
            continue
        downs[revision] = parents
    for revision, names in owners.items():
        if len(names) > 1:
            found.append(f"duplicate revision {revision!r} in {', '.join(names)}")
    for revision, parents in downs.items():
        found += [f"{owners[revision][0]}: down_revision {p!r} does not exist" for p in parents if p not in owners]
    roots = sorted(r for r, parents in downs.items() if not parents)
    if len(roots) != 1 and downs:
        found.append(f"expected exactly 1 root revision, found {len(roots)}: {roots}")
    pointed = {p for parents in downs.values() for p in parents}
    heads = sorted(r for r in downs if r not in pointed)
    if len(heads) != 1 and downs:
        found.append(f"expected exactly 1 head revision, found {len(heads)}: {heads}")
    if len(heads) == 1:
        reached: set[str] = set()
        stack = [heads[0]]
        while stack:
            current = stack.pop()
            if current not in reached:
                reached.add(current)
                stack.extend(p for p in downs.get(current, []) if p in downs)
        if missing := sorted(set(downs) - reached):
            found.append(f"revisions not reachable from the head {heads[0]!r}: {missing}")
    return found


def test_migrations_form_a_single_linear_chain() -> None:
    files = {path.name: path.read_text(encoding="utf-8") for path in sorted(VERSIONS.glob("*.py"))}
    assert files, "no migrations found in backend/alembic/versions"
    assert chain_violations(files) == [], f"see {RULE}"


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


def _rev(revision: str, down: str) -> str:
    return f"revision: str = {revision!r}\ndown_revision = {down}\n"


BASE = {"0067_base.py": _rev("0067", "None")}
VALID_CHAIN = {**BASE, "0068_a.py": _rev("0068", "'0067'"), "0069_b.py": _rev("0069", "'0068'")}
MERGE_CHAIN = {
    **BASE,
    "0068_a.py": _rev("0068", "'0067'"),
    "0069_b.py": _rev("0069", "'0067'"),
    "0070_merge.py": _rev("0070", "('0068', '0069')"),
}


@pytest.mark.parametrize("files", [BASE, VALID_CHAIN, MERGE_CHAIN], ids=["single", "linear", "merge-tuple"])
def test_chain_violations_accepts_valid_chains(files: dict[str, str]) -> None:
    assert chain_violations(files) == []


@pytest.mark.parametrize(
    ("files", "keyword"),
    [
        # The collision of PR #629: two files declaring revision "0068" off the same parent.
        ({**BASE, "0068_context_manifest_rollout.py": _rev("0068", "'0067'"), "0068_platform_notices.py": _rev("0068", "'0067'")}, "duplicate revision"),
        ({**BASE, "0068_a.py": _rev("0068", "'0067'"), "0069_b.py": _rev("0069", "'0067'")}, "1 head"),
        ({**BASE, "0068_a.py": _rev("0068", "'0099'")}, "does not exist"),
        ({**BASE, "0068_a.py": _rev("0068", "None")}, "1 root"),
        ({**BASE, "0068_a.py": _rev("0068", "('0067', '0099')")}, "does not exist"),
        ({**BASE, "0068_a.py": "down_revision = '0067'\n"}, "revision is missing"),
        ({**BASE, "0068_a.py": "revision = make_id()\ndown_revision = '0067'\n"}, "not a string literal"),
        ({**BASE, "0068_a.py": "revision = '0068'\n"}, "down_revision is missing"),
        ({**BASE, "0068_a.py": "revision = '0068'\ndown_revision = prev\n"}, "down_revision is not a literal"),
        ({**BASE, "0069_a.py": _rev("0068", "'0067'")}, "prefix"),
        ({**BASE, "0068_a.py": _rev("0068", "'0067'"), "0069_b.py": _rev("0069", "'0070'"), "0070_c.py": _rev("0070", "'0069'")}, "not reachable"),
    ],
    ids=["pr-629-duplicate", "two-heads", "missing-parent", "second-root", "tuple-missing-parent", "no-revision",
         "dynamic-revision", "no-down", "dynamic-down", "prefix-mismatch", "cycle"],
)
def test_chain_violations_are_found(files: dict[str, str], keyword: str) -> None:
    assert any(keyword in v for v in chain_violations(files)), chain_violations(files)
