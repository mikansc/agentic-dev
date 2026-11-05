from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import Timestamps, UUIDPrimaryKey


class ModelCatalogEntry(UUIDPrimaryKey, Timestamps, Base):
    """A model of the instance catalog, shared by every project; agents reference it by `Agent.model_id`."""

    __tablename__ = "model_catalog"

    title: Mapped[str] = mapped_column(String(200), unique=True)
    # What the runner passes to the CLI; unique so the same model is not listed twice.
    identifier: Mapped[str] = mapped_column(String(200), unique=True)
    # Only `claude` exists today; the API accepts nothing else and the runner never receives it.
    harness: Mapped[str] = mapped_column(String(40), default="claude")
