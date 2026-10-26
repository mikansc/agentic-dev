import uuid
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Index, String, false, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.enums import UserRole, UserStatus
from app.models.mixins import Timestamps, UUIDPrimaryKey
from app.models.types import str_enum


class User(UUIDPrimaryKey, Timestamps, Base):
    """A person allowed into the instance, pre-registered by email by an admin (ADR-0009).

    The GitHub account is linked on the first login (`github_id`) and identifies the user from then on.
    Users are never deleted, so authorship and the audit trail keep pointing at them.
    """

    __tablename__ = "users"
    __table_args__ = (
        # At most one root administrator (FR-006).
        Index(
            "uq_users_root",
            "is_root",
            unique=True,
            postgresql_where=text("is_root"),
            sqlite_where=text("is_root"),
        ),
    )

    # Stored lowercased and trimmed; editable only while pending (FR-019a).
    email: Mapped[str] = mapped_column(String(320), unique=True)
    github_id: Mapped[int | None] = mapped_column(BigInteger, unique=True, default=None)
    # Refreshed from GitHub on every login.
    github_login: Mapped[str | None] = mapped_column(String(100), default=None)
    name: Mapped[str | None] = mapped_column(String(200), default=None)
    avatar_url: Mapped[str | None] = mapped_column(String(500), default=None)
    role: Mapped[UserRole] = mapped_column(str_enum(UserRole))
    status: Mapped[UserStatus] = mapped_column(str_enum(UserStatus), default=UserStatus.PENDING)
    is_root: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    invited_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), default=None)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
