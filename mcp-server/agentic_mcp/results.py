"""What every operation does to API data before returning it (research R10).

The REST lists are not paginated, so pagination happens here; long texts are cut so a single
result stays usable by the assistant; secrets never leave this process.
"""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Limits:
    default: int
    maximum: int


LIST_LIMITS = Limits(default=50, maximum=200)
LOG_LIMITS = Limits(default=200, maximum=2000)
TEXT_LIMIT = 20_000
# Long texts: logs and agent answers, and the PRD, technical summary and ADRs of an epic (feature 029).
TRUNCATED_FIELDS = frozenset({"chunk", "content", "response", "prd", "technical_summary", "adr"})
SECRET_KEYS = frozenset(
    {
        "runner_token",
        "runner_token_prefix",
        "token",
        "token_hash",
        # GitHub and generic aliases; a secret echoed under one of these names is removed too.
        "pat",
        "github_token",
        "access_token",
        "personal_access_token",
        "secret",
    }
)


def paginate(
    items: list[Any], limit: int | None = None, offset: int | None = 0, *, limits: Limits = LIST_LIMITS
) -> dict[str, Any]:
    """`{items, total, offset, limit, next_offset}`; next_offset is None on the last page."""
    size = max(1, min(limits.maximum, limits.default if limit is None else limit))
    start = max(0, offset or 0)
    page = items[start : start + size]
    end = start + len(page)
    return {
        "items": page,
        "total": len(items),
        "offset": start,
        "limit": size,
        "next_offset": end if end < len(items) else None,
    }


def truncate_text(text: str, limit: int = TEXT_LIMIT) -> tuple[str, bool]:
    if len(text) <= limit:
        return text, False
    return text[:limit], True


def truncate_fields(data: Any, *, hint: str) -> Any:
    """Cuts the TRUNCATED_FIELDS anywhere in `data`; the dict holding a cut field gets
    `truncated: true` and `truncated_note` saying how to get the rest."""
    if isinstance(data, list):
        return [truncate_fields(item, hint=hint) for item in data]
    if not isinstance(data, dict):
        return data
    out: dict[str, Any] = {}
    cut = False
    for key, value in data.items():
        if key in TRUNCATED_FIELDS and isinstance(value, str):
            value, was_cut = truncate_text(value)
            cut = cut or was_cut
            out[key] = value
        else:
            out[key] = truncate_fields(value, hint=hint)
    if cut:
        out["truncated"] = True
        out["truncated_note"] = f"Texto cortado em {TEXT_LIMIT} caracteres; {hint}"
    return out


def sanitize(data: Any) -> Any:
    """Removes secret keys (runner token, token values and hashes) at any depth."""
    if isinstance(data, list):
        return [sanitize(item) for item in data]
    if isinstance(data, dict):
        return {key: sanitize(value) for key, value in data.items() if key not in SECRET_KEYS}
    return data
