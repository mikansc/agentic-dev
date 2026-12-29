"""Context manifest of an agent (epic 04edd5a0, D1): what it reads and what it delivers on Kanban cards.

A versioned JSON document stored in `agents.context_manifest`. The numeric ceilings come from
`contracts/context-limits.json` (D2), shared with the agent form.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.context_limits import get_limits

DefaultField = Literal["summary", "decisions", "pending", "risks", "refs"]
DEFAULT_FIELDS: tuple[DefaultField, ...] = ("summary", "decisions", "pending", "risks", "refs")
EXTRA_DESCRIPTION_MAX = 200
READ_EXTRAS_MAX = 32

_LIMITS = get_limits()


def _key(value: str) -> str:
    if not _LIMITS.key_min_length <= len(value) <= _LIMITS.key_max_length:
        raise ValueError(f"key must have {_LIMITS.key_min_length} to {_LIMITS.key_max_length} characters")
    if not _LIMITS.key_re.match(value):
        raise ValueError(f"key must match {_LIMITS.key_pattern}")
    if value in DEFAULT_FIELDS:
        raise ValueError("key must not reuse the name of a default field")
    return value


def _unique_fields(fields: list[DefaultField]) -> list[DefaultField]:
    if len(set(fields)) != len(fields):
        raise ValueError("default fields must not repeat")
    return [f for f in DEFAULT_FIELDS if f in fields]


class ContextExtra(BaseModel):
    """A free field the agent delivers: `key`, a short description and the ceiling of its text."""

    model_config = ConfigDict(extra="forbid")

    key: str
    description: str = Field(default="", max_length=EXTRA_DESCRIPTION_MAX)
    max_chars: int = Field(default=_LIMITS.extra_max_chars_default, strict=True)

    @field_validator("key")
    @classmethod
    def _check_key(cls, value: str) -> str:
        return _key(value)

    @field_validator("description")
    @classmethod
    def _strip_description(cls, value: str) -> str:
        return value.strip()

    @field_validator("max_chars")
    @classmethod
    def _check_max_chars(cls, value: int) -> int:
        if not _LIMITS.extra_max_chars_min <= value <= _LIMITS.extra_max_chars_max:
            raise ValueError(
                f"max_chars must be between {_LIMITS.extra_max_chars_min} and {_LIMITS.extra_max_chars_max}"
            )
        return value


class ContextRead(BaseModel):
    """What the agent receives: the card, the epic, the scope, default handoff fields and subscribed extras."""

    model_config = ConfigDict(extra="forbid")

    card: bool = True
    epic: bool = True
    scope: bool = False
    # Which agents' handoffs feed the default fields: every producer of the card, or only the agent right before
    # in the column chain (epic 04edd5a0, D10/D11).
    source: Literal["all_producers", "previous_step"] = "all_producers"
    default_fields: list[DefaultField] = Field(default_factory=lambda: list(DEFAULT_FIELDS))
    # Keys of extras of other agents this one subscribes to.
    extras: list[str] = Field(default_factory=list, max_length=READ_EXTRAS_MAX)

    @field_validator("default_fields")
    @classmethod
    def _check_fields(cls, value: list[DefaultField]) -> list[DefaultField]:
        return _unique_fields(value)

    @field_validator("extras")
    @classmethod
    def _check_extras(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("subscribed extras must not repeat")
        return [_key(k) for k in value]


class ContextProduce(BaseModel):
    """What the agent delivers: default handoff fields and its own extras."""

    model_config = ConfigDict(extra="forbid")

    default_fields: list[DefaultField] = Field(default_factory=lambda: list(DEFAULT_FIELDS))
    extras: list[ContextExtra] = Field(default_factory=list, max_length=_LIMITS.extra_max_count)

    @field_validator("default_fields")
    @classmethod
    def _check_fields(cls, value: list[DefaultField]) -> list[DefaultField]:
        return _unique_fields(value)

    @model_validator(mode="after")
    def _check_extras(self) -> "ContextProduce":
        keys = [e.key for e in self.extras]
        if len(set(keys)) != len(keys):
            raise ValueError("extra keys must be unique per agent")
        if sum(e.max_chars for e in self.extras) > _LIMITS.extras_total_max_chars:
            raise ValueError(f"extras may total at most {_LIMITS.extras_total_max_chars} characters")
        return self


class ContextManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    read: ContextRead = Field(default_factory=ContextRead)
    # `None` means the agent delivers no handoff (the default of a new agent, RF-02).
    produce: ContextProduce | None = None


def default_manifest() -> dict[str, Any]:
    """The RF-02 default as stored JSON: reads card, epic and every default field of all producers; no produce."""
    return ContextManifest().model_dump(mode="json")
