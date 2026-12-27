"""Issue #450: nothing stops an Alembic migration from binding json.dumps(...) into sa.text(...) for a JSON/JSONB column."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import JSONB

from tests.test_migration_conventions import violations

JSON_TYPE = sa.JSON().with_variant(JSONB(), "postgresql")
ORIGINAL_0051 = "UPDATE tech_decision_versions SET repository_ids = :repo_ids WHERE decision_id = :id"


def test_untyped_text_bind_reaches_postgresql_without_jsonb_type() -> None:
    dialect = postgresql.asyncpg.dialect()
    untyped = sa.text(ORIGINAL_0051).compile(dialect=dialect)
    typed = sa.text(ORIGINAL_0051).bindparams(sa.bindparam("repo_ids", type_=JSON_TYPE)).compile(dialect=dialect)
    assert isinstance(untyped.binds["repo_ids"].type, sa.types.NullType)
    assert isinstance(typed.binds["repo_ids"].type.dialect_impl(dialect), JSONB)


def test_the_guard_flags_the_original_0051_bind_and_accepts_the_typed_one() -> None:
    untyped = f"import json\ndef upgrade():\n    bind.execute(sa.text({ORIGINAL_0051!r}), {{'repo_ids': json.dumps([1]), 'id': 1}})\n"
    typed = (
        f"import json\ndef upgrade():\n    stmt = sa.text({ORIGINAL_0051!r}).bindparams(sa.bindparam('repo_ids', type_=JSON))\n"
        "    bind.execute(stmt, {'repo_ids': json.dumps([1]), 'id': 1})\n"
    )
    assert len(violations(untyped)) == 1
    assert violations(typed) == []
