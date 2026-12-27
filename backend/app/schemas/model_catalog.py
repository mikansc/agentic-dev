import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator

from app.core.harnesses import get_harness
from app.models.enums import EffortLevel, InstructorMode, ModelHarness

IDENTIFIER_MAX = 200

# USD per million tokens: non-negative, finite, and the precision of the COST type (Numeric(14, 6)).
Price = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=6, allow_inf_nan=False)]


# Not shared with app.schemas.agents, which imports this module.
def _strip_required(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("must not be blank")
    return value


def validate_identifier(value: str) -> str:
    """The identifier the runner passes to the CLI as is: trimmed, no whitespace or control characters, no leading `-`."""
    value = value.strip()
    if not value:
        raise ValueError("must not be blank")
    if len(value) > IDENTIFIER_MAX:
        raise ValueError(f"must have at most {IDENTIFIER_MAX} characters")
    if any(ch.isspace() or not ch.isprintable() for ch in value):
        raise ValueError("must not contain spaces or control characters")
    if value.startswith("-"):
        raise ValueError("must not start with '-'")
    return value


class ModelCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(max_length=200)
    identifier: str
    # Execution harness from `HARNESS_REGISTRY` (`claude`, `agy`, `litellm`, ...).
    harness: ModelHarness = ModelHarness.CLAUDE
    instructor_mode: InstructorMode = InstructorMode.AUTO
    # The profile the model runs against; policy depends on the harness (`none`, `optional`, `required`).
    provider_profile_id: uuid.UUID | None = Field(default=None, validate_default=True)
    # Both or neither: a half-priced model would price one side of its usage as zero.
    input_price_per_mtok: Price | None = None
    output_price_per_mtok: Price | None = None
    # Validated and normalized by the service against the harness registry (D3); [] disables effort.
    available_efforts: list[str] = Field(default_factory=list)

    @field_validator("provider_profile_id")
    @classmethod
    def _validate_profile_policy(
        cls, value: uuid.UUID | None, info: ValidationInfo
    ) -> uuid.UUID | None:
        harness = info.data.get("harness")
        if harness is None:
            return value
        spec = get_harness(harness)
        if spec.profile_policy == "required" and value is None:
            raise ValueError("provider profile is required for this harness")
        if spec.profile_policy == "none" and value is not None:
            raise ValueError("this harness does not accept a provider profile")
        return value

    @model_validator(mode="after")
    def _prices_in_pair(self) -> "ModelCreate":
        if (self.input_price_per_mtok is None) != (self.output_price_per_mtok is None):
            raise ValueError("input and output prices must be set together")
        return self

    strip_title = field_validator("title")(_strip_required)
    check_identifier = field_validator("identifier")(validate_identifier)


class ModelUpdate(BaseModel):
    """Partial update: only the fields sent are changed (`harness` is immutable after creation)."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=200)
    identifier: str | None = None
    instructor_mode: InstructorMode | None = None
    # These three accept an explicit null to clear them (profile and prices); the others ignore null.
    provider_profile_id: uuid.UUID | None = None
    input_price_per_mtok: Price | None = None
    output_price_per_mtok: Price | None = None
    # null keeps the current list; [] clears it (D13).
    available_efforts: list[str] | None = None

    @model_validator(mode="after")
    def _prices_in_pair(self) -> "ModelUpdate":
        sent = {"input_price_per_mtok", "output_price_per_mtok"} & self.model_fields_set
        if sent and (len(sent) == 1 or (self.input_price_per_mtok is None) != (self.output_price_per_mtok is None)):
            raise ValueError("input and output prices must be sent together, both set or both null")
        return self

    @field_validator("title")
    @classmethod
    def _title(cls, value: str | None) -> str | None:
        return None if value is None else _strip_required(value)

    @field_validator("identifier")
    @classmethod
    def _identifier(cls, value: str | None) -> str | None:
        return None if value is None else validate_identifier(value)


class ModelRef(BaseModel):
    """The model of an agent as its readers see it."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    identifier: str
    harness: ModelHarness = ModelHarness.CLAUDE
    # [] means the model accepts no effort level (RF-07).
    available_efforts: list[EffortLevel] = Field(default_factory=list)


class ModelRead(ModelRef):
    harness: ModelHarness
    instructor_mode: InstructorMode = InstructorMode.AUTO
    # Name only: the URL and the token stay behind `settings.manage` (D10).
    provider_profile_id: uuid.UUID | None = None
    provider_profile_name: str | None = None
    # Decimals travel as strings in the JSON.
    input_price_per_mtok: Decimal | None = None
    output_price_per_mtok: Decimal | None = None
    # Distinct agents (of any project) linked to the model, as primary or fallback.
    usage_count: int = 0
    used_in_settings: bool = False
    # Agents whose effort or fallback effort was cleared by this edit; only a PATCH reports a count (D4).
    adjusted_agents: int = 0
    created_at: datetime
    updated_at: datetime


class ModelUsage(BaseModel):
    """One link of an agent to a model: as its main model (`primary`) or as its fallback (epic f80aaa16, D6)."""

    project_id: uuid.UUID | None
    project_name: str | None
    agent_id: uuid.UUID
    agent_name: str
    role: Literal["primary", "fallback"] = "primary"
