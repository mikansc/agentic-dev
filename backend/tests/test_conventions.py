"""Conventions of the suite whose breakage fails other tests, not the one that broke them
(.agents/rules/backend-tests.md): checked on the source of every test module, like the ESLint guards of the frontend."""

import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pytest

RULE = ".agents/rules/backend-tests.md"
TESTS = Path(__file__).parent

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
