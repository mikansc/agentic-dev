"""Client-side pagination, truncation and the secret sanitizer (research R10)."""

import pytest

from agentic_mcp.results import (
    LOG_LIMITS,
    TEXT_LIMIT,
    paginate,
    sanitize,
    truncate_fields,
    truncate_text,
)


def test_paginate_defaults_to_50() -> None:
    page = paginate(list(range(137)))
    assert page == {"items": list(range(50)), "total": 137, "offset": 0, "limit": 50, "next_offset": 50}


def test_paginate_last_page_has_no_next_offset() -> None:
    page = paginate(list(range(137)), limit=50, offset=100)
    assert page["items"] == list(range(100, 137))
    assert page["next_offset"] is None


def test_paginate_exact_end_has_no_next_offset() -> None:
    assert paginate(list(range(100)), limit=50, offset=50)["next_offset"] is None


@pytest.mark.parametrize(("asked", "used"), [(0, 1), (-5, 1), (1, 1), (200, 200), (500, 200)])
def test_paginate_clamps_limit(asked: int, used: int) -> None:
    assert paginate(list(range(300)), limit=asked)["limit"] == used


def test_paginate_negative_offset_starts_at_zero() -> None:
    assert paginate([1, 2, 3], offset=-3)["offset"] == 0


def test_paginate_offset_past_the_end_is_empty() -> None:
    page = paginate([1, 2, 3], offset=10)
    assert page["items"] == [] and page["next_offset"] is None and page["total"] == 3


def test_log_limits() -> None:
    lines = list(range(2500))
    assert paginate(lines, limits=LOG_LIMITS)["limit"] == 200
    assert paginate(lines, limit=5000, limits=LOG_LIMITS)["limit"] == 2000


def test_truncate_text() -> None:
    assert truncate_text("short") == ("short", False)
    text, truncated = truncate_text("x" * (TEXT_LIMIT + 10))
    assert truncated and len(text) == TEXT_LIMIT


def test_truncate_fields_marks_truncated_with_a_hint() -> None:
    data = {
        "stages": [{"content": "a" * (TEXT_LIMIT + 1), "phase": "discovery"}, {"content": "short"}],
        "response": "ok",
    }
    out = truncate_fields(data, hint="see the report in the UI")
    long_stage, short_stage = out["stages"]
    assert len(long_stage["content"]) == TEXT_LIMIT
    assert long_stage["truncated"] is True
    assert "see the report in the UI" in long_stage["truncated_note"]
    assert "truncated" not in short_stage
    assert "truncated" not in out


def test_sanitize_removes_secrets_recursively() -> None:
    data = {
        "id": "p1",
        "runner_token": "proj_tok_secret",
        "runner_token_prefix": "proj_tok_abc",
        "nested": [{"token": "agd_pat_x", "token_hash": "abc", "name": "ok"}, "plain"],
        "deep": {"deeper": {"token": "t", "keep": 1}},
        "aliases": {
            "pat": "p",
            "github_token": "g",
            "access_token": "a",
            "personal_access_token": "pa",
            "secret": "s",
        },
    }
    assert sanitize(data) == {
        "id": "p1",
        "nested": [{"name": "ok"}, "plain"],
        "deep": {"deeper": {"keep": 1}},
        "aliases": {},
    }


def test_sanitize_keeps_scalars() -> None:
    assert sanitize(None) is None
    assert sanitize([1, "a"]) == [1, "a"]
