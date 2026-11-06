"""provider profiles: provider_profiles table, profile and price on model_catalog, usage cost_source (perfis de provedor, D1/D13)

1. Creates `provider_profiles` (unique name, base URL, Fernet-encrypted token).
2. Adds to `model_catalog` `provider_profile_id` (FK RESTRICT, null), `input_price_per_mtok` and
   `output_price_per_mtok` (null): existing models keep running as before, without profile or price.
3. Adds `cost_source` (NOT NULL, default `cli`) to `usage_records` and `usage_record_models`; existing
   rows are marked `cli`.

Downgrade undoes it in reverse order; the profiles and the cost source are lost.

Revision ID: 0024
Revises: 0023
Create Date: 2026-11-06
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0024"
down_revision: str | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PROFILE_FK = op.f("fk_model_catalog_provider_profile_id_provider_profiles")
PROFILE_INDEX = op.f("ix_model_catalog_provider_profile_id")
COST_SOURCE_TABLES = ("usage_records", "usage_record_models")


def upgrade() -> None:
    op.create_table(
        "provider_profiles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("base_url", sa.String(500), nullable=False),
        sa.Column("token_encrypted", sa.String(1000), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_provider_profiles")),
        sa.UniqueConstraint("name", name=op.f("uq_provider_profiles_name")),
    )
    with op.batch_alter_table("model_catalog") as batch:
        batch.add_column(sa.Column("provider_profile_id", sa.Uuid(), nullable=True))
        batch.add_column(sa.Column("input_price_per_mtok", sa.Numeric(14, 6), nullable=True))
        batch.add_column(sa.Column("output_price_per_mtok", sa.Numeric(14, 6), nullable=True))
        batch.create_foreign_key(PROFILE_FK, "provider_profiles", ["provider_profile_id"], ["id"], ondelete="RESTRICT")
        batch.create_index(PROFILE_INDEX, ["provider_profile_id"])
    for table in COST_SOURCE_TABLES:
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("cost_source", sa.String(20), server_default="cli", nullable=False))


def downgrade() -> None:
    for table in reversed(COST_SOURCE_TABLES):
        with op.batch_alter_table(table) as batch:
            batch.drop_column("cost_source")
    with op.batch_alter_table("model_catalog") as batch:
        batch.drop_index(PROFILE_INDEX)
        batch.drop_constraint(PROFILE_FK, type_="foreignkey")
        batch.drop_column("output_price_per_mtok")
        batch.drop_column("input_price_per_mtok")
        batch.drop_column("provider_profile_id")
    op.drop_table("provider_profiles")
