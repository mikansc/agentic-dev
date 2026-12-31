"""Global app settings (contracts/settings-api.md, feature 034 contracts/rest-api.md §4)."""

import uuid
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from app.models.enums import DEFAULT_COLUMNS, DEFAULT_FINAL_KEY, ProviderKind
from app.schemas.model_catalog import ModelRef

INSTANCE_NAME_MAX = 60


def advanceable_columns() -> list[str]:
    """Keys of the default columns that have a next column, so auto-advance applies (all but production).

    Applied by key to the columns every new board starts with (feature 026, research R17).
    """
    return [key for key, _name in DEFAULT_COLUMNS if key != DEFAULT_FINAL_KEY]


class AppSettingsRead(BaseModel):
    # Effective value: the saved name, or AGENTIC_APP_NAME when none is saved.
    instance_name: str
    # Always the advanceable columns, never production.
    new_project_auto_advance: dict[str, bool]
    # Optional default model for backend structured normalization (feature 034, FR-012).
    structured_output_model_id: uuid.UUID | None = None
    structured_output_model: ModelRef | None = None


class AppSettingsUpdate(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    instance_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=INSTANCE_NAME_MAX)
    ]
    new_project_auto_advance: dict[str, bool]
    structured_output_model_id: Annotated[uuid.UUID | None, Field(default=None, strict=False)] = None

    @model_validator(mode="before")
    @classmethod
    def _ignore_readonly_model_ref(cls, data: Any) -> Any:
        if isinstance(data, dict) and "structured_output_model" in data:
            return {k: v for k, v in data.items() if k != "structured_output_model"}
        return data

    @field_validator("new_project_auto_advance")
    @classmethod
    def _exactly_the_advanceable_columns(cls, value: dict[str, bool]) -> dict[str, bool]:
        expected = set(advanceable_columns())
        if set(value) != expected:
            raise ValueError(f"Must have exactly the columns {', '.join(sorted(expected))}")
        return value


class StructuredOutputTestRequest(BaseModel):
    """Body of `POST /api/v1/settings/structured-output/test` (`contracts/rest-api.md` §4)."""

    model_config = ConfigDict(extra="forbid")

    model_id: uuid.UUID


class StructuredOutputTestResult(BaseModel):
    """Response of `POST /api/v1/settings/structured-output/test` (`contracts/rest-api.md` §4)."""

    model_config = ConfigDict(from_attributes=True)

    ok: bool
    provider: ProviderKind
    model_identifier: str
    effective_mode: Literal["tools", "json", "md_json"]
    latency_ms: int
    input_tokens: int = 0
    output_tokens: int = 0
    error: str | None = None
