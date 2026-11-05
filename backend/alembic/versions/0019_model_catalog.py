"""model catalog: model_catalog table and agents.model_id in place of agents.model (cadastro de modelos, D1/D2/D7)

1. Creates `model_catalog` and adds `agents.model_id` (FK RESTRICT).
2. Imports every distinct, non-empty `agents.model` after `strip()` as an entry (title = identifier,
   harness `claude`) and links the agents to it. `agents.version` is not touched: nothing the runner
   executes changes.
3. Drops `agents.model`.

Downgrade recreates `agents.model` from the linked identifier; titles and unlinked entries are lost.

Revision ID: 0019
Revises: 0018
Create Date: 2026-11-05
"""
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

agents = sa.table(
    "agents",
    sa.column("id", sa.Uuid()),
    sa.column("model", sa.String()),
    sa.column("model_id", sa.Uuid()),
)
model_catalog = sa.table(
    "model_catalog",
    sa.column("id", sa.Uuid()),
    sa.column("title", sa.String()),
    sa.column("identifier", sa.String()),
    sa.column("harness", sa.String()),
    sa.column("created_at", sa.DateTime(timezone=True)),
    sa.column("updated_at", sa.DateTime(timezone=True)),
)


def upgrade() -> None:
    op.create_table(
        "model_catalog",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("identifier", sa.String(200), nullable=False),
        sa.Column("harness", sa.String(40), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_model_catalog")),
        sa.UniqueConstraint("title", name=op.f("uq_model_catalog_title")),
        sa.UniqueConstraint("identifier", name=op.f("uq_model_catalog_identifier")),
    )
    with op.batch_alter_table("agents") as batch:
        batch.add_column(sa.Column("model_id", sa.Uuid(), nullable=True))
        batch.create_foreign_key(
            op.f("fk_agents_model_id_model_catalog"), "model_catalog", ["model_id"], ["id"], ondelete="RESTRICT"
        )
        batch.create_index(op.f("ix_agents_model_id"), ["model_id"])

    bind = op.get_bind()
    now = datetime.now(UTC)
    entries: dict[str, uuid.UUID] = {}
    links: list[dict[str, object]] = []
    for agent_id, model in bind.execute(sa.select(agents.c.id, agents.c.model)).all():
        identifier = (model or "").strip()
        if not identifier:
            continue
        entry_id = entries.setdefault(identifier, uuid.uuid4())
        links.append({"agent": agent_id, "entry": entry_id})
    if entries:
        op.bulk_insert(
            model_catalog,
            [
                {"id": entry_id, "title": identifier, "identifier": identifier, "harness": "claude",
                 "created_at": now, "updated_at": now}
                for identifier, entry_id in entries.items()
            ],
        )
    for link in links:
        bind.execute(sa.update(agents).where(agents.c.id == link["agent"]).values(model_id=link["entry"]))

    with op.batch_alter_table("agents") as batch:
        batch.drop_column("model")


def downgrade() -> None:
    with op.batch_alter_table("agents") as batch:
        batch.add_column(sa.Column("model", sa.String(200), nullable=True))

    bind = op.get_bind()
    for entry_id, identifier in bind.execute(sa.select(model_catalog.c.id, model_catalog.c.identifier)).all():
        bind.execute(sa.update(agents).where(agents.c.model_id == entry_id).values(model=identifier))

    with op.batch_alter_table("agents") as batch:
        batch.drop_index(op.f("ix_agents_model_id"))
        batch.drop_constraint(op.f("fk_agents_model_id_model_catalog"), type_="foreignkey")
        batch.drop_column("model_id")
    op.drop_table("model_catalog")
