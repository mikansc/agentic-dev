import uuid

from sqlalchemy import ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.enums import FIXED_PHASES, PHASE_DESCRIPTION_MAX, PHASE_KEY_MAX, PHASE_NAME_MAX
from app.models.mixins import Timestamps, UUIDPrimaryKey


class DeliveryPhaseConfig(UUIDPrimaryKey, Timestamps, Base):
    """One phase of a project's delivery lifecycle (research R1).

    `key` never changes and is what deliveries, stages, pipelines and runs store; renaming only
    touches `name`. No FK points here, so the history of a removed phase survives it.
    """

    __tablename__ = "delivery_phases"
    # Explicit names: the "uq" naming convention only uses the first column, so both would clash.
    __table_args__ = (
        UniqueConstraint("project_id", "key", name="uq_delivery_phases_project_key"),
        UniqueConstraint("project_id", "position", name="uq_delivery_phases_project_position"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(PHASE_KEY_MAX))
    name: Mapped[str] = mapped_column(String(PHASE_NAME_MAX))
    # Short text shown on the phase card in Pipelines only (feature 023).
    description: Mapped[str | None] = mapped_column(String(PHASE_DESCRIPTION_MAX), nullable=True)
    position: Mapped[int] = mapped_column(Integer)

    @property
    def fixed(self) -> bool:
        """Task Breakdown and Execution: renamable, never removed or moved."""
        return self.key in FIXED_PHASES
