"""Multi-provider structured output normalization and diagnostics via Instructor + LiteLLM (feature 034).

Encapsulates model/credential resolution (`AppSettings.structured_output_model_id` -> agent's
`ModelCatalogEntry` + `ProviderProfile` -> inactive `None`), `InstructorMode` selection per `ProviderKind`,
the anti-hallucination discriminated union (`ExtractedResult[T] | UnrecoverableOutput`), secret redaction,
and the `POST /api/v1/settings/structured-output/test` diagnostic probe.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Annotated, Any, Final, Generic, Literal, TypeVar, cast

import instructor
import litellm
from instructor.core.exceptions import InstructorRetryException
from litellm import acompletion as _litellm_acompletion
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import InvalidToken, decrypt
from app.core.harnesses import HARNESS_REGISTRY, get_harness
from app.models import AppSettings, InstructorMode, ModelCatalogEntry, ModelHarness, ProviderKind, ProviderProfile
from app.models.app_settings import SINGLETON_ID
from app.services.errors import NotFoundError, ProviderProfileUnavailableError, ValidationFailed
from app.services.usage import BackendCallUsage

# Disable LiteLLM telemetry and noisy stdout debug banners on module import (research R2, FR-017).
litellm.telemetry = False
litellm.suppress_debug_info = True

# Exposed at module level so tests can monkeypatch either `structured_output.acompletion` or `litellm.acompletion`.
acompletion: Callable[..., Awaitable[Any]] = _litellm_acompletion

DEFAULT_TIMEOUT_SECONDS: Final[float] = 30.0
PROBE_TIMEOUT_SECONDS: Final[float] = 15.0
DEFAULT_MAX_RETRIES: Final[int] = 2

PROFILE_UNAVAILABLE_DETAIL: Final[str] = (
    "Não foi possível usar o perfil de provedor do modelo do agente. Reinforme o token do perfil."
)

EffectiveInstructorMode = Literal["tools", "json", "md_json"]
StructuredCallStatus = Literal["extracted", "unrecoverable", "unavailable", "failed"]

LITELLM_PROVIDER_MAP: Final[dict[ProviderKind, str]] = {
    ProviderKind.ANTHROPIC: "anthropic",
    ProviderKind.OPENAI: "openai",
    ProviderKind.GEMINI: "gemini",
    ProviderKind.DEEPSEEK: "deepseek",
    ProviderKind.OPENROUTER: "openrouter",
    ProviderKind.OLLAMA: "ollama_chat",
    ProviderKind.OPENAI_COMPATIBLE: "openai",
}

_AUTO_MODE_BY_PROVIDER: Final[dict[ProviderKind, tuple[instructor.Mode, EffectiveInstructorMode]]] = {
    ProviderKind.ANTHROPIC: (instructor.Mode.TOOLS, "tools"),
    ProviderKind.OPENAI: (instructor.Mode.TOOLS, "tools"),
    ProviderKind.GEMINI: (instructor.Mode.JSON, "json"),
    ProviderKind.DEEPSEEK: (instructor.Mode.JSON, "json"),
    ProviderKind.OLLAMA: (instructor.Mode.JSON, "json"),
    ProviderKind.OPENROUTER: (instructor.Mode.MD_JSON, "md_json"),
    ProviderKind.OPENAI_COMPATIBLE: (instructor.Mode.MD_JSON, "md_json"),
}

_EXPLICIT_MODES: Final[dict[InstructorMode, tuple[instructor.Mode, EffectiveInstructorMode]]] = {
    InstructorMode.TOOLS: (instructor.Mode.TOOLS, "tools"),
    InstructorMode.JSON: (instructor.Mode.JSON, "json"),
    InstructorMode.MD_JSON: (instructor.Mode.MD_JSON, "md_json"),
}

T = TypeVar("T")


@dataclass(frozen=True)
class ResolvedStructuredModel:
    """Resolved catalog model and decrypted provider credentials for a structured LLM call."""

    model_id: uuid.UUID
    title: str
    identifier: str
    harness: ModelHarness
    provider_profile_id: uuid.UUID
    provider: ProviderKind
    instructor_mode: InstructorMode
    base_url: str | None
    api_key: str = field(repr=False)
    source: Literal["global_settings", "agent_model"] = "global_settings"


@dataclass(frozen=True)
class RawCallMetrics:
    """Token, cost, and latency metrics returned from a `complete_structured` call."""

    model: str
    provider: ProviderKind
    effective_mode: EffectiveInstructorMode
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    provider_cost_usd: float | None = None
    latency_ms: int = 0
    output_chars: int | None = None

    def to_backend_usage(self, *, output_kind: str | None = "json") -> BackendCallUsage:
        return BackendCallUsage(
            model=self.model,
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
            cache_read_tokens=self.cache_read_tokens,
            cache_write_tokens=self.cache_write_tokens,
            provider_cost_usd=self.provider_cost_usd,
            duration_ms=self.latency_ms,
            output_chars=self.output_chars,
            output_kind=output_kind,
        )


class StructuredOutputError(Exception):
    """Redacted error raised when a structured LLM call fails or exhausts validation retries."""

    def __init__(self, message: str, *, metrics: RawCallMetrics | None = None) -> None:
        super().__init__(message)
        self.metrics = metrics


class StructuredOutputTimeoutError(StructuredOutputError, TimeoutError):
    """Redacted timeout raised when a structured LLM call exceeds `timeout` seconds."""


class ExtractedResult(BaseModel, Generic[T]):
    """Successful extraction branch of the anti-hallucination discriminated union (`research.md` R7)."""

    outcome: Literal["extracted"] = "extracted"
    data: T


class UnrecoverableOutput(BaseModel):
    """Refusal/insufficient-content branch preventing fabricated fields (`FR-008`, `SC-002`)."""

    outcome: Literal["unrecoverable"] = "unrecoverable"
    reason: str = Field(min_length=1)

    @field_validator("reason", mode="before")
    @classmethod
    def _strip_reason(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


@dataclass(frozen=True)
class StructuredCallOutcome(Generic[T]):
    """Result returned by `extract_or_fail`, never raising on LLM/timeout/credential errors."""

    status: StructuredCallStatus
    data: T | None = None
    reason: str | None = None
    error: str | None = None
    metrics: RawCallMetrics | None = None
    model: ResolvedStructuredModel | None = None

    @property
    def usage(self) -> BackendCallUsage | None:
        return self.metrics.to_backend_usage() if self.metrics is not None else None


class ProbeResult(BaseModel):
    """Diagnostic result for `POST /api/v1/settings/structured-output/test` (`contracts/rest-api.md` §4)."""

    model_config = ConfigDict(frozen=True)

    ok: bool
    provider: ProviderKind
    model_identifier: str
    effective_mode: EffectiveInstructorMode
    latency_ms: int
    input_tokens: int = 0
    output_tokens: int = 0
    error: str | None = None


class _ProbeSchema(BaseModel):
    status: Literal["ok"] = "ok"
    echo: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def resolve_instructor_mode(
    mode: InstructorMode | str,
    provider: ProviderKind | str,
) -> tuple[instructor.Mode, Literal["tools", "json", "md_json"]]:
    """Resolves the Instructor mode and its API label from `ModelCatalogEntry.instructor_mode` + `ProviderKind`."""
    parsed_mode = mode if isinstance(mode, InstructorMode) else InstructorMode(mode)
    parsed_provider = provider if isinstance(provider, ProviderKind) else ProviderKind(provider)
    if parsed_mode != InstructorMode.AUTO:
        return _EXPLICIT_MODES[parsed_mode]
    return _AUTO_MODE_BY_PROVIDER[parsed_provider]


def redact_secret(text: str, secret: str | None) -> str:
    """Replaces all occurrences of `secret` in `text` with `'***'` (`FR-017`)."""
    if not secret:
        return text
    redacted = text.replace(secret, "***")
    stripped = secret.strip()
    if stripped and stripped != secret:
        redacted = redacted.replace(stripped, "***")
    return redacted


def _build_resolved_model(
    entry: ModelCatalogEntry,
    profile: ProviderProfile,
    *,
    source: Literal["global_settings", "agent_model"],
) -> ResolvedStructuredModel:
    try:
        api_key = decrypt(profile.token_encrypted)
    except InvalidToken:
        raise ProviderProfileUnavailableError(PROFILE_UNAVAILABLE_DETAIL) from None
    base_url = (profile.base_url or "").strip() or None
    return ResolvedStructuredModel(
        model_id=entry.id,
        title=entry.title,
        identifier=entry.identifier,
        harness=ModelHarness(entry.harness),
        provider_profile_id=profile.id,
        provider=ProviderKind(profile.provider),
        instructor_mode=InstructorMode(entry.instructor_mode),
        base_url=base_url,
        api_key=api_key,
        source=source,
    )


async def _load_entry_with_profile(
    session: AsyncSession,
    entry: ModelCatalogEntry | None,
    *,
    source: Literal["global_settings", "agent_model"],
) -> ResolvedStructuredModel | None:
    if entry is None or entry.provider_profile_id is None:
        return None
    if not get_harness(entry.harness).supports_structured_output:
        return None
    profile = await session.get(ProviderProfile, entry.provider_profile_id)
    if profile is None:
        return None
    return _build_resolved_model(entry, profile, source=source)


async def resolve_structured_model(
    session: AsyncSession,
    *,
    agent_model_identifier: str | None = None,
    agent_model_id: uuid.UUID | None = None,
    agent_harness: str | None = None,
) -> ResolvedStructuredModel | None:
    """Resolves the target model for backend structured normalization (`research.md` R6, `FR-012`).

    Resolution order:
    1. Global `AppSettings` (`id = 1`) `structured_output_model_id`, if set and linked to a `ProviderProfile`.
    2. Fallback to the agent's `ModelCatalogEntry` (by `agent_model_id` or `agent_model_identifier`) when it
       supports structured output and has `provider_profile_id != None`.
    3. `None` when neither is configured (backend normalization stays inactive).
    """
    settings_row = await session.get(AppSettings, SINGLETON_ID)
    if settings_row is not None and settings_row.structured_output_model_id is not None:
        global_entry = await session.get(ModelCatalogEntry, settings_row.structured_output_model_id)
        resolved_global = await _load_entry_with_profile(session, global_entry, source="global_settings")
        if resolved_global is not None:
            return resolved_global

    agent_entry: ModelCatalogEntry | None = None
    if agent_model_id is not None:
        agent_entry = await session.get(ModelCatalogEntry, agent_model_id)
    if agent_entry is None and agent_model_identifier:
        if agent_harness is not None:
            if not get_harness(agent_harness).supports_structured_output:
                return None
            agent_entry = await session.scalar(
                select(ModelCatalogEntry).where(
                    ModelCatalogEntry.harness == agent_harness,
                    ModelCatalogEntry.identifier == agent_model_identifier,
                )
            )
        else:
            supported_harnesses = [
                spec.id.value for spec in HARNESS_REGISTRY.values() if spec.supports_structured_output
            ]
            candidates = (
                await session.scalars(
                    select(ModelCatalogEntry).where(
                        ModelCatalogEntry.identifier == agent_model_identifier,
                        ModelCatalogEntry.harness.in_(supported_harnesses),
                    )
                )
            ).all()
            if len(candidates) == 1:
                agent_entry = candidates[0]
            elif candidates:
                agent_entry = next((e for e in candidates if e.harness == ModelHarness.CLAUDE), None)
    return await _load_entry_with_profile(session, agent_entry, source="agent_model")


def _int_value(obj: Any, *names: str) -> int | None:
    if obj is None:
        return None
    for name in names:
        val = obj.get(name) if isinstance(obj, Mapping) else getattr(obj, name, None)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return int(val)
    return None


def _float_value(obj: Any, *names: str) -> float | None:
    if obj is None:
        return None
    for name in names:
        val = obj.get(name) if isinstance(obj, Mapping) else getattr(obj, name, None)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return float(val)
    return None


def _extract_usage_tokens(usage_obj: Any) -> tuple[int, int, int, int]:
    if usage_obj is None:
        return (0, 0, 0, 0)
    input_tokens = max(0, _int_value(usage_obj, "prompt_tokens", "input_tokens") or 0)
    output_tokens = max(0, _int_value(usage_obj, "completion_tokens", "output_tokens") or 0)
    prompt_details = (
        usage_obj.get("prompt_tokens_details")
        if isinstance(usage_obj, Mapping)
        else getattr(usage_obj, "prompt_tokens_details", None)
    )
    cache_read = max(
        0,
        _int_value(usage_obj, "cache_read_input_tokens", "cache_read_tokens")
        or _int_value(prompt_details, "cached_tokens", "cache_read_tokens")
        or 0,
    )
    cache_write = max(
        0,
        _int_value(usage_obj, "cache_creation_input_tokens", "cache_write_tokens")
        or _int_value(prompt_details, "cache_creation_tokens", "cache_write_tokens")
        or 0,
    )
    return (input_tokens, output_tokens, cache_read, cache_write)


def _extract_provider_cost(raw_response: Any, usage_obj: Any) -> float | None:
    if raw_response is not None:
        try:
            cost_val = litellm.completion_cost(completion_response=raw_response)
            if isinstance(cost_val, (int, float)) and not isinstance(cost_val, bool) and cost_val >= 0:
                return float(cost_val)
        except Exception:
            pass
    fallback_cost = _float_value(usage_obj, "cost")
    if fallback_cost is not None and fallback_cost >= 0:
        return fallback_cost
    return None


def _output_char_length(parsed: object) -> int:
    if isinstance(parsed, BaseModel):
        return len(parsed.model_dump_json())
    return len(str(parsed))


async def complete_structured(
    target: ResolvedStructuredModel,
    response_model: type[T],
    *,
    messages: list[dict[str, str]],
    max_retries: int = DEFAULT_MAX_RETRIES,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> tuple[T, RawCallMetrics]:
    """Executes a validated structured completion via `instructor.from_litellm(acompletion)` (`R2`, `FR-005`)."""
    ins_mode, effective_mode = resolve_instructor_mode(target.instructor_mode, target.provider)
    custom_llm_provider = LITELLM_PROVIDER_MAP[target.provider]
    completion_fn = acompletion if acompletion is not _litellm_acompletion else litellm.acompletion
    client = cast(instructor.AsyncInstructor, instructor.from_litellm(completion_fn, mode=ins_mode))

    started = time.perf_counter()
    parsed_any: Any
    raw_response: Any
    try:
        parsed_any, raw_response = await asyncio.wait_for(
            client.create_with_completion(
                messages=cast(Any, messages),
                response_model=response_model,
                model=target.identifier,
                custom_llm_provider=custom_llm_provider,
                api_key=target.api_key,
                api_base=target.base_url,
                temperature=0,
                max_retries=max_retries,
                timeout=timeout,
            ),
            timeout=timeout,
        )
    except TimeoutError as exc:
        latency_ms = max(0, round((time.perf_counter() - started) * 1000))
        raw_msg = redact_secret(str(exc), target.api_key).strip()
        detail = raw_msg or f"Structured output timed out after {timeout:g}s"
        raise StructuredOutputTimeoutError(
            detail,
            metrics=RawCallMetrics(
                model=target.identifier,
                provider=target.provider,
                effective_mode=effective_mode,
                latency_ms=latency_ms,
            ),
        ) from None
    except Exception as exc:
        latency_ms = max(0, round((time.perf_counter() - started) * 1000))
        err_metrics: RawCallMetrics | None = None
        if isinstance(exc, InstructorRetryException):
            total_usage = getattr(exc, "total_usage", None)
            last_completion = getattr(exc, "last_completion", None)
            in_tok, out_tok, c_read, c_write = _extract_usage_tokens(total_usage)
            err_metrics = RawCallMetrics(
                model=target.identifier,
                provider=target.provider,
                effective_mode=effective_mode,
                input_tokens=in_tok,
                output_tokens=out_tok,
                cache_read_tokens=c_read,
                cache_write_tokens=c_write,
                provider_cost_usd=_extract_provider_cost(last_completion, total_usage),
                latency_ms=latency_ms,
            )
        detail = redact_secret(str(exc), target.api_key).strip() or "Structured output call failed"
        raise StructuredOutputError(detail, metrics=err_metrics) from None

    if (
        isinstance(response_model, type)
        and issubclass(response_model, BaseModel)
        and isinstance(parsed_any, BaseModel)
        and type(parsed_any) is not response_model
    ):
        parsed_any = response_model.model_validate(parsed_any.model_dump())

    latency_ms = max(0, round((time.perf_counter() - started) * 1000))
    usage_obj = raw_response.get("usage") if isinstance(raw_response, Mapping) else getattr(raw_response, "usage", None)
    in_tok, out_tok, c_read, c_write = _extract_usage_tokens(usage_obj)
    metrics = RawCallMetrics(
        model=target.identifier,
        provider=target.provider,
        effective_mode=effective_mode,
        input_tokens=in_tok,
        output_tokens=out_tok,
        cache_read_tokens=c_read,
        cache_write_tokens=c_write,
        provider_cost_usd=_extract_provider_cost(raw_response, usage_obj),
        latency_ms=latency_ms,
        output_chars=_output_char_length(parsed_any),
    )
    return cast(T, parsed_any), metrics


def _build_extraction_union(schema: type[T]) -> type[ExtractedResult[T] | UnrecoverableOutput]:
    extracted_cls = ExtractedResult[schema]  # type: ignore[valid-type]
    union_tp: Any = Annotated[extracted_cls | UnrecoverableOutput, Field(discriminator="outcome")]
    return cast(type[ExtractedResult[T] | UnrecoverableOutput], union_tp)


async def extract_or_fail(
    session: AsyncSession,
    schema: type[T],
    *,
    raw_output: str,
    contract_instructions: str,
    agent_model_identifier: str | None = None,
    agent_model_id: uuid.UUID | None = None,
    agent_harness: str | None = None,
    max_retries: int = DEFAULT_MAX_RETRIES,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> StructuredCallOutcome[T]:
    """Normalizes `raw_output` into `schema` or marks it unrecoverable/unavailable/failed (`R7`, `FR-008`)."""
    try:
        target = await resolve_structured_model(
            session,
            agent_model_identifier=agent_model_identifier,
            agent_model_id=agent_model_id,
            agent_harness=agent_harness,
        )
    except ProviderProfileUnavailableError as exc:
        return StructuredCallOutcome(status="failed", error=exc.detail)

    if target is None:
        return StructuredCallOutcome(status="unavailable")

    system_prompt = (
        "You are a deterministic structured-output normalizer operating at temperature 0.\n"
        "Strict rules:\n"
        "1. Extract and normalize ONLY content that is explicitly present in the raw agent output.\n"
        "2. NEVER invent, guess, extrapolate, or fabricate requirements, decisions, cards, questions, "
        "summaries, or facts.\n"
        "3. When the raw agent output is empty, blank, an error or refusal message, or lacks the minimum "
        "substantive content required by the contract instructions, you MUST return outcome='unrecoverable' "
        "with a clear non-empty 'reason'.\n"
        "4. Return outcome='extracted' with 'data' ONLY when the raw output genuinely satisfies the contract.\n\n"
        f"Contract instructions:\n{contract_instructions.strip()}"
    )
    user_prompt = (
        "Normalize the raw agent output below into the target structured contract, "
        "or return outcome='unrecoverable' if the required substance is missing:\n\n"
        f"<raw_agent_output>\n{raw_output}\n</raw_agent_output>"
    )
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    union_model = _build_extraction_union(schema)

    try:
        result, metrics = await complete_structured(
            target,
            union_model,
            messages=messages,
            max_retries=max_retries,
            timeout=timeout,
        )
    except Exception as exc:
        err_metrics = exc.metrics if isinstance(exc, StructuredOutputError) else None
        redacted = redact_secret(str(exc), target.api_key).strip() or "Structured output normalization failed"
        return StructuredCallOutcome(
            status="failed",
            error=redacted,
            metrics=err_metrics,
            model=target,
        )

    if isinstance(result, UnrecoverableOutput):
        return StructuredCallOutcome(
            status="unrecoverable",
            reason=result.reason,
            metrics=metrics,
            model=target,
        )
    return StructuredCallOutcome(
        status="extracted",
        data=result.data,
        metrics=metrics,
        model=target,
    )


async def probe_structured_output(
    session: AsyncSession,
    model_id: uuid.UUID,
    *,
    timeout: float = PROBE_TIMEOUT_SECONDS,
) -> ProbeResult:
    """Runs a real diagnostic structured extraction against `model_id` without recording usage (`R12`, `FR-013`)."""
    entry = await session.get(ModelCatalogEntry, model_id)
    if entry is None:
        raise NotFoundError("Model not found")
    if not get_harness(entry.harness).supports_structured_output:
        raise ValidationFailed(
            "Model harness does not support structured output",
            errors=[{"loc": ["body", "model_id"], "msg": "model harness does not support structured output"}],
        )
    if entry.provider_profile_id is None:
        raise ValidationFailed(
            "Model has no provider profile configured",
            errors=[{"loc": ["body", "model_id"], "msg": "model must have a provider profile configured"}],
        )
    profile = await session.get(ProviderProfile, entry.provider_profile_id)
    if profile is None:
        raise ProviderProfileUnavailableError(PROFILE_UNAVAILABLE_DETAIL)

    target = _build_resolved_model(entry, profile, source="global_settings")
    _, effective_mode = resolve_instructor_mode(target.instructor_mode, target.provider)

    messages = [
        {
            "role": "system",
            "content": "Return the structured diagnostic object with status='ok' and echo='ready'.",
        },
        {
            "role": "user",
            "content": "Execute structured output diagnostic check and echo 'ready'.",
        },
    ]
    started = time.perf_counter()
    try:
        _, metrics = await complete_structured(
            target,
            _ProbeSchema,
            messages=messages,
            max_retries=1,
            timeout=timeout,
        )
    except Exception as exc:
        elapsed_ms = max(0, round((time.perf_counter() - started) * 1000))
        in_tok = 0
        out_tok = 0
        if isinstance(exc, StructuredOutputError) and exc.metrics is not None:
            in_tok = exc.metrics.input_tokens
            out_tok = exc.metrics.output_tokens
            elapsed_ms = exc.metrics.latency_ms or elapsed_ms
        err_msg = redact_secret(str(exc), target.api_key).strip() or "Structured output diagnostic failed"
        return ProbeResult(
            ok=False,
            provider=target.provider,
            model_identifier=target.identifier,
            effective_mode=effective_mode,
            latency_ms=elapsed_ms,
            input_tokens=in_tok,
            output_tokens=out_tok,
            error=err_msg,
        )

    return ProbeResult(
        ok=True,
        provider=target.provider,
        model_identifier=target.identifier,
        effective_mode=metrics.effective_mode,
        latency_ms=metrics.latency_ms,
        input_tokens=metrics.input_tokens,
        output_tokens=metrics.output_tokens,
        error=None,
    )
