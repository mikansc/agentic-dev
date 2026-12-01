"""multi-cli harnesses: composite unique (harness, identifier) on model_catalog (feature 035)

1. Drops the global unique constraint on `model_catalog.identifier`.
2. Creates the composite `uq_model_catalog_harness_identifier` constraint on `(harness, identifier)`.

Downgrade drops `uq_model_catalog_harness_identifier` and restores `uq_model_catalog_identifier`.

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-01
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COMPOSITE_UQ = "uq_model_catalog_harness_identifier"
LEGACY_UQ = "uq_model_catalog_identifier"


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    identifier_uqs = [
        uc["name"]
        for uc in inspector.get_unique_constraints("model_catalog")
        if uc.get("column_names") == ["identifier"] and uc.get("name")
    ]
    with op.batch_alter_table("model_catalog") as batch:
        for name in identifier_uqs or [op.f(LEGACY_UQ)]:
            batch.drop_constraint(name, type_="unique")
        batch.create_unique_constraint(COMPOSITE_UQ, ["harness", "identifier"])


def downgrade() -> None:
    with op.batch_alter_table("model_catalog") as batch:
        batch.drop_constraint(COMPOSITE_UQ, type_="unique")
        batch.create_unique_constraint(op.f(LEGACY_UQ), ["identifier"])
