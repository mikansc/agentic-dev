"""Convention gate for input schemas (issue #432): required text must not accept blank strings.

A `str` field with `min_length>=1` lets `"   "` through, because the length check runs before any
strip. Such a field needs `StringConstraints(strip_whitespace=True)` (e.g. `NonEmptyStr`) or a
`@field_validator` that rejects blank values. See `.agents/rules/backend-schemas.md`.
"""

import importlib
import pkgutil
from typing import Annotated, Any

import annotated_types
import pytest
from pydantic import BaseModel, Field, StringConstraints, ValidationError, field_validator

from app import schemas

# Modules without request bodies: server-to-client messages and usage read models.
EXCLUDED_MODULES = {"ws_messages", "usage"}
# `<module>.<Model>.<field>` entries (without the `app.schemas.` prefix, e.g. `epic.EpicCreate.title`)
# that may keep min_length without rejecting blanks; each needs a justification. An entry that is no
# longer an offender fails `test_allowlist_has_no_stale_entries`.
ALLOWLIST: set[str] = set()


def _input_models() -> list[type[BaseModel]]:
    models: dict[str, type[BaseModel]] = {}
    for modinfo in pkgutil.iter_modules(schemas.__path__):
        if modinfo.name in EXCLUDED_MODULES:
            continue
        module = importlib.import_module(f"app.schemas.{modinfo.name}")
        for obj in vars(module).values():
            if (
                isinstance(obj, type)
                and issubclass(obj, BaseModel)
                and obj is not BaseModel
                and obj.__module__ == module.__name__
                and not obj.__name__.endswith("Read")
            ):
                models[f"{obj.__module__}.{obj.__name__}"] = obj
    return [models[key] for key in sorted(models)]


def _has_min_len(metadata: list[Any]) -> bool:
    for item in metadata:
        if isinstance(item, annotated_types.MinLen) and item.min_length >= 1:
            return True
        if isinstance(item, StringConstraints) and (item.min_length or 0) >= 1:
            return True
    return False


def _has_strip_whitespace(metadata: list[Any]) -> bool:
    return any(isinstance(item, StringConstraints) and item.strip_whitespace for item in metadata)


def _has_field_validator(model: type[BaseModel], field_name: str) -> bool:
    for decorator in model.__pydantic_decorators__.field_validators.values():
        fields = decorator.info.fields
        if "*" in fields or field_name in fields:
            return True
    return False


def _rejects_blank(model: type[BaseModel], field_name: str) -> bool:
    """True when assigning `"   "` to the field raises: a validator that does not reject is no guard."""
    try:
        model.__pydantic_validator__.validate_assignment(model.model_construct(), field_name, "   ")
    except ValidationError:
        return True
    return False


def find_blank_string_offenders(models: list[type[BaseModel]]) -> list[str]:
    """`Module.Model.field` of every str field with min_length>=1 that still accepts a blank string."""
    offenders: list[str] = []
    for model in models:
        for field_name, field_info in model.model_fields.items():
            metadata = list(field_info.metadata)
            if field_info.annotation not in (str, str | None) or not _has_min_len(metadata):
                continue
            if _has_strip_whitespace(metadata):
                continue
            if _has_field_validator(model, field_name) and _rejects_blank(model, field_name):
                continue
            offenders.append(f"{model.__module__}.{model.__name__}.{field_name}")
    return offenders


def test_input_schemas_with_min_length_reject_blank_strings() -> None:
    offenders = [
        name
        for name in find_blank_string_offenders(_input_models())
        if name.removeprefix("app.schemas.") not in ALLOWLIST
    ]
    assert offenders == [], (
        "Input schema fields with min_length>=1 must use StringConstraints(strip_whitespace=True) "
        f"(e.g. NonEmptyStr) or a @field_validator that rejects blank values: {offenders}"
    )


def test_allowlist_has_no_stale_entries() -> None:
    current = {name.removeprefix("app.schemas.") for name in find_blank_string_offenders(_input_models())}
    assert ALLOWLIST <= current, f"stale or misspelled ALLOWLIST entries: {sorted(ALLOWLIST - current)}"


def test_gate_scans_input_models() -> None:
    names = {f"{m.__module__}.{m.__name__}" for m in _input_models()}
    assert {"app.schemas.epic.EpicCreate", "app.schemas.project.ProjectCreate"} <= names


class _Bare(BaseModel):
    title: str = Field(min_length=1)


class _BareOptional(BaseModel):
    title: str | None = Field(default=None, min_length=1)


class _Stripped(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class _Validated(BaseModel):
    title: str = Field(min_length=1)

    @field_validator("title")
    @classmethod
    def _check(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("blank")
        return value


class _NonRejectingValidator(BaseModel):
    title: str = Field(min_length=1)

    @field_validator("title")
    @classmethod
    def _check(cls, value: str) -> str:
        return value.upper()


class _BeforeNonRejecting(BaseModel):
    title: str = Field(min_length=1)

    @field_validator("title", mode="before")
    @classmethod
    def _check(cls, value: object) -> object:
        return value


class _NoMinLength(BaseModel):
    title: str = ""


@pytest.mark.parametrize(
    ("model", "offends"),
    [
        (_Bare, True),
        (_BareOptional, True),
        (_Stripped, False),
        (_Validated, False),
        (_NonRejectingValidator, True),
        (_BeforeNonRejecting, True),
        (_NoMinLength, False),
    ],
)
def test_gate_detects_blank_string_offenders(model: type[BaseModel], offends: bool) -> None:
    assert bool(find_blank_string_offenders([model])) is offends
