import uuid

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import Timestamps


class UserGitHubPat(Timestamps, Base):
    """A user's personal GitHub token, Fernet-encrypted, for actions on their own account (D2).

    Kept apart from `github_authorizations` so the App's OAuth refresh never touches it. The value is
    write-only: the API reads only the metadata below. `scopes` holds the classic token scopes,
    comma-separated; a fine-grained token has none.
    """

    __tablename__ = "user_github_pats"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    # The API field is `token_enc`; migration 0039 named the column `token_encrypted`.
    token_enc: Mapped[str] = mapped_column("token_encrypted", Text)
    token_type: Mapped[str] = mapped_column(String(20), default="classic", server_default="classic")
    github_login: Mapped[str | None] = mapped_column(String(100), default=None)
    scopes: Mapped[str | None] = mapped_column(String(200), default=None)
