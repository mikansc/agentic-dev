"""Guardrail #460: the shared mirror contract gates redaction, preprocessing and summary parity.

`contracts/fallback-mirror-cases.json` is read by both the Runner and the backend suites. Credential-shaped
values are `{{NAME}}` placeholders assembled from parts here, so no credential literal sits in the repo."""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from agentic_runner.fallback import _sanitize_summary, classify_failure, strip_untrusted_agent_output
from agentic_runner.tools.agent_output import redact_text

CONTRACTS_DIR = Path(__file__).resolve().parents[2] / "contracts"
MIRROR_FIXTURE = CONTRACTS_DIR / "fallback-mirror-cases.json"
REQUIRED_KINDS = ("redact", "strip_untrusted", "summary")
_PLACEHOLDER_RE = re.compile(r"\{\{([A-Z_]+)\}\}")


def _resolve(value: Any, placeholders: dict[str, str]) -> Any:
    if isinstance(value, str):
        return _PLACEHOLDER_RE.sub(lambda m: placeholders[m.group(1)], value)
    if isinstance(value, list):
        return [_resolve(item, placeholders) for item in value]
    if isinstance(value, dict):
        return {key: _resolve(item, placeholders) for key, item in value.items()}
    return value


def load_mirror_cases() -> list[dict[str, Any]]:
    raw = json.loads(MIRROR_FIXTURE.read_text(encoding="utf-8"))
    placeholders = {name: "".join(parts) for name, parts in raw["placeholders"].items()}
    return [_resolve(case, placeholders) for case in raw["cases"]]


MIRROR_CASES = load_mirror_cases()


def _cases(kind: str) -> list[Any]:
    return [pytest.param(c, id=c["id"]) for c in MIRROR_CASES if c["kind"] == kind]


@pytest.mark.parametrize("kind", REQUIRED_KINDS)
def test_shared_contract_covers_mirrored_front(kind: str) -> None:
    assert _cases(kind), f"{MIRROR_FIXTURE.name} has no kind={kind!r} cases; the mirrored front is ungated"


def test_case_ids_are_unique_and_placeholders_fully_resolved() -> None:
    ids = [c["id"] for c in MIRROR_CASES]
    assert len(ids) == len(set(ids))
    assert "{{" not in json.dumps(MIRROR_CASES)


@pytest.mark.parametrize("case", _cases("redact"))
def test_redact_text_matches_the_shared_contract(case: dict[str, Any]) -> None:
    assert redact_text(case["input"], case.get("secrets", ())) == case["expected"]


@pytest.mark.parametrize("case", _cases("strip_untrusted"))
def test_strip_untrusted_agent_output_matches_the_shared_contract(case: dict[str, Any]) -> None:
    assert strip_untrusted_agent_output(case["error_text"]) == case["expected"]
    trigger = classify_failure(error_message=case["error_text"])
    assert (trigger.reason_code if trigger else None) == case["expected_classification"]


@pytest.mark.parametrize("case", _cases("summary"))
def test_sanitize_summary_matches_the_shared_contract(case: dict[str, Any]) -> None:
    repeat = case.get("excerpt_repeat")
    excerpt = repeat["text"] * repeat["times"] if repeat else case.get("excerpt")
    summary = _sanitize_summary(case["reason_code"], excerpt)
    if "expected" in case:
        assert summary == case["expected"]
        return
    assert len(summary) == case["expected_length"]
    assert summary.endswith(case["expected_suffix"])
    assert summary.startswith(case.get("expected_prefix", ""))
