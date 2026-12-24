"""extract_handoff / render_handoff (feature 027, research R1; references: epic 3d19367b, D4).

The source of the format cases, for the text and for the agent's references, is contracts/handoff-cases.json;
the backend runs the same file against Pydantic (backend/tests/test_handoff_schema.py).
"""

import json
from pathlib import Path
from typing import Any

import pytest

from agentic_runner.handoff import (
    HANDOFF_INSTRUCTION,
    HandoffError,
    check_existence,
    describe_problems,
    extract_handoff,
    removed_paths,
    render_handoff,
)

CASES_FILE = Path(__file__).resolve().parents[2] / "contracts" / "handoff-cases.json"
CASES: list[dict[str, Any]] = json.loads(CASES_FILE.read_text(encoding="utf-8"))
REF_CASES = [c for c in CASES if "refs" in c]


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_shared_cases(case: dict[str, Any]) -> None:
    if case["valid"]:
        assert extract_handoff(case["output"]).content == case["expected"]
    else:
        with pytest.raises(HandoffError):
            extract_handoff(case["output"])


def test_shared_cases_carry_valid_and_invalid_refs() -> None:
    assert {c["refs"]["valid"] for c in REF_CASES} == {True, False}


@pytest.mark.parametrize("case", REF_CASES, ids=[c["name"] for c in REF_CASES])
def test_shared_refs_cases(case: dict[str, Any]) -> None:
    expected = case["refs"]
    extracted = extract_handoff(case["output"])
    if expected["valid"]:
        assert extracted.problems == []
        assert extracted.refs == expected["expected"]
        assert (["handoff_note_truncated"] if extracted.truncated else []) == expected["warnings"]
    else:
        assert extracted.refs is None
        assert extracted.problems and {p.field for p in extracted.problems} == {expected["reason"]}


def test_payload_carries_refs_only_when_there_are_any() -> None:
    absent = extract_handoff('<handoff>{"summary": "S", "decisions": [], "pending": [], "risks": []}</handoff>')
    assert absent.payload() == {"summary": "S", "decisions": [], "pending": [], "risks": []}
    with_refs = extract_handoff(
        '<handoff>{"summary": "S", "decisions": [], "pending": [], "risks": [], '
        '"refs": {"files": [{"path": "a.py"}]}}</handoff>'
    )
    assert with_refs.payload()["refs"] == {"files": [{"path": "a.py", "note": None}], "checks": []}


def test_invalid_refs_do_not_hide_the_text() -> None:
    extracted = extract_handoff(
        '<handoff>{"summary": "S", "decisions": ["d"], "pending": [], "risks": [], '
        '"refs": {"files": [{"path": "/etc/passwd"}]}}</handoff>'
    )
    assert extracted.content["decisions"] == ["d"] and extracted.refs is None
    assert describe_problems(extracted.problems) == "files[0]: path is absolute"
    assert describe_problems(extracted.problems, portuguese=True) == "files[0]: caminho absoluto"


def test_existence_accepts_tracked_removed_and_renamed_files_only() -> None:
    refs = {"files": [{"path": p, "note": None} for p in ("src/a.py", "old.py", "was.py", "src", "ghost.py", "SRC/A.PY")]}
    system = {"files": [{"change": "deleted", "path": "old.py"}, {"change": "renamed", "path": "new.py", "previous_path": "was.py"}]}
    problems = check_existence(refs, {"src/a.py", "new.py"}, removed_paths(system))
    assert [p.item for p in problems] == ["files[3]", "files[4]", "files[5]"]
    assert {p.kind for p in problems} == {"existence"}
    assert "'src' não é um arquivo versionado" in describe_problems(problems, portuguese=True)


def test_instruction_asks_for_files_checks_and_only_pointers() -> None:
    for expected in ('"files"', '"checks"', "passed", "failed", "not_run", "200 characters", "never content"):
        assert expected in HANDOFF_INSTRUCTION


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
