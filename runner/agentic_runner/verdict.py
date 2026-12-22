"""Agent verdict block: `<agent_status>{"status": …}</agent_status>` (feature 039, protocol 14).

Any harness exposes the agent's final answer through `parser.output`, so the runner parses the block
here, stdlib only, mirroring the `<handoff>` convention (`handoff.py`). An `error` verdict turns into
the existing step-failure path (chain stops, card fails with the reason); an absent block means
success. The block is never parsed by the cloud: the runner reports the already-parsed outcome.
"""

import json
import re
from dataclasses import dataclass
from typing import Literal

VERDICT_BLOCK = re.compile(r"<agent_status>(.*?)</agent_status>", re.S)
VALID_STATUSES: tuple[str, ...] = ("success", "error")
DEFAULT_ERROR_REASON = "Agent declared error without a reason"
MAX_REASON_CHARS = 500

VERDICT_INSTRUCTION = """## Agent verdict (optional)
End your answer with an optional status block: <agent_status>{"status":"success"}</agent_status>
When you cannot complete the task, use the same block with "error" and a short reason instead of "success".
Omitting the block means success; when present, the last valid block of your answer wins."""

REDACTED = "***"

# Secret-like tokens that must never leak through a verdict reason (belt-and-braces on top of the
# step-secret redaction the executor already applies to the whole answer).
_SECRET_LIKE = re.compile(
    r"(?:"
    r"sk-[A-Za-z0-9_-]{16,}|"
    r"AIza[0-9A-Za-z_-]{35,}|"
    r"gh[pousr]_[A-Za-z0-9]{20,}|"
    r"github_pat_[A-Za-z0-9_]{20,}|"
    r"glpat-[A-Za-z0-9_-]{16,}|"
    r"xox[baprs]-[A-Za-z0-9-]{10,}|"
    r"AKIA[0-9A-Z]{16}|"
    r"agd_pat_[A-Za-z0-9]{8,}"
    r")"
)
_AUTH_HEADER_RE = re.compile(
    r"(?i)(\bauthorization[\"']?\s*[:=]\s*[\"']?(?:bearer|basic)\s+)[^\s\"',;)}\]]+"
)
_QUERY_SECRET_RE = re.compile(
    r"(?i)([?&](?:api_?key|access_token|token|key)=)[^&\s\"'#)]+"
)
_URL_CRED_RE = re.compile(r"\b([a-zA-Z][a-zA-Z0-9+.-]{0,31}://)([^/\s:@]+:[^/\s@]+)@")
_UNCLOSED_URL_CRED_RE = re.compile(r"\b([a-zA-Z][a-zA-Z0-9+.-]{0,31}://)([^/\s:@]+:[^/\s@]*)$")
_CONT_TOKEN_RE = re.compile(r"[A-Za-z0-9_-]+")
_CONT_AUTH_HEADER_RE = re.compile(r"[^\s\"',;)}\]]+")
_CONT_QUERY_SECRET_RE = re.compile(r"[^&\s\"'#)]+")
_CONT_URL_CRED_RE = re.compile(r"[^/\s@]+")

# Each entry: (pattern, prefix_group_or_none, continuation_re).
# Ordered to match `redact_secret_like` precedence.
_TRAILING_SECRET_SPECS: tuple[tuple[re.Pattern[str], int | None, re.Pattern[str]], ...] = (
    (_UNCLOSED_URL_CRED_RE, 1, _CONT_URL_CRED_RE),
    (_AUTH_HEADER_RE, 1, _CONT_AUTH_HEADER_RE),
    (_QUERY_SECRET_RE, 1, _CONT_QUERY_SECRET_RE),
    (_SECRET_LIKE, None, _CONT_TOKEN_RE),
)


@dataclass(frozen=True)
class Verdict:
    """The parsed `<agent_status>` block: `error` stops the chain, `success` (or absent) goes on."""

    status: Literal["success", "error"]
    reason: str | None


class VerdictError(Exception):
    """An `<agent_status>` block is present but not valid; the message says why."""


def redact_secret_like(text: str) -> str:
    """Replace secret-like tokens (API keys, PATs, auth headers, URL credentials) with `***`."""
    redacted = _URL_CRED_RE.sub(rf"\1{REDACTED}@", text)
    redacted = _AUTH_HEADER_RE.sub(rf"\1{REDACTED}", redacted)
    redacted = _QUERY_SECRET_RE.sub(rf"\1{REDACTED}", redacted)
    return _SECRET_LIKE.sub(REDACTED, redacted)


def find_trailing_secret(text: str) -> tuple[int, str, re.Pattern[str]] | None:
    """Return `(start, replacement, continuation_re)` for the earliest secret reaching `len(text)`.

    Used by streaming tail buffers to avoid redacting a variable-length secret before its final chunk
    arrives (which would leak the suffix) and to redact+suppress continuation chars if the trailing
    secret itself exceeds the buffer limit.
    """
    end = len(text)
    best: tuple[int, str, re.Pattern[str]] | None = None
    for pattern, prefix_group, cont_re in _TRAILING_SECRET_SPECS:
        for match in pattern.finditer(text):
            if match.end() != end:
                continue
            prefix = match.group(prefix_group) if prefix_group is not None else ""
            candidate = (match.start(), f"{prefix}{REDACTED}", cont_re)
            if best is None or candidate[0] < best[0]:
                best = candidate
    return best


def _clean_reason(text: str) -> str:
    return redact_secret_like(text.strip())[:MAX_REASON_CHARS]


def _parse_block(raw: str) -> Verdict:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise VerdictError(f"invalid JSON: {exc.msg}") from exc
    if not isinstance(data, dict):
        raise VerdictError("the block must contain a JSON object")
    status = data.get("status")
    if status not in VALID_STATUSES:
        raise VerdictError(f"unknown status: {status!r}")
    reason = data.get("reason")
    if reason is not None and not isinstance(reason, str):
        raise VerdictError("field 'reason' must be a string")
    reason_text = _clean_reason(reason) if isinstance(reason, str) else None
    if status == "error":
        reason_text = reason_text or DEFAULT_ERROR_REASON
    elif reason_text == "":
        reason_text = None
    return Verdict(status=status, reason=reason_text)


def extract_verdict(output: str) -> Verdict | None:
    """The last valid `<agent_status>` block of `output`, or None when there is no block.

    Raises `VerdictError` when blocks are present but none is valid (bad JSON, unknown status or a
    non-string reason); the caller then records warning `agent_status_invalid`.
    """
    blocks = VERDICT_BLOCK.findall(output)
    if not blocks:
        return None
    verdict: Verdict | None = None
    last_error: str | None = None
    for raw in blocks:
        try:
            verdict = _parse_block(raw)
        except VerdictError as exc:
            last_error = str(exc)
    if verdict is not None:
        return verdict
    raise VerdictError(last_error or "invalid <agent_status> block")
