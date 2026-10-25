"""Global app settings (contracts/settings-api.md)."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator

from app.models.enums import KanbanColumn

INSTANCE_NAME_MAX = 60


def advanceable_columns() -> list[KanbanColumn]:
    """Columns that have a next column, so auto-advance applies (every one but production)."""
    return [c for c in KanbanColumn if c.next() is not None]


class AppSettingsRead(BaseModel):
    # Effective value: the saved name, or AGENTIC_APP_NAME when none is saved.
    instance_name: str
    # Always the advanceable columns, never production.
    new_project_auto_advance: dict[KanbanColumn, bool]


class AppSettingsUpdate(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    instance_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=INSTANCE_NAME_MAX)
    ]
    new_project_auto_advance: dict[str, bool]

    @field_validator("new_project_auto_advance")
    @classmethod
    def _exactly_the_advanceable_columns(cls, value: dict[str, bool]) -> dict[str, bool]:
        expected = {c.value for c in advanceable_columns()}
        if set(value) != expected:
            raise ValueError(f"Must have exactly the columns {', '.join(sorted(expected))}")
        return value
