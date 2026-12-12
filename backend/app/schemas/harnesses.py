from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator

from app.models.enums import EffortLevel, ModelHarness, ProviderKind


class HarnessRead(BaseModel):
    """Metadata and validation policy of a registered execution harness."""

    model_config = ConfigDict(from_attributes=True)

    id: ModelHarness
    label: str
    description: str
    kind: Literal["cli", "api"]
    profile_policy: Literal["none", "optional", "required"]
    allowed_providers: list[ProviderKind] | None
    supports_structured_output: bool
    effort_levels: list[EffortLevel]

    @field_validator("allowed_providers", mode="before")
    @classmethod
    def _sort_allowed_providers(
        cls, value: frozenset[ProviderKind] | set[ProviderKind] | list[ProviderKind] | None
    ) -> list[ProviderKind] | None:
        if value is None:
            return None
        return sorted(value, key=lambda provider: provider.value)
