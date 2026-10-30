"""extract_handoff / render_handoff (feature 027, research R1).

The cases in fixtures/handoff_cases.json must stay equal to backend/tests/fixtures/handoff_cases.json.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from agentic_runner.handoff import HandoffError, extract_handoff, render_handoff

CASES: list[dict[str, Any]] = json.loads((Path(__file__).parent / "fixtures" / "handoff_cases.json").read_text())


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_shared_cases(case: dict[str, Any]) -> None:
    if case["valid"]:
        assert extract_handoff(case["output"]) == case["expected"]
    else:
        with pytest.raises(HandoffError):
            extract_handoff(case["output"])


def test_errors_say_why() -> None:
    with pytest.raises(HandoffError, match="missing <handoff> block"):
        extract_handoff("done")
    with pytest.raises(HandoffError, match="field 'risks'"):
        extract_handoff('<handoff>{"summary": "S", "decisions": [], "pending": []}</handoff>')


def test_render_handoff_lists_and_empty_lists() -> None:
    text = render_handoff(
        {
            "column_key": "doing",
            "column_name": "Doing",
            "version": 1,
            "content": {"summary": "Did X", "decisions": ["a", "b"], "pending": [], "risks": ["r"]},
        }
    )
    assert text == (
        "## Handoff da coluna Doing\n\n### Resumo\nDid X\n\n### Decisões\n- a\n- b\n\n"
        "### Pendências\n(nenhum)\n\n### Riscos\n- r"
    )
