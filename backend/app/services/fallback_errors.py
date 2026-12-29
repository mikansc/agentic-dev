"""Pure conservative two-phase fallback failure classifier mirrored from the Runner (RF-11, RF-12, D3).

Used by the control plane to evaluate pre-v17 Runner failures (where only `error` and `output` are
available without `stderr`) using the exact same exclusion and allowlist tables as
`runner/agentic_runner/fallback.py`.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

FallbackReasonCode = Literal[
    "quota_or_rate_limit",
    "provider_or_model_unavailable",
    "model_unavailable_or_no_access",
    "auth_invalid_or_expired",
]

MAX_SUMMARY_CHARS = 300
REDACTED = "***"

# Mirrored from `runner/agentic_runner/verdict.py` so summaries never leak credentials.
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

# Canonical descriptions emitted in PT-BR for UI and operational telemetry.
REASON_LABELS_PT_BR: dict[FallbackReasonCode, str] = {
    "quota_or_rate_limit": "Limite de uso ou cota esgotada no provedor.",
    "model_unavailable_or_no_access": "Modelo indisponível ou sem acesso autorizado.",
    "auth_invalid_or_expired": "Credencial ou login inválido ou expirado no provedor.",
    "provider_or_model_unavailable": "Provedor ou modelo temporariamente indisponível ou com timeout.",
}

# Phase 1: hard exclusion patterns (RF-12). Any match rejects fallback before Phase 2 runs.
EXCLUSION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "policy_refusal",
        re.compile(
            r"\b(?:"
            r"content[_\s-]?policy|"
            r"policy\s+violation|"
            r"violat(?:es|ed|ing)\s+(?:our\s+)?(?:usage|content|safety)\s+policy|"
            r"blocked\s+by\s+(?:safety|content\s+filter)|"
            r"safety\s+(?:filter|policy|refusal|block)|"
            r"refusal|"
            r"cannot\s+fulfill\s+this\s+request\s+due\s+to\s+(?:policy|safety)"
            r")\b",
            re.IGNORECASE,
        ),
    ),
    (
        "context_overflow",
        re.compile(
            r"\b(?:"
            r"context[_\s-]?length[_\s-]?exceeded|"
            r"prompt\s+is\s+too\s+long|"
            r"maximum\s+context\s+length|"
            r"input\s+(?:is\s+)?too\s+long|"
            r"context\s+window(?:\s+(?:exceeded|limit|full))?|"
            r"too\s+many\s+tokens|"
            r"exceeds\s+(?:the\s+)?(?:context|token)\s+limit|"
            r"token\s+limit\s+exceeded"
            r")\b",
            re.IGNORECASE,
        ),
    ),
    (
        "manual_cancellation",
        re.compile(
            r"\b(?:"
            r"cancell?ed\s+by\s+(?:the\s+)?user|"
            r"user\s+cancell?ed|"
            r"operation\s+cancell?ed|"
            r"aborted\s+by\s+(?:the\s+)?user|"
            r"sigterm|"
            r"sigint|"
            r"keyboardinterrupt"
            r")\b",
            re.IGNORECASE,
        ),
    ),
    (
        "permission_denied",
        re.compile(
            r"(?:"
            r"\bpermission[_\s-]denied\b|"
            r"\bdenied\s+\d+\s+action\(s\)|"
            r"\btool\s+permission\s+denied\b|"
            r"\bexige\s+agente\s+com\s+escrita\b"
            r")",
            re.IGNORECASE,
        ),
    ),
    (
        "reviewer_verdict",
        re.compile(
            r"(?:"
            r"\bagent\s+declared\s+error\b|"
            r"\bverdict\s*[:=]\s*error\b"
            r")",
            re.IGNORECASE,
        ),
    ),
    (
        "runner_connection",
        re.compile(
            r"\b(?:"
            r"runner\s+(?:disconnected|offline|lost)|"
            r"lost\s+connection\s+to\s+(?:the\s+)?runner|"
            r"heartbeat\s+timeout"
            r")\b",
            re.IGNORECASE,
        ),
    ),
    (
        "environment_error",
        re.compile(
            r"\b(?:"
            r"command\s+not\s+found|"
            r"executable\s+not\s+found|"
            r"no\s+such\s+file\s+or\s+directory|"
            r"failed\s+to\s+clone|"
            r"git\s+clone\s+failed|"
            r"could\s+not\s+create\s+worktree|"
            r"worktree\s+(?:error|failed)|"
            r"no\s+space\s+left\s+on\s+device|"
            r"enospc"
            r")\b|"
            r"n[ãa]o\s+encontrado\s+nesta\s+m[áa]quina|"
            r"ausente\s+no\s+path",
            re.IGNORECASE,
        ),
    ),
    (
        "format_error",
        re.compile(
            r"(?:"
            r"\binvalid\s+<agent_status>\b|"
            r"\bmissing\s+<handoff>\b|"
            r"\bmalformed\s+handoff\b|"
            r"\binvalid\s+handoff\b|"
            r"\bunexpected\s+output\s+format\b|"
            r"\bschema\s+validation\s+failed\b|"
            r"sa[ií]da\s+inesperada\s+do\s+codex"
            r")",
            re.IGNORECASE,
        ),
    ),
)

# Phase 2: ordered allowlist of the four eligible categories (RF-11, D12).
ALLOWLIST_PATTERNS: tuple[tuple[FallbackReasonCode, tuple[re.Pattern[str], ...]], ...] = (
    (
        "quota_or_rate_limit",
        (
            re.compile(
                r"\b(?:http(?:/\d(?:\.\d)?)?|status(?:\s+code)?|error(?:\s+code)?|code)"
                r"(?:\s*[:=])?\s*429\b",
                re.IGNORECASE,
            ),
            re.compile(r"\b429\s+(?:too\s+many\s+requests|rate[\s_-]?limit|quota)\b", re.IGNORECASE),
            re.compile(r"\brate_limit(?:_error|_exceeded)?\b", re.IGNORECASE),
            re.compile(r"\brate\s+limit(?:ed|ing|\s+exceeded|\s+reached)?\b", re.IGNORECASE),
            re.compile(r"\btoo\s+many\s+requests\b", re.IGNORECASE),
            re.compile(r"\bquota\s+(?:exceeded|exhausted|reached)\b", re.IGNORECASE),
            re.compile(r"\busage\s+limit(?:\s+reached|\s+exceeded)?\b", re.IGNORECASE),
            re.compile(r"\binsufficient_quota\b", re.IGNORECASE),
            re.compile(r"\bresource_exhausted\b", re.IGNORECASE),
            re.compile(r"\bcredit\s+balance\s+(?:is\s+)?(?:too\s+low|exhausted|insufficient|empty|zero)\b", re.IGNORECASE),
            re.compile(r"\bout\s+of\s+credits\b", re.IGNORECASE),
            re.compile(
                r"\b(?:billing|subscription|plan)\s+(?:limit|hard\s+limit|quota|disabled|inactive|past\s+due|exhausted|exceeded)\b",
                re.IGNORECASE,
            ),
            re.compile(
                r"\bexceeded\s+(?:your\s+)?(?:current\s+)?(?:quota|rate\s+limit|usage\s+limit|billing\s+limit)\b",
                re.IGNORECASE,
            ),
            re.compile(r"\bhit\s+(?:your\s+)?(?:usage|rate|session|weekly|daily)\s+limit\b", re.IGNORECASE),
            re.compile(
                r"\b\d+[-\s]?(?:hour|hr|h|hora)s?\s+(?:usage\s+|rate\s+|session\s+)?limit\b",
                re.IGNORECASE,
            ),
            re.compile(r"\blimite\s+de\s+\d+\s*h(?:oras?)?\b", re.IGNORECASE),
            re.compile(r"\byou(?:['’]ve|\s+have)\s+hit\s+your\s+(?:[\w-]+\s+){0,2}limit\b", re.IGNORECASE),
            re.compile(r"\blimit(?:\s+(?:reached|exceeded|hit))?[\s·:;,.()\-–—]{0,8}\bresets?\s+(?:at|in)\b", re.IGNORECASE),
            re.compile(r"\blimite\s+de\s+uso\s+(?:atingido|excedido|esgotado)\b", re.IGNORECASE),
            re.compile(r"\bout\s+of\s+(?:extra\s+)?(?:usage|credits)\b", re.IGNORECASE),
            re.compile(
                r"\b(?:no\s+(?:(?:remaining|available)\s+)?|insufficient\s+|exhausted\s+|depleted\s+|lack\s+of\s+)"
                r"(?:extra\s+)?usage\s+credits?\b",
                re.IGNORECASE,
            ),
            re.compile(
                r"\b(?:extra\s+)?usage\s+credits?\s+(?:are\s+|is\s+)?"
                r"(?:exhausted|depleted|insufficient|empty|zero|unavailable|reached|exceeded)\b",
                re.IGNORECASE,
            ),
            re.compile(r"\b(?:falta\s+de|sem)\s+cr[eé]ditos\s+de\s+uso\b", re.IGNORECASE),
            re.compile(r"\bcr[eé]ditos(?:\s+de\s+uso)?\s+(?:esgotados|insuficientes)\b", re.IGNORECASE),
        ),
    ),
    (
        "model_unavailable_or_no_access",
        (
            re.compile(r"\bmodel_not_found\b", re.IGNORECASE),
            re.compile(r"\bmodel\s+not\s+found\b", re.IGNORECASE),
            re.compile(r"\bmodel\s+(?:is\s+)?(?:currently\s+)?unavailable\b", re.IGNORECASE),
            re.compile(r"\bno\s+access\s+to\s+(?:the\s+|this\s+)?model\b", re.IGNORECASE),
            re.compile(r"\bnot\s+authorized\s+to\s+use\s+(?:the\s+|this\s+)?model\b", re.IGNORECASE),
            re.compile(r"\bdoes\s+not\s+have\s+access\s+to\s+(?:the\s+|this\s+)?model\b", re.IGNORECASE),
            re.compile(
                r"\bmodel\s+['\"`]?(?=[a-zA-Z0-9_.:/-]*[-./:\d])[\w.:/-]+['\"`]?\s+"
                r"(?:not\s+found|is\s+not\s+available|does\s+not\s+exist|is\s+deprecated|has\s+been\s+deprecated|not\s+supported)\b",
                re.IGNORECASE,
            ),
            re.compile(r"\bdeprecated\s+model\b", re.IGNORECASE),
            re.compile(r"\bunknown\s+model\b", re.IGNORECASE),
            re.compile(r"\bunsupported\s+model\b", re.IGNORECASE),
            re.compile(r"\bmodel\s+access\s+denied\b", re.IGNORECASE),
            # Codex CLI: "The 'x' model is not supported when using Codex with a ChatGPT account".
            re.compile(r"\bmodel\s+is\s+not\s+supported\b", re.IGNORECASE),
            re.compile(r"\bmodel\b[^\n]{0,80}\bdo\s+not\s+have\s+access\b", re.IGNORECASE),
        ),
    ),
    (
        "auth_invalid_or_expired",
        (
            re.compile(
                r"\b(?:http(?:/\d(?:\.\d)?)?|status(?:\s+code)?|error(?:\s+code)?|code)"
                r"(?:\s*[:=])?\s*401\b",
                re.IGNORECASE,
            ),
            re.compile(r"\b401\s+unauthorized\b", re.IGNORECASE),
            re.compile(
                r"\b(?:http(?:/\d(?:\.\d)?)?|status(?:\s+code)?|error(?:\s+code)?|code)(?:\s*[:=])?\s*403\b"
                r"[^\n]{0,80}\b(?:auth(?:entication|orization)?|credential(?:s)?|api[\s_-]?key|"
                r"token|oauth|login|logged\s+in|unauthoriz(?:ed)?|unauthenticat(?:ed)?|from\s+(?:the\s+)?provider)\b",
                re.IGNORECASE,
            ),
            re.compile(r"\bauthentication_error\b", re.IGNORECASE),
            re.compile(r"\bauthentication\s+(?:failed|error|required)\b", re.IGNORECASE),
            re.compile(r"\binvalid_api_key\b", re.IGNORECASE),
            re.compile(r"\binvalid\s+api[\s_-]?key\b", re.IGNORECASE),
            re.compile(r"\binvalid\s+(?:auth|access|oauth|bearer)?\s*token\b", re.IGNORECASE),
            re.compile(r"\binvalid\s+credentials?\b", re.IGNORECASE),
            re.compile(
                r"\b(?:api[\s_-]?key|token|credentials?|oauth\s+token|session\s+token)\s+(?:has\s+)?expired\b",
                re.IGNORECASE,
            ),
            re.compile(r"\bexpired\s+(?:api[\s_-]?key|token|credentials?|auth)\b", re.IGNORECASE),
            re.compile(
                r"\bunauthorized\s+(?:api[\s_-]?key|token|credentials?|oauth|client|account|session|"
                r"request\s+to\s+(?:the\s+)?(?:api|provider))\b",
                re.IGNORECASE,
            ),
            re.compile(
                r"\b(?:api|provider|anthropic|openai|gemini|google|vertex|bedrock|llm|oauth)\b"
                r"[^\n]{0,40}\bunauthorized\b",
                re.IGNORECASE,
            ),
            re.compile(r"\blogin\s+required\b", re.IGNORECASE),
            re.compile(r"\bnot\s+logged\s+in\b", re.IGNORECASE),
            re.compile(r"\bunauthenticated\b", re.IGNORECASE),
            re.compile(r"\boauth\s+(?:error|expired|invalid|token\s+expired)\b", re.IGNORECASE),
            # Codex CLI (ChatGPT login): `codex login`, a refresh token that cannot be renewed, "log in again".
            re.compile(r"\bcodex\s+login\b", re.IGNORECASE),
            re.compile(
                r"\b(?:refresh|access)\s+token\b[^\n]{0,80}"
                r"\b(?:expired|revoked|invalid|already\s+used|could\s+not\s+be\s+refreshed)\b",
                re.IGNORECASE,
            ),
            re.compile(r"\b(?:log|sign)[\s-]?in\s+again\b", re.IGNORECASE),
        ),
    ),
    (
        "provider_or_model_unavailable",
        (
            re.compile(
                r"\b(?:http(?:/\d(?:\.\d)?)?|status(?:\s+code)?|error(?:\s+code)?|code)"
                r"(?:\s*[:=])?\s*(?:500|502|503|504|529)\b",
                re.IGNORECASE,
            ),
            re.compile(
                r"\b(?:500\s+internal\s+server\s+error|502\s+bad\s+gateway|503\s+service\s+unavailable|"
                r"504\s+gateway\s+timeout|529\s+overloaded)\b",
                re.IGNORECASE,
            ),
            re.compile(r"\boverloaded_error\b", re.IGNORECASE),
            re.compile(r"\boverloaded\b", re.IGNORECASE),
            re.compile(r"\bservice\s+unavailable\b", re.IGNORECASE),
            re.compile(r"\bbad\s+gateway\b", re.IGNORECASE),
            re.compile(r"\bapi_error\b", re.IGNORECASE),
            re.compile(r"\binternal[_\s]server[_\s]error\b", re.IGNORECASE),
            re.compile(r"\bupstream\s+(?:error|unavailable|timeout|timed\s+out|connect\s+error)\b", re.IGNORECASE),
            re.compile(r"\bprovider\s+(?:error|unavailable|overloaded|timeout|timed\s+out)\b", re.IGNORECASE),
            re.compile(r"\b(?:request|api|gateway|read|upstream|connection)\s+timed\s+out\b", re.IGNORECASE),
            re.compile(r"\b(?:gateway|upstream|read|api|provider)\s+timeout\b", re.IGNORECASE),
            re.compile(r"\bconnection\s+reset(?:\s+by\s+peer)?\b", re.IGNORECASE),
            re.compile(r"\b(?:etimedout|econnreset)\b", re.IGNORECASE),
            re.compile(r"\btemporarily\s+unavailable\b", re.IGNORECASE),
            # Codex CLI: dropped stream, model at capacity, high demand.
            re.compile(r"\bstream\s+disconnected\s+before\s+completion\b", re.IGNORECASE),
            re.compile(r"\bmodel\s+is\s+at\s+capacity\b", re.IGNORECASE),
            re.compile(r"\bexperiencing\s+high\s+demand\b", re.IGNORECASE),
        ),
    ),
)

_REASON_PRIORITY: dict[FallbackReasonCode, int] = {
    reason_code: index for index, (reason_code, _patterns) in enumerate(ALLOWLIST_PATTERNS)
}

_ELIGIBLE_SUBTYPES: dict[str, FallbackReasonCode] = {
    "resource_exhausted": "quota_or_rate_limit",
    "rate_limit": "quota_or_rate_limit",
    "rate_limit_error": "quota_or_rate_limit",
    "insufficient_quota": "quota_or_rate_limit",
    "model_not_found": "model_unavailable_or_no_access",
    "authentication_error": "auth_invalid_or_expired",
    "invalid_api_key": "auth_invalid_or_expired",
    "unauthenticated": "auth_invalid_or_expired",
    "overloaded_error": "provider_or_model_unavailable",
    "overloaded": "provider_or_model_unavailable",
    "unavailable": "provider_or_model_unavailable",
    "service_unavailable": "provider_or_model_unavailable",
    "api_error": "provider_or_model_unavailable",
    "internal_server_error": "provider_or_model_unavailable",
    "deadline_exceeded": "provider_or_model_unavailable",
}


@dataclass(frozen=True)
class FallbackTrigger:
    """Structured result emitted when a failure is eligible for model fallback."""

    reason_code: FallbackReasonCode
    summary_pt_br: str


# Pre-v17/executor `AgentFailed` message wrapping the agent's free-form output:
# `Agent '<name>' reported an error: <parser.output[:500]>`. The suffix is untrusted prose (e.g. agy's
# `response`) and must not feed the allowlist, unless it starts with the Claude CLI `API Error` marker.
_AGENT_REPORTED_ERROR_RE = re.compile(r"\AAgent '[^\n]*?' reported an error:")
_TRUSTED_AGENT_ERROR_PREFIX_RE = re.compile(r"\A\s*API Error\b", re.IGNORECASE)


def strip_untrusted_agent_output(error_text: str | None) -> str | None:
    """Drop the free-form agent output appended to an `Agent '<name>' reported an error:` message."""
    if not error_text:
        return error_text
    match = _AGENT_REPORTED_ERROR_RE.match(error_text)
    if match is None:
        return error_text
    suffix = error_text[match.end() :]
    if _TRUSTED_AGENT_ERROR_PREFIX_RE.match(suffix):
        return error_text
    return match.group(0)


def redact_text(text: str, secrets: Sequence[str] = ()) -> str:
    """Redact explicit secret values and secret-like tokens (API keys, PATs, auth headers, URL credentials)."""
    redacted = text
    for secret in secrets:
        if secret:
            redacted = redacted.replace(secret, REDACTED)
    redacted = _URL_CRED_RE.sub(rf"\1{REDACTED}@", redacted)
    redacted = _AUTH_HEADER_RE.sub(rf"\1{REDACTED}", redacted)
    redacted = _QUERY_SECRET_RE.sub(rf"\1{REDACTED}", redacted)
    return _SECRET_LIKE.sub(REDACTED, redacted)


def _sanitize_summary(reason_code: FallbackReasonCode, excerpt: str | None) -> str:
    label = REASON_LABELS_PT_BR[reason_code]
    if not excerpt:
        return label[:MAX_SUMMARY_CHARS]
    compact = " ".join(excerpt.split())
    if not compact:
        return label[:MAX_SUMMARY_CHARS]
    combined = f"{label} Detalhe: {compact}"
    if len(combined) <= MAX_SUMMARY_CHARS:
        return combined
    return combined[: MAX_SUMMARY_CHARS - 1].rstrip() + "…"


def _build_corpus(
    *,
    error_subtype: str | None,
    error_details: Sequence[str],
    error_text: str | None,
    stderr_text: str | None,
    output_text: str | None,
    secrets: Sequence[str],
) -> tuple[str, list[str]]:
    parts: list[str] = []
    for raw in (error_subtype, *error_details, error_text, stderr_text, output_text):
        if not raw:
            continue
        cleaned = redact_text(raw, secrets).strip()
        if cleaned:
            parts.append(cleaned)
    return "\n".join(parts), parts


def _extract_matching_line(parts: Sequence[str], pattern: re.Pattern[str]) -> str | None:
    for part in parts:
        for line in part.splitlines():
            stripped = line.strip()
            if stripped and pattern.search(stripped):
                return stripped
    return None


def classify_failure_text(
    *,
    error_subtype: str | None = None,
    error_details: Sequence[str] = (),
    error_text: str | None = None,
    stderr_text: str | None = None,
    output_text: str | None = None,
    secrets: Sequence[str] = (),
    cancelled: bool = False,
    permission_denied: bool = False,
    verdict_error: bool = False,
    connection_lost: bool = False,
    environment_error: bool = False,
    format_error: bool = False,
) -> FallbackTrigger | None:
    """Classify a failure from redacted text and structural flags using the two-phase pipeline."""
    if cancelled or permission_denied or verdict_error or connection_lost or environment_error or format_error:
        return None

    corpus, parts = _build_corpus(
        error_subtype=error_subtype,
        error_details=error_details,
        error_text=error_text,
        stderr_text=stderr_text,
        output_text=output_text,
        secrets=secrets,
    )
    if not corpus:
        return None

    # Phase 1: hard exclusions always win over any allowlist match.
    for _name, pattern in EXCLUSION_PATTERNS:
        if pattern.search(corpus):
            return None

    # Phase 2a: exact structured subtype/code match when present (e.g. `UNAVAILABLE`, `RESOURCE_EXHAUSTED`).
    subtype_trigger: FallbackTrigger | None = None
    if error_subtype:
        cleaned_sub = redact_text(error_subtype, secrets).strip()
        normalized_sub = cleaned_sub.lower()
        if normalized_sub in _ELIGIBLE_SUBTYPES:
            reason_code = _ELIGIBLE_SUBTYPES[normalized_sub]
            excerpt = next((p for p in parts if p != cleaned_sub), cleaned_sub)
            subtype_trigger = FallbackTrigger(
                reason_code=reason_code,
                summary_pt_br=_sanitize_summary(reason_code, excerpt),
            )

    # Phase 2b: ordered allowlist regex match.
    pattern_trigger: FallbackTrigger | None = None
    for reason_code, patterns in ALLOWLIST_PATTERNS:
        for pattern in patterns:
            match = pattern.search(corpus)
            if match is not None:
                excerpt = _extract_matching_line(parts, pattern) or match.group(0)
                pattern_trigger = FallbackTrigger(
                    reason_code=reason_code,
                    summary_pt_br=_sanitize_summary(reason_code, excerpt),
                )
                break
        if pattern_trigger is not None:
            break

    # Respect D12 category precedence across both Phase 2a and Phase 2b matches.
    if subtype_trigger is not None and pattern_trigger is not None:
        if _REASON_PRIORITY[pattern_trigger.reason_code] < _REASON_PRIORITY[subtype_trigger.reason_code]:
            return pattern_trigger
        return subtype_trigger
    return subtype_trigger or pattern_trigger


def classify_pre_v17_failure(
    *,
    error: str | None = None,
    output: str | None = None,
    outcome: str | None = None,
    permission_denied: bool = False,
    format_error: bool = False,
    cancelled: bool = False,
    connection_lost: bool = False,
) -> FallbackTrigger | None:
    """Evaluate a pre-v17 `AGENT_RUN_FINISHED` failure payload without `stderr`.

    Free-form `output` is intentionally excluded from allowlist matching (mirroring the Runner's
    `classify_failure`) so prose, code, or markdown citing HTTP codes cannot trigger false-positive
    fallbacks on generic errors. The same applies to the agent output the Runner appends to
    `Agent '<name>' reported an error: ...`, which is stripped unless it starts with `API Error`.
    """
    _ = output
    return classify_failure_text(
        error_text=strip_untrusted_agent_output(error),
        verdict_error=(outcome == "error"),
        permission_denied=permission_denied,
        format_error=format_error,
        cancelled=cancelled,
        connection_lost=connection_lost,
    )


# Why a pre-v17 runner's step could not try its fallback (D2, RF-14): set by the cloud on `fallback_info.error`.
OUTDATED_RUNNER_DETAIL = (
    "não executado: o Runner desta máquina está desatualizado e não suporta modelo de fallback. "
    "Atualize o agentic-runner."
)


def fallback_label(info: Mapping[str, Any]) -> str:
    """How a failure message names the fallback model: its catalog title, else its identifier."""
    return str(info.get("title") or info.get("model") or "fallback")


def compose_failure(primary_error: str | None, label: str, fallback_error: str | None) -> str:
    """The step error when the primary and its fallback both failed: both reasons, primary first (RF-15, D4).

    Mirrors `compose_failure` of the runner (`agentic_runner/fallback.py`); both inputs are already redacted."""
    primary = (primary_error or "Agent job failed").strip()
    detail = (fallback_error or "falhou").strip()
    return f"Modelo principal: {primary}\nModelo de fallback ({label}): {detail}"
