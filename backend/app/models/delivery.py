import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import DeliveryPhase, StageStatus
from app.models.mixins import Timestamps, UUIDPrimaryKey
from app.models.types import JSONType, str_enum

if TYPE_CHECKING:
    from app.models.project import Project
    from app.models.task_card import TaskCard


class Delivery(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "deliveries"

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    objective: Mapped[str] = mapped_column(Text, default="")
    phase: Mapped[DeliveryPhase] = mapped_column(str_enum(DeliveryPhase), default=DeliveryPhase.DISCOVERY)

    project: Mapped["Project"] = relationship(back_populates="deliveries")
    stages: Mapped[list["DeliveryStageData"]] = relationship(
        back_populates="delivery", cascade="all, delete-orphan", order_by="DeliveryStageData.created_at"
    )
    cards: Mapped[list["TaskCard"]] = relationship(back_populates="delivery", cascade="all, delete-orphan")


class DeliveryStageData(UUIDPrimaryKey, Timestamps, Base):
    """Artifact produced in one refinement phase (discovery notes, studies, ADR, task list)."""

    __tablename__ = "delivery_stage_data"
    __table_args__ = (UniqueConstraint("delivery_id", "phase"),)

    delivery_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("deliveries.id", ondelete="CASCADE"), index=True)
    phase: Mapped[DeliveryPhase] = mapped_column(str_enum(DeliveryPhase))
    status: Mapped[StageStatus] = mapped_column(str_enum(StageStatus), default=StageStatus.DRAFT)
    content: Mapped[str] = mapped_column(Text, default="")
    # Structured artifacts, e.g. {"tasks": [{"title", "description"}]} for the task breakdown.
    artifacts: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)

    delivery: Mapped[Delivery] = relationship(back_populates="stages")
