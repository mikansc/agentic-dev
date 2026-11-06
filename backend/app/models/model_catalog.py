import uuid
from decimal import Decimal

from sqlalchemy import ForeignKey, Numeric, String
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
    # The provider profile the model runs against; null runs on the CLI's own login. RESTRICT: a profile in use is not deleted.
    provider_profile_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("provider_profiles.id", ondelete="RESTRICT"), default=None, index=True
    )
    # USD per million tokens, set by hand for models whose cost the CLI does not report.
    input_price_per_mtok: Mapped[Decimal | None] = mapped_column(Numeric(14, 6), default=None)
    output_price_per_mtok: Mapped[Decimal | None] = mapped_column(Numeric(14, 6), default=None)
