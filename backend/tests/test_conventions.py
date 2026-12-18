"""Conventions of the suite whose breakage fails other tests, not the one that broke them
(.agents/rules/backend-tests.md): checked on the source of every test module, like the ESLint guards of the frontend."""

import re
from pathlib import Path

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
