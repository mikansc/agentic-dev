"""Issue #450: nothing stops an Alembic migration from binding json.dumps(...) into sa.text(...) for a JSON/JSONB column."""

from pathlib import Path

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import JSONB

TESTS = Path(__file__).parent
JSON_TYPE = sa.JSON().with_variant(JSONB(), "postgresql")
ORIGINAL_0051 = "UPDATE tech_decision_versions SET repository_ids = :repo_ids WHERE decision_id = :id"


def test_untyped_text_bind_reaches_postgresql_without_jsonb_type() -> None:
    dialect = postgresql.asyncpg.dialect()
    untyped = sa.text(ORIGINAL_0051).compile(dialect=dialect)
    typed = sa.text(ORIGINAL_0051).bindparams(sa.bindparam("repo_ids", type_=JSON_TYPE)).compile(dialect=dialect)
    assert isinstance(untyped.binds["repo_ids"].type, sa.types.NullType)
    assert isinstance(typed.binds["repo_ids"].type.dialect_impl(dialect), JSONB)


def test_a_guard_inspects_migrations_for_json_dumps_in_text_binds() -> None:
    guards = [
        path.name
        for path in TESTS.glob("test_*.py")
        if path.name != Path(__file__).name
        and "alembic" in (source := path.read_text(encoding="utf-8"))
        and "versions" in source
        and "json.dumps" in source
        and "bindparam" in source
    ]
    assert guards, "no test in backend/tests checks backend/alembic/versions for json.dumps in sa.text binds"
