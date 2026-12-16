from sqlalchemy import Boolean, String, Text, false
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import Timestamps, UUIDPrimaryKey
from app.models.types import JSONType


class RepoTemplate(UUIDPrimaryKey, Timestamps, Base):
    """Global repository template catalog entry (D1)."""

    __tablename__ = "repo_templates"

    name: Mapped[str] = mapped_column(String(200), unique=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    definition: Mapped[dict[str, object]] = mapped_column(JSONType)
