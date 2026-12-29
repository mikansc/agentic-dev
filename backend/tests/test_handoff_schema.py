"""HandoffContent accepts exactly what the runner's extract_handoff accepts (feature 027, research R1/R2).

The cases in contracts/handoff-cases.json are the single source of format cases; the runner runs the same file.
A case may carry `refs`: what the `refs` key of the agent's block must give (AgentHandoffRefs).
"""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.context_manifest import ContextProduce
from app.schemas.handoff import (
    HANDOFF_BLOCK,
    AgentHandoffRefs,
    HandoffCheckRef,
    HandoffCommitRef,
    HandoffContent,
    HandoffFileRef,
    HandoffRefs,
    apply_produce,
    parse_refs,
    stored_refs,
)
from app.services.handoffs import refs_discarded_warning

CASES_FILE = Path(__file__).resolve().parents[2] / "contracts" / "handoff-cases.json"
CASES: list[dict[str, Any]] = json.loads(CASES_FILE.read_text(encoding="utf-8"))


def _parse(output: str, produce: dict[str, Any] | None = None, warnings: list[str] | None = None) -> dict[str, Any]:
    blocks = HANDOFF_BLOCK.findall(output)
    if not blocks:
        raise ValueError("missing <handoff> block")
    content = HandoffContent.model_validate(json.loads(blocks[-1]))
    manifest = ContextProduce.model_validate(produce) if produce is not None else None
    return apply_produce(content, manifest, warnings).model_dump()


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_shared_cases(case: dict[str, Any]) -> None:
    if case["valid"]:
        warnings: list[str] = []
        assert _parse(case["output"], case.get("produce"), warnings) == case["expected"]
        assert sorted(warnings) == sorted(case.get("warnings", []))
    else:
        with pytest.raises((ValueError, ValidationError)):
            _parse(case["output"], case.get("produce"))


def test_extra_keys_are_dropped() -> None:
    content = HandoffContent.model_validate(
        {"summary": "S", "decisions": [], "pending": [], "risks": [], "extra": "x"}
    )
    assert content.model_dump() == {"summary": "S", "decisions": [], "pending": [], "risks": []}


def test_extras_stay_out_of_the_dump_when_empty() -> None:
    base = {"summary": "S", "decisions": [], "pending": [], "risks": []}
    assert "extras" not in HandoffContent.model_validate(base).model_dump()
    assert "extras" not in HandoffContent.model_validate({**base, "extras": {}}).model_dump()
    assert HandoffContent.model_validate({**base, "extras": {"plano": "x"}}).model_dump()["extras"] == {"plano": "x"}


def test_extras_must_be_text_and_blank_ones_are_dropped() -> None:
    base = {"summary": "S", "decisions": [], "pending": [], "risks": []}
    assert HandoffContent.model_validate({**base, "extras": {"plano": "  "}}).extras == {}
    for bad in ({"plano": 3}, ["plano"]):
        with pytest.raises(ValidationError):
            HandoffContent.model_validate({**base, "extras": bad})


def test_apply_produce_empties_undeclared_lists() -> None:
    content = HandoffContent(summary="S", decisions=["d"], pending=["p"], risks=["r"])
    produce = ContextProduce(default_fields=["summary", "pending"])
    assert apply_produce(content, produce).model_dump() == {"summary": "S", "decisions": [], "pending": ["p"], "risks": []}
    assert apply_produce(content, None).model_dump() == content.model_dump()


def test_apply_produce_does_not_touch_its_input() -> None:
    content = HandoffContent(summary="S", decisions=[], pending=[], risks=[], extras={"plano": "x" * 5})
    cut = apply_produce(content, ContextProduce(extras=[{"key": "plano", "max_chars": 2}]))
    assert cut.extras == {"plano": "xx"} and content.extras == {"plano": "x" * 5}


def _parse_agent_refs(output: str) -> tuple[dict[str, Any] | None, list[str]]:
    raw = json.loads(HANDOFF_BLOCK.findall(output)[-1]).get("refs")
    warnings: list[str] = []
    refs = AgentHandoffRefs.model_validate(raw, context={"warnings": warnings}) if raw is not None else None
    if refs is None or not (refs.files or refs.checks):
        return None, warnings
    return refs.model_dump(), warnings


REF_CASES = [c for c in CASES if "refs" in c]


def test_shared_cases_carry_refs_cases() -> None:
    assert {c["refs"]["valid"] for c in REF_CASES} == {True, False}


@pytest.mark.parametrize("case", REF_CASES, ids=[c["name"] for c in REF_CASES])
def test_shared_refs_cases(case: dict[str, Any]) -> None:
    expected = case["refs"]
    if expected["valid"]:
        assert _parse_agent_refs(case["output"]) == (expected["expected"], expected["warnings"])
    else:
        with pytest.raises(ValidationError) as exc:
            _parse_agent_refs(case["output"])
        assert expected["reason"] in str(exc.value)


def test_refs_without_structure_normalize_to_null() -> None:
    assert parse_refs(None) is None
    assert parse_refs({}) is None
    assert parse_refs({"files": [], "commits": [], "pr_url": "  ", "checks": []}) is None
    assert stored_refs(HandoffRefs()) is None
    assert stored_refs(None) is None


def test_full_refs_round_trip() -> None:
    raw = {
        "files": [
            {"path": "a.py", "access": "read"},
            {"path": "b.py", "access": "changed", "change": "modified", "note": "n"},
            {"path": "d/new.py", "access": "changed", "change": "renamed", "previous_path": "d/./old.py"},
        ],
        "commits": [{"sha": "ABCDEF1"}],
        "pr_url": "https://github.com/a/b/pull/1",
        "checks": [{"name": "pytest", "result": "passed"}],
    }
    stored = stored_refs(parse_refs(raw))
    assert stored is not None
    assert stored["files"][2]["previous_path"] == "d/old.py"
    assert stored["commits"][0]["sha"] == "abcdef1"
    assert HandoffRefs.model_validate(stored).model_dump(mode="json") == stored


@pytest.mark.parametrize(
    "file",
    [
        {"path": "a.py", "access": "read", "change": "modified"},
        {"path": "a.py", "access": "read", "previous_path": "b.py"},
        {"path": "a.py", "access": "changed"},
        {"path": "a.py", "access": "changed", "change": "renamed"},
        {"path": "a.py", "access": "changed", "change": "modified", "previous_path": "b.py"},
        {"path": "a.py", "access": "changed", "change": "renamed", "previous_path": "../b.py"},
    ],
)
def test_file_invariants(file: dict[str, str]) -> None:
    with pytest.raises(ValidationError):
        HandoffRefs.model_validate({"files": [file]})


@pytest.mark.parametrize("bad", [{"sha": "xyz"}, {"sha": "abc"}, {"sha": "a" * 65}])
def test_commit_sha_format(bad: dict[str, str]) -> None:
    with pytest.raises(ValidationError):
        HandoffRefs.model_validate({"commits": [bad]})


@pytest.mark.parametrize("url", ["ftp://x/y", "github.com/a/b", "https://a b", "https://" + "a" * 2050])
def test_pr_url_must_be_http(url: str) -> None:
    with pytest.raises(ValidationError):
        HandoffRefs.model_validate({"pr_url": url})


def test_note_over_200_is_cut_with_warning() -> None:
    warnings: list[str] = []
    refs = parse_refs({"commits": [{"sha": "abcdef1", "note": "y" * 300}]}, warnings)
    assert refs is not None and refs.commits[0].note == "y" * 200
    assert warnings == ["handoff_note_truncated"]


def test_refs_carry_no_content_fields() -> None:
    models = (HandoffRefs, HandoffFileRef, HandoffCommitRef, HandoffCheckRef)
    fields = {name for model in models for name in model.model_fields}
    assert not fields & {"content", "snippet", "diff", "log", "output"}


def test_refs_lists_are_capped() -> None:
    from app.schemas.handoff import REF_LIST_MAX, HandoffRefs

    ok = [{"sha": "abcdef1"}] * REF_LIST_MAX
    assert len(HandoffRefs.model_validate({"commits": ok}).commits) == REF_LIST_MAX
    with pytest.raises(ValidationError):
        HandoffRefs.model_validate({"commits": ok + [{"sha": "abcdef1"}]})


def test_refs_discarded_warning_names_the_item_and_the_reason_in_portuguese() -> None:
    with pytest.raises(ValidationError) as exc:
        AgentHandoffRefs.model_validate(
            {"files": [{"path": "ok.py"}, {"path": "/abs.py"}], "checks": [{"name": "t", "result": "maybe"}]}
        )
    warning = refs_discarded_warning(exc.value)
    assert warning["code"] == "handoff_refs_discarded" and warning["reason"] == "format"
    assert "files[1].path: caminho absoluto" in warning["detail"]
    assert "checks[0].result" in warning["detail"]


def test_standard_fields_stay_required_without_produce() -> None:
    with pytest.raises(ValidationError):
        HandoffContent.model_validate({"summary": "S"})


def test_only_produced_standard_fields_are_required_with_produce() -> None:
    context = {"produce": {"summary", "risks"}}
    content = HandoffContent.model_validate({"summary": "S", "risks": ["R"]}, context=context)
    assert content.decisions == [] and content.pending == []
    with pytest.raises(ValidationError):
        HandoffContent.model_validate({"summary": "S"}, context=context)
    assert HandoffContent.model_validate({"decisions": ["D"]}, context={"produce": {"decisions"}}).summary is None


def test_extras_are_kept_and_dumped_only_when_present() -> None:
    base = {"summary": "S", "decisions": [], "pending": [], "risks": []}
    with_extras = HandoffContent.model_validate({**base, "extras": {"plano": "texto"}})
    assert with_extras.model_dump()["extras"] == {"plano": "texto"}
    assert "extras" not in HandoffContent.model_validate({**base, "extras": {}}).model_dump()
    assert "extras" not in HandoffContent.model_validate({**base, "extras": {"plano": ""}}).model_dump()
