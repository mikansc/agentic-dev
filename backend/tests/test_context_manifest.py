import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.context_limits import LIMITS_PATH, ContextLimitsError, get_limits, parse_limits
from app.schemas.context_manifest import ContextManifest, default_manifest


def _raw() -> dict:
    return json.loads(LIMITS_PATH.read_text(encoding="utf-8"))


def _extra(key: str = "plan", **kw) -> dict:
    return {"key": key, **kw}


def _manifest(extras: list[dict] | None = None, **read) -> dict:
    return {"schema_version": 1, "read": read, "produce": {"extras": extras or []}}


def test_limits_come_from_the_shared_contract():
    limits = get_limits()
    raw = _raw()
    assert limits.extra_max_chars_max == raw["extra"]["max_chars"]["max"] == 6000
    assert limits.extra_max_chars_default == 2000
    assert limits.extra_max_count == 8
    assert (limits.key_min_length, limits.key_max_length) == (2, 40)
    assert limits.extras_total_max_chars == 24000


@pytest.mark.parametrize(
    "mutate",
    [
        lambda r: r.update(unknown=1),
        lambda r: r["extra"]["max_chars"].update(default=7000),
        lambda r: r["extra"].pop("max_count"),
        lambda r: r["extra"]["key"].update(pattern="("),
        lambda r: r["delivery"].update(extras_total_max_chars=10),
        lambda r: r.update(schema_version=2),
    ],
)
def test_invalid_limits_file_fails_the_load(mutate):
    raw = _raw()
    mutate(raw)
    with pytest.raises(ContextLimitsError):
        parse_limits(raw)


def test_default_manifest_reads_card_epic_and_all_default_fields_without_produce():
    manifest = ContextManifest.model_validate(default_manifest())
    assert manifest.schema_version == 1
    assert (manifest.read.card, manifest.read.epic, manifest.read.scope) == (True, True, False)
    assert manifest.read.source == "all_producers"
    assert manifest.read.default_fields == ["summary", "decisions", "pending", "risks", "refs"]
    assert manifest.produce is None


def test_extra_defaults_to_the_contract_max_chars():
    manifest = ContextManifest.model_validate(_manifest([_extra()]))
    assert manifest.produce is not None and manifest.produce.extras[0].max_chars == 2000


@pytest.mark.parametrize("key", ["Plan", "1plan", "p", "a" * 41, "with-dash", "summary"])
def test_invalid_keys_are_rejected(key):
    with pytest.raises(ValidationError):
        ContextManifest.model_validate(_manifest([_extra(key)]))


def test_key_bounds_are_accepted():
    ContextManifest.model_validate(_manifest([_extra("ab"), _extra("a" * 40)]))


def test_duplicate_keys_are_rejected():
    with pytest.raises(ValidationError, match="unique"):
        ContextManifest.model_validate(_manifest([_extra("plan"), _extra("plan")]))


def test_more_than_eight_extras_are_rejected():
    ContextManifest.model_validate(_manifest([_extra(f"key{i}", max_chars=100) for i in range(8)]))
    with pytest.raises(ValidationError):
        ContextManifest.model_validate(_manifest([_extra(f"key{i}", max_chars=100) for i in range(9)]))


@pytest.mark.parametrize("max_chars", [0, -1, 6001])
def test_max_chars_out_of_range_is_rejected(max_chars):
    with pytest.raises(ValidationError):
        ContextManifest.model_validate(_manifest([_extra(max_chars=max_chars)]))


@pytest.mark.parametrize("max_chars", [1, 6000])
def test_max_chars_bounds_are_accepted(max_chars):
    ContextManifest.model_validate(_manifest([_extra(max_chars=max_chars)]))


def test_extras_total_ceiling():
    ok = [_extra(f"key{i}", max_chars=6000) for i in range(4)]
    ContextManifest.model_validate(_manifest(ok))
    with pytest.raises(ValidationError, match="24000"):
        ContextManifest.model_validate(_manifest([*ok, _extra("key9", max_chars=1)]))


def test_unknown_fields_and_versions_are_rejected():
    with pytest.raises(ValidationError):
        ContextManifest.model_validate({"schema_version": 2})
    with pytest.raises(ValidationError):
        ContextManifest.model_validate({"read": {"nope": True}})


def test_read_extras_must_be_valid_unique_keys():
    with pytest.raises(ValidationError):
        ContextManifest.model_validate({"read": {"extras": ["plan", "plan"]}})
    with pytest.raises(ValidationError):
        ContextManifest.model_validate({"read": {"extras": ["BAD"]}})
    assert ContextManifest.model_validate({"read": {"extras": ["plan"]}}).read.extras == ["plan"]


def test_contract_file_lives_next_to_the_other_contracts():
    assert Path(LIMITS_PATH).parent.name == "contracts"
