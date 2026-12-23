"""Validation of the Markdown files of an idea's context (epic a3d8de89, D4/D5), shared with the frontend through
`contracts/idea-context-file-cases.json` (frontend/src/components/discover/ideaContextFiles.contract.test.ts)."""

import json
from pathlib import Path
from typing import Any

import pytest

from app.models.discover import IDEA_CONTEXT_CHARS_MAX, IDEA_FILES_MAX
from app.services.discover_context import AcceptedFile, ContextUsage, Rejection, name_key, validate_file, validate_files

CASES: list[dict[str, Any]] = json.loads(
    (Path(__file__).resolve().parents[2] / "contracts" / "idea-context-file-cases.json").read_text(encoding="utf-8")
)


def content_of(file: dict[str, Any]) -> str:
    repeat = file.get("repeat")
    return repeat["text"] * repeat["times"] if repeat else str(file["content"])


def usage_of(existing: list[dict[str, Any]]) -> ContextUsage:
    return ContextUsage({name_key(e["name"]) for e in existing}, len(existing), sum(e["chars"] for e in existing))


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_the_shared_cases(case: dict[str, Any]) -> None:
    accepted, rejected = validate_files([(f["name"], content_of(f)) for f in case["files"]], usage_of(case["existing"]))

    assert [{"name": a.name, "char_count": a.char_count} for a in accepted] == case["accepted"]
    assert [{"name": r.name, "code": r.code, "message": r.message} for r in rejected] == case["rejected"]


def test_the_shared_cases_cover_every_refusal_code() -> None:
    codes = {r["code"] for case in CASES for r in case["rejected"]}

    assert codes == {"file_format", "file_empty", "file_unreadable", "file_duplicate", "idea_context_limit"}


def test_an_accepted_file_is_stored_without_bom_with_code_points_and_utf8_bytes() -> None:
    accepted, rejected = validate_files([("Notas.MD", "﻿# Olá 😀")], ContextUsage())

    assert rejected == []
    (file,) = accepted
    assert file.content == "# Olá 😀"
    assert (file.name, file.name_key) == ("Notas.MD", "notas.md")
    assert file.char_count == 7  # the emoji is one code point (two in UTF-16)
    assert file.byte_size == len("# Olá ".encode()) + 4


def test_only_one_leading_bom_is_removed() -> None:
    (file,) = validate_files([("a.md", "﻿﻿x")], ContextUsage())[0]

    assert file.content == "﻿x"


def test_the_usage_is_not_changed_by_a_batch() -> None:
    usage = ContextUsage({"a.md"}, 1, 10)

    validate_files([("b.md", "texto")], usage)

    assert (usage.name_keys, usage.files, usage.chars) == ({"a.md"}, 1, 10)


def test_validate_file_alone_checks_against_the_usage_it_is_given() -> None:
    full = ContextUsage(files=IDEA_FILES_MAX, chars=IDEA_CONTEXT_CHARS_MAX)

    assert isinstance(validate_file("a.md", "x", ContextUsage()), AcceptedFile)
    assert isinstance(validate_file("a.md", "x", full), Rejection)
