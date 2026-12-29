"""extract_handoff / render_handoff (feature 027, research R1; references: epic 3d19367b, D4).

The source of the format cases, for the text and for the agent's references, is contracts/handoff-cases.json;
the backend runs the same file against Pydantic (backend/tests/test_handoff_schema.py).
"""

import json
from pathlib import Path
from typing import Any

import pytest

from agentic_runner.handoff import (
    DEFAULT_PRODUCE,
    HandoffError,
    LIMITS,
    _FALLBACK_LIMITS,
    build_handoff_instruction,
    load_limits,
    normalize_produce,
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
    produce = case.get("produce")
    if case["valid"]:
        extracted = extract_handoff(case["output"], produce)
        assert extracted.content == case["expected"]
        assert [w["code"] for w in extracted.warnings] == case.get("warnings", [])
    else:
        with pytest.raises(HandoffError):
            extract_handoff(case["output"], produce)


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
        assert expected in build_handoff_instruction(DEFAULT_PRODUCE)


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


# ---------- extras, manifest-driven instruction and limits (epic 04edd5a0, D2/D6) ----------

PLAN_PRODUCE = {
    "default_fields": ["summary", "decisions", "refs"],
    "extras": [
        {"key": "pontos_de_atencao", "description": "O que exige cuidado", "max_chars": 2000},
        {"key": "estrategia", "description": "", "max_chars": 6000},
    ],
}


def test_instruction_is_deterministic_and_lists_only_what_is_declared() -> None:
    first = build_handoff_instruction(PLAN_PRODUCE)
    assert first == build_handoff_instruction(json.loads(json.dumps(PLAN_PRODUCE)))
    assert "`estrategia` (text, at most 6000 characters" in first
    assert "`pontos_de_atencao` (text, at most 2000 characters, longer text is cut): O que exige cuidado" in first
    assert first.index("`estrategia`") < first.index("`pontos_de_atencao`")  # sorted by key, not by manifest order
    assert "`decisions`" in first and "`pending`" not in first and "`risks`" not in first


def test_instruction_forbids_plan_files_and_says_where_things_go() -> None:
    for produce in (DEFAULT_PRODUCE, PLAN_PRODUCE, {"default_fields": ["summary"], "extras": []}):
        text = build_handoff_instruction(produce)
        assert "Do not create a plan file" in text and "`summary`" in text
    assert "go in `refs`" in build_handoff_instruction(DEFAULT_PRODUCE)
    no_refs = build_handoff_instruction({"default_fields": ["summary"], "extras": []})
    assert "`refs`" not in no_refs and "the platform collects the changed files" in no_refs


def test_undeclared_lists_become_empty_and_undeclared_refs_are_ignored() -> None:
    out = '<handoff>{"summary": "S", "decisions": ["d"], "refs": {"files": [{"path": "a.py"}]}}</handoff>'
    extracted = extract_handoff(out, {"default_fields": ["summary"], "extras": []})
    assert extracted.content == {"summary": "S", "decisions": [], "pending": [], "risks": []}
    assert extracted.refs is None and extracted.problems == []


def test_summary_is_required_even_when_not_declared() -> None:
    with pytest.raises(HandoffError, match="field 'summary'"):
        extract_handoff('<handoff>{"decisions": []}</handoff>', {"default_fields": [], "extras": []})


def test_declared_list_stays_required() -> None:
    with pytest.raises(HandoffError, match="field 'decisions'"):
        extract_handoff('<handoff>{"summary": "S"}</handoff>', PLAN_PRODUCE)


def test_extras_that_are_not_text_or_not_an_object_never_raise() -> None:
    base = '"summary": "S", "decisions": []'
    odd = extract_handoff('<handoff>{' + base + ', "extras": {"estrategia": 3, "pontos_de_atencao": null}}</handoff>', PLAN_PRODUCE)
    assert "extras" not in odd.content and [w["code"] for w in odd.warnings] == ["handoff_extra_ignored"]
    assert extract_handoff('<handoff>{' + base + ', "extras": ["x"]}</handoff>', PLAN_PRODUCE).warnings == []


def test_payload_carries_extras_next_to_the_text() -> None:
    extracted = extract_handoff('<handoff>{"summary": "S", "decisions": [], "extras": {"estrategia": "E"}}</handoff>', PLAN_PRODUCE)
    assert extracted.payload() == {"summary": "S", "decisions": [], "pending": [], "risks": [], "extras": {"estrategia": "E"}}


def test_render_handoff_shows_extras_after_the_default_sections() -> None:
    text = render_handoff(
        {
            "column_key": "plan",
            "column_name": "Plan",
            "version": 1,
            "content": {
                "summary": "S", "decisions": [], "pending": [], "risks": [],
                "extras": {"pontos_de_atencao": "P", "estrategia": "E"},
            },
        }
    )
    assert text.endswith("### Riscos\n(nenhum)\n\n### Estrategia\nE\n\n### Pontos de atencao\nP")


def test_normalize_produce_drops_invalid_extras_and_clamps_limits() -> None:
    produce = normalize_produce(
        {
            "default_fields": ["risks", "summary", "bogus"],
            "extras": [
                {"key": "b_key", "max_chars": 999999},
                {"key": "summary"},
                {"key": "Bad"},
                {"key": "b_key"},
                {"key": "a_key", "max_chars": "x", "description": " d "},
            ],
        }
    )
    assert produce == {
        "default_fields": ["summary", "risks"],
        "extras": [
            {"key": "a_key", "description": "d", "max_chars": LIMITS["extra"]["max_chars"]["default"]},
            {"key": "b_key", "description": "", "max_chars": LIMITS["extra"]["max_chars"]["max"]},
        ],
    }
    assert normalize_produce(None) is None


def test_embedded_limits_match_the_shared_contract() -> None:
    contract = json.loads((CASES_FILE.parent / "context-limits.json").read_text(encoding="utf-8"))
    assert _FALLBACK_LIMITS == contract
    assert load_limits() == contract


def test_load_limits_falls_back_when_the_file_is_missing_or_broken(tmp_path: Path) -> None:
    assert load_limits(tmp_path / "missing.json") == _FALLBACK_LIMITS
    broken = tmp_path / "broken.json"
    broken.write_text('{"extra": {}}', encoding="utf-8")
    assert load_limits(broken) == _FALLBACK_LIMITS
