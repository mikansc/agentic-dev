"""Global app settings (contracts/settings-api.md)."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator

from app.models.enums import DEFAULT_COLUMNS, FINAL_KEY

INSTANCE_NAME_MAX = 60


def advanceable_columns() -> list[str]:
    """Keys of the default columns that have a next column, so auto-advance applies (all but production).

    Applied by key to the columns every new board starts with (feature 026, research R17).
    """
    return [key for key, _name in DEFAULT_COLUMNS if key != FINAL_KEY]


class AppSettingsRead(BaseModel):
    # Effective value: the saved name, or AGENTIC_APP_NAME when none is saved.
    instance_name: str
    # Always the advanceable columns, never production.
    new_project_auto_advance: dict[str, bool]


class AppSettingsUpdate(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    instance_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=INSTANCE_NAME_MAX)
    ]
    new_project_auto_advance: dict[str, bool]

    @field_validator("new_project_auto_advance")
    @classmethod
    def _exactly_the_advanceable_columns(cls, value: dict[str, bool]) -> dict[str, bool]:
        expected = set(advanceable_columns())
        if set(value) != expected:
            raise ValueError(f"Must have exactly the columns {', '.join(sorted(expected))}")
        return value
