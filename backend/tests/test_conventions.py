"""Conventions of the suite whose breakage fails other tests, not the one that broke them
(.agents/rules/backend-tests.md): checked on the source of every test module, like the ESLint guards of the frontend."""

import ast
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pytest

RULE = ".agents/rules/backend-tests.md"
TESTS = Path(__file__).parent
APP = TESTS.parent / "app"

ENGINE_EVENT = re.compile(r"\bevent\.(?:listen|listens_for)\(")
DB_CONFIGURE = re.compile(r"\bdb\.configure\(")
APP_CLIENT = re.compile(r"\bTestClient\(\s*\w+\.app\b")


def violations(source: str) -> list[str]:
    """What the test module `source` does against the conventions."""
    found = []
    if "db.engine" in source and ENGINE_EVENT.search(source) and "event.remove(" not in source:
        found.append("a listener on db.engine that is never removed: the engine serves the worker's next tests")
    if DB_CONFIGURE.search(source):
        found.append("db.configure in a test: use reset_database or the client fixture")
    if APP_CLIENT.search(source):
        found.append("TestClient(<client>.app): use login_as, anonymous_client or other_client(client)")
    return found


USAGE_RECORDERS = {"record_usage", "record_usage_safely"}


def _is_runner_status(node: ast.expr) -> bool:
    """`msg.status`: the status the runner reported, not the one the backend persisted."""
    return (
        isinstance(node, ast.Attribute)
        and node.attr == "status"
        and isinstance(node.value, ast.Name)
        and node.value.id == "msg"
    )


def usage_status_violations(source: str) -> list[int]:
    """Lines where `record_usage`/`record_usage_safely` receives the runner's `msg.status` as `run_status`.

    Directly or through a name assigned `msg.status` in the same function (issue #467): the call must use the
    status of the run or turn as `finish_*` persisted it, which can differ from what the runner reported."""
    found: list[int] = []
    for scope in ast.walk(ast.parse(source)):
        if not isinstance(scope, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        aliases: set[str] = set()
        for node in ast.walk(scope):
            # `status = msg.status`, `status: str = msg.status` and `(status := msg.status)`.
            if isinstance(node, ast.Assign) and _is_runner_status(node.value):
                aliases |= {target.id for target in node.targets if isinstance(target, ast.Name)}
            elif (
                isinstance(node, ast.AnnAssign | ast.NamedExpr)
                and node.value is not None
                and _is_runner_status(node.value)
                and isinstance(node.target, ast.Name)
            ):
                aliases.add(node.target.id)
        for node in ast.walk(scope):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if (func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)) not in USAGE_RECORDERS:
                continue
            for keyword in node.keywords:
                value = keyword.value
                if keyword.arg == "run_status" and (
                    _is_runner_status(value) or (isinstance(value, ast.Name) and value.id in aliases)
                ):
                    found.append(node.lineno)
    return sorted(set(found))


def _query_param_names(route: Any) -> set[str]:
    """The public query names (aliases) of an APIRoute."""
    names: set[str] = set()
    for param in route.dependant.query_params:
        field_info = getattr(param, "field_info", None)
        names.add(getattr(field_info, "alias", None) or getattr(param, "alias", None) or param.name)
    return names


def period_query_routes(routes: Iterable[Any], prefix: str = "") -> set[str]:
    """Public path templates (with mounted prefixes) of routes accepting `from` or `to` in the query."""
    found: set[str] = set()
    for route in routes:
        original = getattr(route, "original_router", None)
        if original is not None:
            context = getattr(route, "include_context", None)
            found |= period_query_routes(original.routes, prefix + (getattr(context, "prefix", None) or ""))
            continue
        if getattr(route, "dependant", None) is None:
            continue
        if {"from", "to"} & _query_param_names(route):
            found.add(prefix + route.path)
    return found


PERIOD_OPTIONS = {"--from", "--to", "--tz"}


def period_cli_option_lines(source: str) -> list[int]:
    """Lines of `add_argument("--from" | "--to" | "--tz", ...)`: a command line with a period or zone."""
    return sorted(
        node.lineno
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "add_argument"
        and any(isinstance(arg, ast.Constant) and arg.value in PERIOD_OPTIONS for arg in node.args)
    )


def period_cli_modules() -> set[str]:
    """Dotted names of the modules in `app/` whose command line takes `--from`, `--to` or `--tz`."""
    return {
        ".".join(path.relative_to(APP.parent).with_suffix("").parts)
        for path in sorted(APP.rglob("*.py"))
        if period_cli_option_lines(path.read_text(encoding="utf-8"))
    }


def test_command_lines_with_period_options_have_extreme_date_coverage() -> None:
    from tests.test_extreme_dates import COVERED_CLIS

    discovered = period_cli_modules()
    assert discovered, "the app should have a command line accepting `--from`/`--to`/`--tz`"
    uncovered = discovered - set(COVERED_CLIS)
    assert uncovered == set(), (
        "command lines with `--from`/`--to`/`--tz` need extreme-date coverage in tests/test_extreme_dates.py "
        f"(COVERED_CLIS, CLI_MAINS): {sorted(uncovered)}"
    )
    assert set(COVERED_CLIS) - discovered == set(), "COVERED_CLIS lists a module with no such command line"


@pytest.mark.parametrize(
    ("source", "found"),
    [
        ('parser.add_argument("--from", dest="date_from")', 1),
        ('parser.add_argument("--tz", required=True)', 1),
        ('parser.add_argument("-t", "--to")', 1),
        ('parser.add_argument("--project")\nparser.add_argument("--format")', 0),
        ('parser.add_argument("--from")\nparser.add_argument("--to")\nparser.add_argument("--tz")', 3),
        ('other.add_option("--from")', 0),
        ('x = "--from"', 0),
    ],
)
def test_period_cli_options_are_found(source: str, found: int) -> None:
    assert len(period_cli_option_lines(source)) == found


def test_routes_with_period_query_have_extreme_date_coverage() -> None:
    from app.main import create_app
    from tests.test_extreme_dates import COVERED_ROUTES

    discovered = period_query_routes(create_app().routes)
    assert discovered, "the app should have routes accepting `from`/`to`"
    uncovered = discovered - set(COVERED_ROUTES)
    assert uncovered == set(), (
        "routes with query `from`/`to` need extreme-date 422 coverage in tests/test_extreme_dates.py "
        f"(COVERED_ROUTES): {sorted(uncovered)}"
    )


def test_every_test_module_follows_the_conventions() -> None:
    broken = {
        path.name: problems
        for path in sorted(TESTS.glob("test_*.py"))
        if path.name != Path(__file__).name and (problems := violations(path.read_text(encoding="utf-8")))
    }
    assert broken == {}, f"see {RULE}"


def migration_test_violations(name: str, source: str) -> list[str]:
    """Why the test module `name` (file name) tests Alembic migrations: it imports `alembic` or is named after one."""
    found = []
    if "migration" in name.lower():
        found.append("the file name mentions a migration")
    for node in ast.walk(ast.parse(source)):
        modules = (
            [alias.name for alias in node.names]
            if isinstance(node, ast.Import)
            else [node.module or ""]
            if isinstance(node, ast.ImportFrom) and node.level == 0
            else []
        )
        if any(module == "alembic" or module.startswith("alembic.") for module in modules):
            found.append(f"line {node.lineno}: imports alembic")
    return found


def test_no_test_module_tests_migrations() -> None:
    broken = {
        path.name: problems
        for path in sorted(TESTS.rglob("*.py"))
        if path.name != Path(__file__).name
        and (problems := migration_test_violations(path.name, path.read_text(encoding="utf-8")))
    }
    assert broken == {}, f"Alembic upgrade/downgrade is not tested here; see {RULE}"


@pytest.mark.parametrize(
    ("name", "source", "found"),
    [
        ("test_migration_0042_x.py", "def test_x(): ...", 1),
        ("test_migrations.py", "def test_x(): ...", 1),
        ("test_Migration.py", "def test_x(): ...", 1),
        ("test_users.py", "import alembic", 1),
        ("test_users.py", "from alembic import command", 1),
        ("test_users.py", "from alembic.config import Config", 1),
        ("test_users.py", "import alembic.command as c", 1),
        ("test_migration_x.py", "from alembic import command", 2),
        ("test_users.py", "from app.models import Base\ndef test_x(): ...", 0),
        ("test_users.py", "import alembicish", 0),
        ("test_users.py", "from . import alembic", 0),
        ("test_users.py", 'def test_x():\n    assert "alembic upgrade head"', 0),
    ],
)
def test_migration_test_violations_are_found(name: str, source: str, found: int) -> None:
    assert len(migration_test_violations(name, source)) == found


def test_usage_is_recorded_with_the_persisted_status() -> None:
    broken = {
        str(path.relative_to(APP)): lines
        for path in sorted(APP.rglob("*.py"))
        if (lines := usage_status_violations(path.read_text(encoding="utf-8")))
    }
    assert broken == {}, f"run_status must be the persisted status of the run or turn, not msg.status; see {RULE}"


@pytest.mark.parametrize(
    ("source", "found"),
    [
        ("def f(msg):\n    record_usage_safely(s, run_status=msg.status, usage=msg.usage)", 1),
        ("async def f(msg):\n    await usage_service.record_usage_safely(s, run_status=msg.status)", 1),
        ("async def f(msg):\n    await usage_service.record_usage(s, run_status=msg.status)", 1),
        ("def f(msg):\n    status = msg.status\n    record_usage_safely(s, run_status=status)", 1),
        ("def f(msg):\n    status: str = msg.status\n    record_usage_safely(s, run_status=status)", 1),
        ("def f(msg):\n    if (status := msg.status):\n        record_usage_safely(s, run_status=status)", 1),
        ("def f(msg, turn):\n    record_usage_safely(s, run_status=turn_run_status(turn))", 0),
        ("def f(msg, run):\n    record_usage_safely(s, run_status=run.status.value)", 0),
        ("def f(msg):\n    record_usage_safely(s, run_status=AgentRunStatus.FAILED.value)", 0),
        ("def f(msg, run):\n    status: str = run.status.value\n    record_usage_safely(s, run_status=status)", 0),
        ("def f(msg):\n    status: str\n    record_usage_safely(s, run_status=status)", 0),
        ("def f(msg):\n    other(run_status=msg.status)", 0),
        ("def f(msg):\n    status = msg.status\n    other(run_status=status)", 0),
        ("def f(msg):\n    record_usage_safely(s, usage=msg.usage)", 0),
    ],
)
def test_usage_status_violations_are_found(source: str, found: int) -> None:
    assert len(usage_status_violations(source)) == found


@pytest.mark.parametrize(
    ("source", "found"),
    [
        ('@event.listens_for(db.engine.sync_engine, "connect")\ndef on_connect(*_): ...', 1),
        ('engine = db.engine.sync_engine\nevent.listen(engine, "connect", on_connect)', 1),
        ('event.listen(db.engine.sync_engine, "connect", on)\nevent.remove(db.engine.sync_engine, "connect", on)', 0),
        ("db.configure(database_url)", 1),
        ('monkeypatch.setattr(seed_module.db, "configure", configured.append)', 0),
        ("other = TestClient(client.app)", 1),
        ("anon = TestClient(client.app, base_url=LOCAL_URL)", 1),
        ("with TestClient(create_app()) as restarted:", 0),
        ("other = other_client(client, base_url=LOCAL_URL)", 0),
    ],
)
def test_violations_are_found(source: str, found: int) -> None:
    assert len(violations(source)) == found


# Reads of `CardHandoff` that may span boards on purpose, keyed by (file under app/, function): the metrics of the
# handoff page aggregate every board of the project unless the caller narrows it (issue #630). The value is how many
# unfiltered `select(CardHandoff)` the function may hold, so a second one added there is not masked.
HANDOFF_BOARD_ALLOWLIST = {("services/handoff_metrics.py", "handoff_metrics"): 1}


def _is_card_handoff_board(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Attribute)
        and node.attr == "board_id"
        and isinstance(node.value, ast.Name)
        and node.value.id == "CardHandoff"
    )


def _filters_card_handoff_board(node: ast.AST) -> bool:
    """`CardHandoff.board_id == x` (either side); `.is_(None)` or `!=` do not scope the read to a board."""
    return (
        isinstance(node, ast.Compare)
        and len(node.ops) == 1
        and isinstance(node.ops[0], ast.Eq)
        and any(_is_card_handoff_board(side) for side in (node.left, *node.comparators))
    )


def allowlist_problems(
    counts: dict[tuple[str, str], int], allowlist: dict[tuple[str, str], int]
) -> list[str]:
    """Allowlisted (file, function) whose unfiltered-select count differs from the allowed one (stale or masking)."""
    return [
        f"{key}: allowed {allowed}, found {counts.get(key, 0)}"
        for key, allowed in allowlist.items()
        if counts.get(key, 0) != allowed
    ]


def handoff_board_violations(source: str) -> list[tuple[str, int]]:
    """(function, line) of every `select(CardHandoff, ...)` chain with no `.where(...)` on `CardHandoff.board_id`.

    A card's handoffs live per board (issue #630): a read that forgets the board returns the versions of a board
    the card already left. The filter must sit in the same chain; one applied later to a variable is not seen."""
    tree = ast.parse(source)
    parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
    found: list[tuple[str, int]] = []
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "select"
            and node.args
            and isinstance(node.args[0], ast.Name)
            and node.args[0].id == "CardHandoff"
        ):
            continue
        filtered = False
        current: ast.AST = node
        while True:  # climb `select(...).where(...).order_by(...)`
            attr = parents.get(current)
            call = parents.get(attr) if attr is not None else None
            if not (
                isinstance(attr, ast.Attribute)
                and attr.value is current
                and isinstance(call, ast.Call)
                and call.func is attr
            ):
                break
            if attr.attr == "where" and any(_filters_card_handoff_board(n) for arg in call.args for n in ast.walk(arg)):
                filtered = True
            current = call
        if not filtered:
            scope: ast.AST | None = parents.get(node)
            while scope is not None and not isinstance(scope, ast.FunctionDef | ast.AsyncFunctionDef):
                scope = parents.get(scope)
            found.append((scope.name if scope is not None else "<module>", node.lineno))
    return found


def test_handoff_reads_filter_by_board() -> None:
    broken: dict[str, list[tuple[str, int]]] = {}
    counts: dict[tuple[str, str], int] = {}
    for path in sorted(APP.rglob("*.py")):
        name = path.relative_to(APP).as_posix()
        for function, line in handoff_board_violations(path.read_text(encoding="utf-8")):
            if (name, function) in HANDOFF_BOARD_ALLOWLIST:
                counts[(name, function)] = counts.get((name, function), 0) + 1
            else:
                broken.setdefault(name, []).append((function, line))
    assert broken == {}, f"select(CardHandoff) must filter CardHandoff.board_id in the same chain (issue #630): {broken}"
    assert allowlist_problems(counts, HANDOFF_BOARD_ALLOWLIST) == []


@pytest.mark.parametrize(
    ("counts", "problems"),
    [
        ({}, 1),  # stale entry: the function no longer holds an unfiltered select
        ({("a.py", "f"): 2}, 1),  # a second unfiltered select hidden behind the allowlisted function
        ({("a.py", "f"): 1}, 0),
    ],
)
def test_allowlist_problems_are_found(counts: dict[tuple[str, str], int], problems: int) -> None:
    assert len(allowlist_problems(counts, {("a.py", "f"): 1})) == problems


@pytest.mark.parametrize(
    ("source", "found"),
    [
        ("def f():\n    select(CardHandoff).where(CardHandoff.card_id == c)", 1),
        ("def f():\n    select(CardHandoff).where(CardHandoff.card_id == c).order_by(CardHandoff.seq)", 1),
        ("def f():\n    q = select(CardHandoff).where(CardHandoff.card_id == c)\n    q = q.where(CardHandoff.board_id == b)", 1),
        ("def f():\n    select(CardHandoff)", 1),
        ("def f():\n    select(CardHandoff, AgentRun.id).where(CardHandoff.card_id == c)", 1),
        ("def f():\n    select(CardHandoff).where(CardHandoff.card_id == c, CardHandoff.board_id == b)", 0),
        ("def f():\n    select(CardHandoff).where(CardHandoff.board_id == b).order_by(CardHandoff.seq)", 0),
        ("def f():\n    select(CardHandoff).where(CardHandoff.card_id == c).where(CardHandoff.board_id == b)", 0),
        ("def f():\n    select(CardHandoff, AgentRun.id).outerjoin(AgentRun).where(CardHandoff.board_id == b)", 0),
        ("def f():\n    select(CardHandoff.id).where(CardHandoff.card_id == c)", 0),
        ("def f():\n    select(CardHandoff).where(CardHandoff.board_id.is_(None))", 1),
        ("def f():\n    select(CardHandoff).where(CardHandoff.board_id != b)", 1),
        ("def f():\n    select(CardHandoff).where(b == CardHandoff.board_id)", 0),
        ("def f():\n    select(Other).where(Other.card_id == c)", 0),
    ],
)
def test_handoff_board_violations_are_found(source: str, found: int) -> None:
    assert len(handoff_board_violations(source)) == found
