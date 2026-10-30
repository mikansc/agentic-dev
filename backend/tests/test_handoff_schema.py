"""HandoffContent accepts exactly what the runner's extract_handoff accepts (feature 027, research R1/R2).

The cases in fixtures/handoff_cases.json are shared with runner/tests/fixtures/handoff_cases.json.
"""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.handoff import HANDOFF_BLOCK, HandoffContent

CASES: list[dict[str, Any]] = json.loads((Path(__file__).parent / "fixtures" / "handoff_cases.json").read_text())


def _parse(output: str) -> dict[str, Any]:
    blocks = HANDOFF_BLOCK.findall(output)
    if not blocks:
        raise ValueError("missing <handoff> block")
    return HandoffContent.model_validate(json.loads(blocks[-1])).model_dump()


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_shared_cases(case: dict[str, Any]) -> None:
    if case["valid"]:
        assert _parse(case["output"]) == case["expected"]
    else:
        with pytest.raises((ValueError, ValidationError)):
            _parse(case["output"])


def test_extra_keys_are_dropped() -> None:
    content = HandoffContent.model_validate(
        {"summary": "S", "decisions": [], "pending": [], "risks": [], "extra": "x"}
    )
    assert content.model_dump() == {"summary": "S", "decisions": [], "pending": [], "risks": []}
