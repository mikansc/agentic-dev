"""Board prefix suggestion and validation (research R7); frontend/src/utils/boardPrefix.test.ts mirrors it."""

import pytest

from app.services.board_prefix import normalize_prefix, suggest_prefix
from app.services.errors import PrefixInvalidError

SUGGESTIONS = [
    ("agentic-dev", set(), "AD"),
    ("Speckit flow", set(), "SF"),
    ("Speckit", set(), "SP"),
    ("Kanban - Ágil Ação", set(), "KAA"),
    ("agentic-dev", {"AD"}, "ADA"),
    ("agentic-dev", {"AD", "ADA"}, "ADG"),
    ("123 ---", set(), "KB"),
    ("a b c d e f g h i j k l", set(), "ABCDEFGHIJ"),
    ("a b c d e f g h i j k l", {"ABCDEFGHIJ"}, "ABCDEFGHIA"),
]


@pytest.mark.parametrize(("name", "taken", "expected"), SUGGESTIONS)
def test_suggest_prefix(name: str, taken: set[str], expected: str) -> None:
    assert suggest_prefix(name, taken) == expected


@pytest.mark.parametrize(("raw", "expected"), [("spec", "SPEC"), (" ab ", "AB"), ("ABCDEFGHIJ", "ABCDEFGHIJ")])
def test_normalize_prefix(raw: str, expected: str) -> None:
    assert normalize_prefix(raw) == expected


@pytest.mark.parametrize("raw", ["A", "ABCDEFGHIJK", "SP3C", "SP-C", "", "ÁB"])
def test_invalid_prefixes(raw: str) -> None:
    with pytest.raises(PrefixInvalidError):
        normalize_prefix(raw)
