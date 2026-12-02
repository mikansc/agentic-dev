import uuid
from decimal import Decimal

from sqlalchemy import ForeignKey, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.enums import InstructorMode, ModelHarness
from app.models.mixins import Timestamps, UUIDPrimaryKey


class ModelCatalogEntry(UUIDPrimaryKey, Timestamps, Base):
    """A model of the instance catalog, shared by every project; agents reference it by `Agent.model_id`."""

    __tablename__ = "model_catalog"
    __table_args__ = (UniqueConstraint("harness", "identifier", name="uq_model_catalog_harness_identifier"),)

    title: Mapped[str] = mapped_column(String(200), unique=True)
    # What the runner passes to the CLI; unique per harness so the same identifier can exist across harnesses.
    identifier: Mapped[str] = mapped_column(String(200))
    # Declarative harness id (`claude`, `agy`, `litellm`, ...); immutable after creation.
    harness: Mapped[str] = mapped_column(String(40), default=ModelHarness.CLAUDE)
    instructor_mode: Mapped[str] = mapped_column(String(20), default=InstructorMode.AUTO, server_default="auto")
    # The provider profile the model runs against; null runs on the CLI's own login. RESTRICT: a profile in use is not deleted.
    provider_profile_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("provider_profiles.id", ondelete="RESTRICT"), default=None, index=True
    )
    # USD per million tokens, set by hand for models whose cost the CLI does not report.
    input_price_per_mtok: Mapped[Decimal | None] = mapped_column(Numeric(14, 6), default=None)
    output_price_per_mtok: Mapped[Decimal | None] = mapped_column(Numeric(14, 6), default=None)
