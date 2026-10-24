import uuid
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import KanbanColumn
from app.models.mixins import Timestamps, UUIDPrimaryKey
from app.models.types import str_enum

if TYPE_CHECKING:
    from app.models.project import Project


class ColumnConfig(UUIDPrimaryKey, Timestamps, Base):
    """Auto-advance flag for one Kanban column of a project (its agents live in `pipeline_steps`)."""

    __tablename__ = "column_configs"
    __table_args__ = (UniqueConstraint("project_id", "column"),)

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    column: Mapped[KanbanColumn] = mapped_column(str_enum(KanbanColumn))
    auto_advance: Mapped[bool] = mapped_column(Boolean, default=False)

    project: Mapped["Project"] = relationship(back_populates="column_configs")
