"""structured output recovery: multi-provider profiles, instructor_mode, global fallback model and discover audit (feature 034)

1. Adds `provider_profiles.provider` (`NOT NULL`, default `'anthropic'`) and makes `provider_profiles.base_url`
   nullable so cloud providers can omit a custom base URL.
2. Adds `model_catalog.instructor_mode` (`NOT NULL`, default `'auto'`).
3. Adds `app_settings.structured_output_model_id` (`FK model_catalog.id ON DELETE SET NULL`, nullable).
4. Adds `discover_turns.envelope_normalized` (`Boolean`, `NOT NULL`, default `false`).

Downgrade drops the new columns/FK and backfills `NULL` `provider_profiles.base_url` values with
`'https://api.anthropic.com'` before restoring `NOT NULL`.

Revision ID: 0030
Revises: 0029
Create Date: 2026-11-28
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STRUCTURED_OUTPUT_MODEL_FK = op.f("fk_app_settings_structured_output_model_id_model_catalog")


def upgrade() -> None:
    with op.batch_alter_table("provider_profiles") as batch:
        batch.add_column(sa.Column("provider", sa.String(40), server_default="anthropic", nullable=False))
        batch.alter_column("base_url", existing_type=sa.String(500), nullable=True)

    with op.batch_alter_table("model_catalog") as batch:
        batch.add_column(sa.Column("instructor_mode", sa.String(20), server_default="auto", nullable=False))

    with op.batch_alter_table("app_settings") as batch:
        batch.add_column(sa.Column("structured_output_model_id", sa.Uuid(), nullable=True))
        batch.create_foreign_key(
            STRUCTURED_OUTPUT_MODEL_FK,
            "model_catalog",
            ["structured_output_model_id"],
            ["id"],
            ondelete="SET NULL",
        )

    with op.batch_alter_table("discover_turns") as batch:
        batch.add_column(sa.Column("envelope_normalized", sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade() -> None:
    with op.batch_alter_table("discover_turns") as batch:
        batch.drop_column("envelope_normalized")

    with op.batch_alter_table("app_settings") as batch:
        batch.drop_constraint(STRUCTURED_OUTPUT_MODEL_FK, type_="foreignkey")
        batch.drop_column("structured_output_model_id")

    with op.batch_alter_table("model_catalog") as batch:
        batch.drop_column("instructor_mode")

    op.execute("UPDATE provider_profiles SET base_url = 'https://api.anthropic.com' WHERE base_url IS NULL")
    with op.batch_alter_table("provider_profiles") as batch:
        batch.alter_column("base_url", existing_type=sa.String(500), nullable=False)
        batch.drop_column("provider")
