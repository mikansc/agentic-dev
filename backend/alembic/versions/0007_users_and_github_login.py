"""user accounts with GitHub login, sessions, audit trail (feature 012, ADR-0009)

Personal access tokens of the old shared login are deleted: nobody can tell which person owned
them, so they now belong to no user (research R11). Authorship columns stored as text keep their
value and gain a nullable user reference; rows written before this revision stay "legacy".

Revision ID: 0007
Revises: 0006
Create Date: 2026-10-26
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

AUTHORSHIP = (
    ("deliveries", "archived_by_id"),
    ("delivery_archive_events", "actor_id"),
    ("delivery_deletions", "deleted_by_id"),
)


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("github_id", sa.BigInteger(), nullable=True),
        sa.Column("github_login", sa.String(100), nullable=True),
        sa.Column("name", sa.String(200), nullable=True),
        sa.Column("avatar_url", sa.String(500), nullable=True),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("is_root", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("invited_by_id", sa.Uuid(), nullable=True),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["invited_by_id"], ["users.id"], name=op.f("fk_users_invited_by_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
        sa.UniqueConstraint("github_id", name=op.f("uq_users_github_id")),
    )
    op.create_index(
        "uq_users_root",
        "users",
        ["is_root"],
        unique=True,
        postgresql_where=sa.text("is_root"),
        sqlite_where=sa.text("is_root"),
    )

    op.create_table(
        "sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        # SHA-256 hex of the cookie value; the plaintext is never stored.
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_agent", sa.String(300), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_sessions_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sessions")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_sessions_token_hash")),
    )
    op.create_index(op.f("ix_sessions_user_id"), "sessions", ["user_id"])

    op.create_table(
        "github_authorizations",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("access_token_enc", sa.Text(), nullable=False),
        sa.Column("access_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("refresh_token_enc", sa.Text(), nullable=False),
        sa.Column("refresh_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_github_authorizations_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_github_authorizations")),
    )

    op.create_table(
        "audit_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("type", sa.String(32), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("target_id", sa.Uuid(), nullable=True),
        sa.Column("github_login", sa.String(100), nullable=True),
        sa.Column("reason", sa.String(50), nullable=True),
        sa.Column("details", JSON_TYPE, nullable=False),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], name=op.f("fk_audit_events_actor_id_users")),
        sa.ForeignKeyConstraint(["target_id"], ["users.id"], name=op.f("fk_audit_events_target_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_events")),
    )
    op.create_index(op.f("ix_audit_events_created_at"), "audit_events", ["created_at"])

    op.execute("DELETE FROM personal_access_tokens")
    with op.batch_alter_table("personal_access_tokens") as batch:
        batch.drop_index("ix_personal_access_tokens_owner_username")
        batch.drop_column("owner_username")
        batch.add_column(sa.Column("owner_id", sa.Uuid(), nullable=False))
        batch.create_foreign_key(
            op.f("fk_personal_access_tokens_owner_id_users"), "users", ["owner_id"], ["id"]
        )
        batch.create_index(op.f("ix_personal_access_tokens_owner_id"), ["owner_id"])

    for table, column in AUTHORSHIP:
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column(column, sa.Uuid(), nullable=True))
            batch.create_foreign_key(op.f(f"fk_{table}_{column}_users"), "users", [column], ["id"])


def downgrade() -> None:
    for table, column in AUTHORSHIP:
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(op.f(f"fk_{table}_{column}_users"), type_="foreignkey")
            batch.drop_column(column)

    op.execute("DELETE FROM personal_access_tokens")
    with op.batch_alter_table("personal_access_tokens") as batch:
        batch.drop_index(op.f("ix_personal_access_tokens_owner_id"))
        batch.drop_constraint(op.f("fk_personal_access_tokens_owner_id_users"), type_="foreignkey")
        batch.drop_column("owner_id")
        batch.add_column(sa.Column("owner_username", sa.String(200), nullable=False))
        batch.create_index("ix_personal_access_tokens_owner_username", ["owner_username"])

    op.drop_index(op.f("ix_audit_events_created_at"), table_name="audit_events")
    op.drop_table("audit_events")
    op.drop_table("github_authorizations")
    op.drop_index(op.f("ix_sessions_user_id"), table_name="sessions")
    op.drop_table("sessions")
    op.drop_index("uq_users_root", table_name="users")
    op.drop_table("users")
