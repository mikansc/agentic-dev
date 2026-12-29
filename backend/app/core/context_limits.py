"""Limits of the agent context manifest (contracts/context-limits.json, epic 04edd5a0 D2).

The file is the single source of the numeric ceilings the backend validates and the agent form shows. It is read
and validated once; a missing field, an unexpected one, a wrong type or an inconsistent range fails the load, so
the backend refuses to start on a bad file.
"""

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

# backend/app/core/context_limits.py -> repository root (the image copies the file to /contracts, same depth).
LIMITS_PATH = Path(__file__).resolve().parents[3] / "contracts" / "context-limits.json"


class ContextLimitsError(ValueError):
    """The limits file is missing or invalid."""


@dataclass(frozen=True)
class ContextLimits:
    schema_version: int
    extra_max_chars_min: int
    extra_max_chars_max: int
    extra_max_chars_default: int
    extra_max_count: int
    key_min_length: int
    key_max_length: int
    key_pattern: str
    extras_total_max_chars: int

    @property
    def key_re(self) -> "re.Pattern[str]":
        return re.compile(self.key_pattern)


def _fail(message: str) -> ContextLimitsError:
    return ContextLimitsError(f"{LIMITS_PATH.name}: {message}")


def _object(raw: Any, name: str, fields: set[str]) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise _fail(f"'{name}' must be an object")
    if set(raw) != fields:
        raise _fail(f"'{name}' must have exactly the fields {sorted(fields)}")
    return raw


def _int(raw: dict[str, Any], key: str, name: str) -> int:
    value = raw[key]
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise _fail(f"'{name}.{key}' must be a positive integer")
    return value


def parse_limits(raw: Any) -> ContextLimits:
    root = _object(raw, "root", {"schema_version", "extra", "delivery"})
    if root["schema_version"] != 1:
        raise _fail("unsupported schema_version")
    extra = _object(root["extra"], "extra", {"max_chars", "max_count", "key"})
    chars = _object(extra["max_chars"], "extra.max_chars", {"min", "max", "default"})
    key = _object(extra["key"], "extra.key", {"min_length", "max_length", "pattern"})
    delivery = _object(root["delivery"], "delivery", {"extras_total_max_chars"})
    c_min, c_max, c_def = (_int(chars, k, "extra.max_chars") for k in ("min", "max", "default"))
    if not c_min <= c_def <= c_max:
        raise _fail("extra.max_chars must satisfy min <= default <= max")
    k_min, k_max = _int(key, "min_length", "extra.key"), _int(key, "max_length", "extra.key")
    if k_min > k_max:
        raise _fail("extra.key.min_length must not exceed max_length")
    pattern = key["pattern"]
    if not isinstance(pattern, str):
        raise _fail("'extra.key.pattern' must be a string")
    try:
        re.compile(pattern)
    except re.error as exc:
        raise _fail(f"'extra.key.pattern' is not a valid regex: {exc}") from exc
    total = _int(delivery, "extras_total_max_chars", "delivery")
    if total < c_max:
        raise _fail("delivery.extras_total_max_chars must be at least extra.max_chars.max")
    return ContextLimits(
        schema_version=1,
        extra_max_chars_min=c_min,
        extra_max_chars_max=c_max,
        extra_max_chars_default=c_def,
        extra_max_count=_int(extra, "max_count", "extra"),
        key_min_length=k_min,
        key_max_length=k_max,
        key_pattern=pattern,
        extras_total_max_chars=total,
    )


def load_limits(path: Path = LIMITS_PATH) -> ContextLimits:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ContextLimitsError(f"cannot read {path}: {exc}") from exc
    return parse_limits(raw)


@lru_cache(maxsize=1)
def get_limits() -> ContextLimits:
    return load_limits()
