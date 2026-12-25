"""Accent and case insensitive text search shared by the Finalizados and Discover listings (D3)."""

from typing import Any, cast

from sqlalchemy import ColumnElement, func

# Explicit accent and ASCII case folding shared by SQL and Python: SQLite has no `unaccent`, its
# `lower()` folds only ASCII, and Python's `str.lower()` folds Unicode, so neither side relies on
# `lower()`. Every mapped character becomes its lowercase ASCII counterpart; characters outside the
# map only match exactly (D3).
_ACCENT_MAP: dict[str, str] = {
    "á": "a",
    "à": "a",
    "â": "a",
    "ã": "a",
    "ä": "a",
    "å": "a",
    "Á": "a",
    "À": "a",
    "Â": "a",
    "Ã": "a",
    "Ä": "a",
    "Å": "a",
    "é": "e",
    "è": "e",
    "ê": "e",
    "ë": "e",
    "É": "e",
    "È": "e",
    "Ê": "e",
    "Ë": "e",
    "í": "i",
    "ì": "i",
    "î": "i",
    "ï": "i",
    "Í": "i",
    "Ì": "i",
    "Î": "i",
    "Ï": "i",
    "ó": "o",
    "ò": "o",
    "ô": "o",
    "õ": "o",
    "ö": "o",
    "Ó": "o",
    "Ò": "o",
    "Ô": "o",
    "Õ": "o",
    "Ö": "o",
    "ú": "u",
    "ù": "u",
    "û": "u",
    "ü": "u",
    "Ú": "u",
    "Ù": "u",
    "Û": "u",
    "Ü": "u",
    "ý": "y",
    "ÿ": "y",
    "Ý": "y",
    "Ÿ": "y",
    "ç": "c",
    "Ç": "c",
    "ñ": "n",
    "Ñ": "n",
}
_ASCII_CASE_MAP: dict[str, str] = {
    chr(code): chr(code + 32) for code in range(ord("A"), ord("Z") + 1)
}
_FOLD_MAP: dict[str, str] = {**_ACCENT_MAP, **_ASCII_CASE_MAP}
_SEARCH_TABLE = str.maketrans(_FOLD_MAP)


def normalize_search_text(text: str) -> str:
    """Case and accent folded text, matching what the SQL expression computes."""
    return text.translate(_SEARCH_TABLE)


def folded(column: Any) -> ColumnElement[str]:
    """The SQL expression that folds `column` the way `normalize_search_text` folds Python text."""
    expression: Any = column
    for source, target in _FOLD_MAP.items():
        expression = func.replace(expression, source, target)
    return cast(ColumnElement[str], expression)


def contains_folded(column: Any, term: str) -> ColumnElement[bool]:
    """`column` contains `term` ignoring accents and case; `%`, `_` and quotes are plain text."""
    return folded(column).contains(normalize_search_text(term), autoescape=True)
