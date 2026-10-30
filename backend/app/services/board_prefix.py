"""Readable board prefixes (feature 026, research R7): validation and the suggestion from a name.

The same table of cases is tested here and in frontend/src/utils/boardPrefix.ts, which mirrors it.
"""

import re
import string
import unicodedata
from collections.abc import Iterator

from app.models.enums import BOARD_PREFIX_MAX, BOARD_PREFIX_MIN
from app.services.errors import PrefixInvalidError

PREFIX_PATTERN = re.compile(rf"^[A-Z]{{{BOARD_PREFIX_MIN},{BOARD_PREFIX_MAX}}}$")
# Used when the name has no letter A-Z at all.
FALLBACK_PREFIX = "KB"


def normalize_prefix(raw: str) -> str:
    """Upper-cased prefix; raises `prefix_invalid` unless it has 2-10 letters A-Z."""
    prefix = raw.strip().upper()
    if not PREFIX_PATTERN.match(prefix):
        raise PrefixInvalidError(
            f"O prefixo deve ter de {BOARD_PREFIX_MIN} a {BOARD_PREFIX_MAX} letras de A a Z",
            errors=[{"loc": ["prefix"], "msg": "prefix_invalid"}],
        )
    return prefix


def _words(name: str) -> list[str]:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().upper()
    return re.findall(r"[A-Z]+", ascii_name)


def _fit(base: str, suffix: str) -> str:
    """`base + suffix`, dropping the end of `base` so the result has at most the maximum length."""
    return (base[: BOARD_PREFIX_MAX - len(suffix)] + suffix) if suffix else base[:BOARD_PREFIX_MAX]


def _candidates(name: str) -> Iterator[str]:
    words = _words(name)
    letters = "".join(words)
    base = "".join(word[0] for word in words)
    if len(base) < BOARD_PREFIX_MIN:
        base = letters[:BOARD_PREFIX_MIN]
    if len(base) < BOARD_PREFIX_MIN:
        base = FALLBACK_PREFIX
    base = base[:BOARD_PREFIX_MAX]
    yield base
    for letter in letters:
        yield _fit(base, letter)
    for letter in string.ascii_uppercase:
        yield _fit(base, letter)
    for first in string.ascii_uppercase:
        for second in string.ascii_uppercase:
            yield _fit(base, first + second)


def suggest_prefix(name: str, taken: set[str]) -> str:
    """Initials of the words of `name` (agentic-dev → AD), adjusted until it is not in `taken`."""
    for candidate in _candidates(name):
        if candidate not in taken:
            return candidate
    raise RuntimeError("no free prefix")  # 700+ candidates: unreachable in practice
