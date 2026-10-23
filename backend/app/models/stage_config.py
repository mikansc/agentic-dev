import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import DeliveryPhase, KanbanColumn
from app.models.mixins import Timestamps, UUIDPrimaryKey
from app.models.types import JSONType, str_enum

if TYPE_CHECKING:
    from app.models.project import Project


class StageConfig(UUIDPrimaryKey, Timestamps, Base):
    """Ordered agent pipeline for one delivery phase of a project."""

    __tablename__ = "stage_configs"
    __table_args__ = (UniqueConstraint("project_id", "phase"),)

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    phase: Mapped[DeliveryPhase] = mapped_column(str_enum(DeliveryPhase))
    # [{"name", "model", "prompt", "skills": [...], "command"?}] — list order is execution order.
    agents: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list)

    project: Mapped["Project"] = relationship(back_populates="stage_configs")


class ColumnConfig(UUIDPrimaryKey, Timestamps, Base):
    """Ordered agent pipeline and auto-advance flag for one Kanban column of a project."""

    __tablename__ = "column_configs"
    __table_args__ = (UniqueConstraint("project_id", "column"),)

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    column: Mapped[KanbanColumn] = mapped_column(str_enum(KanbanColumn))
    agents: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list)
    auto_advance: Mapped[bool] = mapped_column(Boolean, default=False)

    project: Mapped["Project"] = relationship(back_populates="column_configs")
