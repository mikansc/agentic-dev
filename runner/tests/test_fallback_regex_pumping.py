"""Guardrail #590: every fallback classifier/redaction regex must stay linear on long untrusted output.

Patterns are enumerated dynamically from the modules, so a new entry in `ALLOWLIST_PATTERNS` (or any other
module-level collection) is exercised without editing this file."""

import re
import time
from collections.abc import Iterator
from types import ModuleType
from typing import Any

import pytest

from agentic_runner import fallback, verdict

N = 5_000  # 4N = 20_000 characters
ABSOLUTE_LIMIT = 0.1  # seconds for the 4N input
FLOOR = 0.005
GROWTH_LIMIT = 11.0  # 4x input: linear ~4, quadratic ~16; the margin absorbs timer noise on loaded machines
CONFIRM_RUNS = 9  # a candidate above the limit is re-measured with more runs before it fails
TRIGGERS = (
    "", "5", "limit", "http://", "Bearer ", "a", "API Error", "Agent '",
    "code", "http", "status code", "error code", "HTTP/1.1",  # status-code prefixes followed by `\s*[:=]?\s*NNN`
)
FILLERS = (" ", "\t", "-", "1", "a", "a ", " - ", "·", ":", ";", ",", ".", "(", "a:", "a@", "\n")
TAILS = ("x", "!")


def _patterns_in(value: Any) -> Iterator[re.Pattern[str]]:
    if isinstance(value, re.Pattern):
        yield value
    elif isinstance(value, (tuple, list)):
        for item in value:
            yield from _patterns_in(item)
    elif isinstance(value, dict):
        for item in value.values():
            yield from _patterns_in(item)


def collect_patterns(*modules: ModuleType) -> list[tuple[str, re.Pattern[str]]]:
    seen: dict[str, tuple[str, re.Pattern[str]]] = {}
    for module in modules:
        for name, value in vars(module).items():
            for pattern in _patterns_in(value):
                seen.setdefault(f"{pattern.pattern}|{pattern.flags}", (f"{module.__name__}.{name}", pattern))
    return list(seen.values())


def _cost(pattern: re.Pattern[str], trigger: str, filler: str, n: int, runs: int = 3) -> float:
    texts = [trigger + filler * n + tail for tail in TAILS]
    best = float("inf")
    for _ in range(runs):  # min of `runs` runs filters scheduler noise (xdist)
        start = time.perf_counter()
        for text in texts:
            pattern.search(text)
        best = min(best, time.perf_counter() - start)
    return best


def worst_growth(pattern: re.Pattern[str]) -> tuple[float, str]:
    """Worst t(4n)/t(n) ratio; an absolute cost above ABSOLUTE_LIMIT counts as a failure too."""
    worst = (0.0, "")
    for trigger in TRIGGERS:
        for filler in FILLERS:
            big = _cost(pattern, trigger, filler, 4 * N)
            if big < FLOOR:  # too fast to be meaningful
                continue
            small = _cost(pattern, trigger, filler, N)
            ratio = big / max(small, 1e-6)
            if ratio >= GROWTH_LIMIT:  # confirm with more runs before counting a noisy candidate
                big = _cost(pattern, trigger, filler, 4 * N, CONFIRM_RUNS)
                small = _cost(pattern, trigger, filler, N, CONFIRM_RUNS)
                ratio = big / max(small, 1e-6)
            if big > ABSOLUTE_LIMIT:
                ratio = max(ratio, GROWTH_LIMIT)
            if ratio > worst[0]:
                worst = (ratio, f"{trigger!r} + {filler!r}*{4 * N}")
    return worst


PATTERNS = collect_patterns(fallback, verdict)


def test_collects_every_known_collection() -> None:
    names = {name for name, _ in PATTERNS}
    for expected in ("EXCLUSION_PATTERNS", "ALLOWLIST_PATTERNS", "_AGENT_REPORTED_ERROR_RE", "_URL_CRED_RE"):
        assert any(name.endswith(expected) for name in names), expected
    collected = {pattern.pattern for _, pattern in PATTERNS}
    for spec in verdict._TRAILING_SECRET_SPECS:  # nested tuples are walked too (deduplicated by pattern)
        assert {spec[0].pattern, spec[2].pattern} <= collected


@pytest.mark.parametrize(("name", "pattern"), PATTERNS, ids=[name for name, _ in PATTERNS])
def test_regex_stays_linear_on_long_untrusted_input(name: str, pattern: re.Pattern[str]) -> None:
    ratio, offending = worst_growth(pattern)
    assert ratio < GROWTH_LIMIT, f"{name} /{pattern.pattern}/ superlinear ({ratio:.1f}x) on {offending}"


@pytest.mark.parametrize(
    ("legacy", "trigger", "filler"),
    [
        (r"\b\d+\s*[-\s]?\s*(?:hour|hr|h|hora)s?\s+(?:usage\s+|rate\s+|session\s+)?limit\b", "5", " "),
        (r"([a-zA-Z][a-zA-Z0-9+.-]*://)([^/\s:@]+:[^/\s@]+)@", "", "a"),
        (r"\b(?:http(?:/\d(?:\.\d)?)?|status(?:\s+code)?|error(?:\s+code)?|code)\s*[:=]?\s*429\b", "status code", " "),
    ],
)
def test_harness_detects_legacy_quadratic_patterns(legacy: str, trigger: str, filler: str) -> None:
    pattern = re.compile(legacy, re.IGNORECASE)
    n = N // 5  # quadratic at 20_000 chars takes ~10 s: a smaller input still shows the growth
    small = _cost(pattern, trigger, filler, n, CONFIRM_RUNS)
    big = _cost(pattern, trigger, filler, 4 * n, CONFIRM_RUNS)
    assert big / max(small, 1e-6) >= GROWTH_LIMIT
