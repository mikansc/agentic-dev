import uuid
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, SmallInteger, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import Timestamps
from app.models.types import JSONType

SINGLETON_ID = 1


class AppSettings(Timestamps, Base):
    """The instance-wide settings (ADR-0006): always exactly one row, id = 1."""

    __tablename__ = "app_settings"
    __table_args__ = (CheckConstraint("id = 1", name="singleton"),)

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, default=SINGLETON_ID)
    # None = follow AGENTIC_APP_NAME.
    instance_name: Mapped[str | None] = mapped_column(String(60))
    # {column: bool} copied into each new project's column configs; missing columns are false.
    new_project_auto_advance: Mapped[dict[str, Any]] = mapped_column(
        JSONType, default=dict, server_default=text("'{}'")
    )
    structured_output_model_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("model_catalog.id", ondelete="SET NULL"), nullable=True, default=None
    )
