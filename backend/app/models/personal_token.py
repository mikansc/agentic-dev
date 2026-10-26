from datetime import datetime

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.enums import TokenScope
from app.models.mixins import Timestamps, UUIDPrimaryKey
from app.models.types import str_enum


class PersonalAccessToken(UUIDPrimaryKey, Timestamps, Base):
    """A user's credential for API clients such as the MCP server (ADR-0007).

    Only a SHA-256 hash is stored; the plaintext is returned once, at creation. Revoking keeps
    the row (revoked_at) so the last use stays visible.
    """

    __tablename__ = "personal_access_tokens"

    # The login that issued it (CurrentUser.username); there is no users table.
    owner_username: Mapped[str] = mapped_column(String(200), index=True)
    name: Mapped[str] = mapped_column(String(100))
    scope: Mapped[TokenScope] = mapped_column(str_enum(TokenScope))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    token_prefix: Mapped[str] = mapped_column(String(20))
    # None = never expires.
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
