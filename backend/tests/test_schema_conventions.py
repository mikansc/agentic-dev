"""Convention gate for input schemas (issue #432): required text must not accept blank strings.

A `str` field with `min_length>=1` lets `"   "` through, because the length check runs before any
strip. Such a field needs `StringConstraints(strip_whitespace=True)` (e.g. `NonEmptyStr`) or a
`@field_validator` that rejects blank values. See `.agents/rules/backend-schemas.md`.

It also gates response models (issue #612): a response model must not reach a model bound to
`contracts/context-limits.json`, because that would revalidate persisted JSON against today's limits on read.
"""

import ast
import importlib
import inspect
import pkgutil
import typing
from typing import Annotated, Any

import annotated_types
import pytest
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field, StringConstraints, ValidationError, field_validator

from app import schemas
from app.main import app
from app.schemas.context_manifest import ContextExtra, ContextManifest, ContextProduce, ContextRead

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


# --- Response models (issue #612) ---------------------------------------------------------------------------
# Models validated with the limits of `contracts/context-limits.json`. A module that imports
# `app.core.context_limits` directly is also contract-bound (see `_is_contract_bound`).
CONTRACT_BOUND_MODELS: set[type[BaseModel]] = {
    ContextManifest,
    ContextRead,
    ContextProduce,
    ContextExtra,
}
# `<module>.<Model>.<field>` -> justification, for response fields that may use a contract-bound model.
# Empty on purpose: persisted JSON must be returned as `dict[str, Any] | None`. A stale entry fails
# `test_response_allowlist_has_no_stale_entries`.
RESPONSE_ALLOWLIST: dict[str, str] = {}


def _imports_context_limits(module_name: str) -> bool:
    module = importlib.import_module(module_name)
    tree = ast.parse(inspect.getsource(module))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.module == "app.core.context_limits" or (
                node.module == "app.core" and any(a.name == "context_limits" for a in node.names)
            ):
                return True
        elif isinstance(node, ast.Import) and any(a.name == "app.core.context_limits" for a in node.names):
            return True
    return False


def _is_contract_bound(model: type[BaseModel]) -> bool:
    return model in CONTRACT_BOUND_MODELS or _imports_context_limits(model.__module__)


def _annotation_models(annotation: Any) -> list[type[BaseModel]]:
    """Models named by an annotation, unwrapping unions, generics and `Annotated`."""
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return [annotation]
    found: list[type[BaseModel]] = []
    for arg in typing.get_args(annotation):
        found += _annotation_models(arg)
    return found


def find_response_offenders(response_models: list[Any]) -> list[str]:
    """`<module>.<Model>.<field>` of every non-bound model that reaches a contract-bound one (or `<route>`)."""
    offenders: set[str] = set()
    seen: set[type[BaseModel]] = set()

    def visit(model: type[BaseModel]) -> None:
        if model in seen:
            return
        seen.add(model)
        for base in model.__mro__[1:]:
            if isinstance(base, type) and issubclass(base, BaseModel) and base is not BaseModel:
                visit(base)
        for name, field in model.model_fields.items():
            for inner in _annotation_models(field.annotation):
                if _is_contract_bound(inner) and not _is_contract_bound(model):
                    offenders.add(f"{model.__module__.removeprefix('app.schemas.')}.{model.__name__}.{name}")
                visit(inner)

    for annotation in response_models:
        for model in _annotation_models(annotation):
            if _is_contract_bound(model):
                offenders.add(f"<route>.{model.__module__.removeprefix('app.schemas.')}.{model.__name__}")
            visit(model)
    return sorted(offenders)


def _api_routes(routes: list[Any]) -> list[APIRoute]:
    """Flattens `app.routes`: recent FastAPI wraps included routers in `_IncludedRouter` (`original_router`)."""
    found: list[APIRoute] = []
    for route in routes:
        if isinstance(route, APIRoute):
            found.append(route)
        elif (nested := getattr(route, "original_router", None)) is not None:
            found += _api_routes(list(nested.routes))
    return found


def _route_response_models() -> list[Any]:
    return [r.response_model for r in _api_routes(list(app.routes)) if r.response_model is not None]


def test_response_models_do_not_revalidate_contract_bound_json() -> None:
    offenders = [o for o in find_response_offenders(_route_response_models()) if o not in RESPONSE_ALLOWLIST]
    assert offenders == [], (
        "Response models must not use models bound to contracts/context-limits.json (reading would revalidate "
        f"persisted JSON with today's limits); type the field as dict[str, Any] | None: {offenders}"
    )


def test_response_allowlist_has_no_stale_entries() -> None:
    current = set(find_response_offenders(_route_response_models()))
    assert set(RESPONSE_ALLOWLIST) <= current, f"stale RESPONSE_ALLOWLIST entries: {sorted(set(RESPONSE_ALLOWLIST) - current)}"
    assert all(why.strip() for why in RESPONSE_ALLOWLIST.values()), "RESPONSE_ALLOWLIST entries need a justification"


def test_response_gate_scans_included_routers() -> None:
    assert len(_api_routes(list(app.routes))) > 50


def test_response_gate_scans_agent_models() -> None:
    from app.schemas.agents import AgentDetail, AgentRead

    reached: set[type[BaseModel]] = set()
    for annotation in _route_response_models():
        reached.update(_annotation_models(annotation))
    assert {AgentRead, AgentDetail} & reached, "AgentRead/AgentDetail are no longer reachable from any route"


class _ManifestRegression(BaseModel):
    context_manifest: ContextManifest | None = None


class _ManifestListRegression(BaseModel):
    items: list[ContextRead] = []


class _Wrapper(BaseModel):
    inner: _ManifestRegression


class _SafeRead(BaseModel):
    context_manifest: dict[str, Any] | None = None


@pytest.mark.parametrize(
    ("annotation", "offends"),
    [
        (_ManifestRegression, True),
        (_ManifestListRegression, True),
        (_Wrapper, True),
        (list[_ManifestRegression], True),
        (_SafeRead, False),
        (list[_SafeRead], False),
        (ContextManifest, True),
    ],
)
def test_response_gate_detects_contract_bound_models(annotation: Any, offends: bool) -> None:
    assert bool(find_response_offenders([annotation])) is offends


def test_response_gate_flags_module_importing_context_limits() -> None:
    assert _imports_context_limits("app.schemas.context_manifest")
    assert not _imports_context_limits("app.schemas.agents")
