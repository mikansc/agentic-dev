from typing import Any

from sqlalchemy import JSON, Enum
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.types import TypeEngine

# JSONB on PostgreSQL, plain JSON elsewhere (e.g. SQLite in tests).
JSONType: TypeEngine[Any] = JSON().with_variant(JSONB(), "postgresql")


def str_enum(enum_cls: type) -> Enum:
    """Store enums by value as VARCHAR, without a native PG enum type (cheap to evolve)."""
    return Enum(
        enum_cls,
        native_enum=False,
        create_constraint=False,
        length=32,
        values_callable=lambda members: [m.value for m in members],
    )
