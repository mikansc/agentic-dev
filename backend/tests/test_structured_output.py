"""Unit tests for multi-provider structured output normalization and diagnostics (feature 034, T008/T009)."""

import asyncio
import json
import uuid
from typing import Any

import instructor
import litellm
import pytest
from litellm.types.utils import (
    ChatCompletionMessageToolCall,
    Choices,
    Function,
    Message,
    ModelResponse,
    Usage,
)
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import encrypt
from app.core.database import db
from app.models import (
    AppSettings,
    InstructorMode,
    ModelCatalogEntry,
    ModelHarness,
    ProviderKind,
    ProviderProfile,
    UsageRecord,
)
from app.models.app_settings import SINGLETON_ID
from app.services import structured_output
from app.services.errors import (
    NotFoundError,
    ProviderProfileUnavailableError,
    ValidationFailed,
)
from app.services.structured_output import (
    DEFAULT_MAX_RETRIES,
    DEFAULT_TIMEOUT_SECONDS,
    LITELLM_PROVIDER_MAP,
    PROBE_TIMEOUT_SECONDS,
    ExtractedResult,
    ProbeResult,
    RawCallMetrics,
    ResolvedStructuredModel,
    StructuredCallOutcome,
    StructuredOutputError,
    StructuredOutputTimeoutError,
    UnrecoverableOutput,
    complete_structured,
    extract_or_fail,
    probe_structured_output,
    redact_secret,
    resolve_instructor_mode,
    resolve_structured_model,
)
from tests.conftest import reset_database


class SampleContract(BaseModel):
    summary: str = Field(min_length=3)
    items: list[str] = Field(default_factory=list)


@pytest.fixture
def configured_db(database_url: str) -> None:
    reset_database(database_url)


async def _seed_profile_and_model(
    session: AsyncSession,
    *,
    title: str = "Normalizer Model",
    identifier: str = "gemini-2.5-flash",
    provider: ProviderKind = ProviderKind.GEMINI,
    harness: ModelHarness = ModelHarness.LITELLM,
    instructor_mode: InstructorMode = InstructorMode.AUTO,
    base_url: str | None = None,
    token: str = "sk-super-secret-token-12345",
    raw_encrypted_token: str | None = None,
) -> tuple[ProviderProfile, ModelCatalogEntry]:
    profile = ProviderProfile(
        name=f"Profile-{uuid.uuid4().hex[:8]}",
        provider=provider,
        base_url=base_url,
        token_encrypted=raw_encrypted_token if raw_encrypted_token is not None else encrypt(token),
    )
    session.add(profile)
    await session.flush()

    model = ModelCatalogEntry(
        title=title,
        identifier=identifier,
        harness=harness,
        instructor_mode=instructor_mode,
        provider_profile_id=profile.id,
    )
    session.add(model)
    await session.flush()
    return profile, model


def _tool_response(
    payload: dict[str, Any],
    *,
    tool_name: str = "Response",
    prompt_tokens: int = 80,
    completion_tokens: int = 25,
    cache_read_tokens: int = 0,
    cache_write_tokens: int = 0,
) -> ModelResponse:
    tc = ChatCompletionMessageToolCall(
        id="call_1",
        type="function",
        function=Function(name=tool_name, arguments=json.dumps(payload)),
    )
    return ModelResponse(
        id="resp_tools",
        choices=[Choices(index=0, message=Message(role="assistant", content=None, tool_calls=[tc]))],
        usage=Usage(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
            cache_read_input_tokens=cache_read_tokens,
            cache_creation_input_tokens=cache_write_tokens,
        ),
    )


def _json_response(
    payload: dict[str, Any] | str,
    *,
    markdown_fence: bool = False,
    prompt_tokens: int = 64,
    completion_tokens: int = 18,
    cache_read_tokens: int = 0,
    cache_write_tokens: int = 0,
) -> ModelResponse:
    raw = payload if isinstance(payload, str) else json.dumps(payload)
    content = f"```json\n{raw}\n```" if markdown_fence else raw
    return ModelResponse(
        id="resp_json",
        choices=[Choices(index=0, message=Message(role="assistant", content=content))],
        usage=Usage(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
            cache_read_input_tokens=cache_read_tokens,
            cache_creation_input_tokens=cache_write_tokens,
        ),
    )


def test_module_litellm_flags_and_constants() -> None:
    assert getattr(litellm, "telemetry") is False
    assert litellm.suppress_debug_info is True
    assert DEFAULT_TIMEOUT_SECONDS == 30.0
    assert PROBE_TIMEOUT_SECONDS == 15.0
    assert DEFAULT_MAX_RETRIES == 2


def test_provider_map_covers_all_seven_providers() -> None:
    expected: dict[ProviderKind, str] = {
        ProviderKind.ANTHROPIC: "anthropic",
        ProviderKind.OPENAI: "openai",
        ProviderKind.GEMINI: "gemini",
        ProviderKind.DEEPSEEK: "deepseek",
        ProviderKind.OPENROUTER: "openrouter",
        ProviderKind.OLLAMA: "ollama_chat",
        ProviderKind.OPENAI_COMPATIBLE: "openai",
    }
    assert LITELLM_PROVIDER_MAP == expected
    assert set(LITELLM_PROVIDER_MAP) == set(ProviderKind)


@pytest.mark.parametrize(
    ("provider", "expected_mode", "expected_label"),
    [
        (ProviderKind.ANTHROPIC, instructor.Mode.TOOLS, "tools"),
        (ProviderKind.OPENAI, instructor.Mode.TOOLS, "tools"),
        (ProviderKind.GEMINI, instructor.Mode.JSON, "json"),
        (ProviderKind.DEEPSEEK, instructor.Mode.JSON, "json"),
        (ProviderKind.OLLAMA, instructor.Mode.JSON, "json"),
        (ProviderKind.OPENROUTER, instructor.Mode.MD_JSON, "md_json"),
        (ProviderKind.OPENAI_COMPATIBLE, instructor.Mode.MD_JSON, "md_json"),
    ],
)
def test_resolve_instructor_mode_auto_per_provider(
    provider: ProviderKind,
    expected_mode: instructor.Mode,
    expected_label: str,
) -> None:
    assert resolve_instructor_mode(InstructorMode.AUTO, provider) == (expected_mode, expected_label)
    assert resolve_instructor_mode("auto", provider.value) == (expected_mode, expected_label)


@pytest.mark.parametrize(
    ("explicit_mode", "expected_mode", "expected_label"),
    [
        (InstructorMode.TOOLS, instructor.Mode.TOOLS, "tools"),
        (InstructorMode.JSON, instructor.Mode.JSON, "json"),
        (InstructorMode.MD_JSON, instructor.Mode.MD_JSON, "md_json"),
    ],
)
@pytest.mark.parametrize("provider", list(ProviderKind))
def test_resolve_instructor_mode_explicit_overrides_all_providers(
    explicit_mode: InstructorMode,
    expected_mode: instructor.Mode,
    expected_label: str,
    provider: ProviderKind,
) -> None:
    assert resolve_instructor_mode(explicit_mode, provider) == (expected_mode, expected_label)


def test_redact_secret_replaces_tokens_safely() -> None:
    assert redact_secret("Bearer sk-abc-123 failed: key=sk-abc-123", "sk-abc-123") == "Bearer *** failed: key=***"
    assert redact_secret("Plain error without secret", None) == "Plain error without secret"
    assert redact_secret("Plain error with empty secret", "") == "Plain error with empty secret"


def test_unrecoverable_output_requires_non_blank_reason() -> None:
    valid = UnrecoverableOutput(reason="  Agent returned an empty answer  ")
    assert valid.outcome == "unrecoverable"
    assert valid.reason == "Agent returned an empty answer"

    with pytest.raises(ValidationError):
        UnrecoverableOutput(reason="")

    with pytest.raises(ValidationError):
        UnrecoverableOutput(reason="   ")


async def test_resolve_structured_model_precedence_and_fallbacks(configured_db: None) -> None:
    async with db.session() as session:
        _, global_model = await _seed_profile_and_model(
            session,
            title="Global Gemini",
            identifier="gemini-2.5-flash",
            provider=ProviderKind.GEMINI,
            harness=ModelHarness.LITELLM,
            token="global-token-xyz",
        )
        _, agent_model = await _seed_profile_and_model(
            session,
            title="Agent Sonnet",
            identifier="claude-sonnet-4-5",
            provider=ProviderKind.ANTHROPIC,
            harness=ModelHarness.CLAUDE,
            base_url="https://anthropic-proxy.example.com",
            token="agent-token-abc",
        )
        local_cli_model = ModelCatalogEntry(
            title="Local CLI Opus",
            identifier="claude-opus-4-6",
            harness=ModelHarness.CLAUDE,
            provider_profile_id=None,
        )
        session.add(local_cli_model)
        await session.commit()

        # 1. No global setting -> falls back to agent model (by id or identifier) when it has a profile.
        by_id = await resolve_structured_model(session, agent_model_id=agent_model.id)
        assert by_id is not None
        assert by_id.model_id == agent_model.id
        assert by_id.identifier == "claude-sonnet-4-5"
        assert by_id.provider == ProviderKind.ANTHROPIC
        assert by_id.base_url == "https://anthropic-proxy.example.com"
        assert by_id.api_key == "agent-token-abc"
        assert by_id.source == "agent_model"
        assert "agent-token-abc" not in repr(by_id)

        by_ident = await resolve_structured_model(session, agent_model_identifier="claude-sonnet-4-5")
        assert by_ident is not None
        assert by_ident.model_id == agent_model.id
        assert by_ident.source == "agent_model"

        # 2. No global setting and agent uses a profile-less CLI model (or no model) -> None.
        assert await resolve_structured_model(session, agent_model_id=local_cli_model.id) is None
        assert await resolve_structured_model(session, agent_model_identifier="claude-opus-4-6") is None
        assert await resolve_structured_model(session, agent_model_identifier="unknown-model") is None
        assert await resolve_structured_model(session) is None

        # 3. Global AppSettings.structured_output_model_id set -> overrides agent model.
        session.add(AppSettings(id=SINGLETON_ID, structured_output_model_id=global_model.id))
        await session.commit()

        resolved_global = await resolve_structured_model(
            session,
            agent_model_id=agent_model.id,
            agent_model_identifier="claude-sonnet-4-5",
        )
        assert resolved_global is not None
        assert resolved_global.model_id == global_model.id
        assert resolved_global.identifier == "gemini-2.5-flash"
        assert resolved_global.provider == ProviderKind.GEMINI
        assert resolved_global.base_url is None
        assert resolved_global.api_key == "global-token-xyz"
        assert resolved_global.source == "global_settings"
        assert "global-token-xyz" not in repr(resolved_global)


async def test_resolve_structured_model_corrupted_token_raises_unavailable(configured_db: None) -> None:
    async with db.session() as session:
        _, broken_model = await _seed_profile_and_model(
            session,
            title="Broken Token Model",
            identifier="gpt-4o-mini",
            provider=ProviderKind.OPENAI,
            raw_encrypted_token="not-a-valid-fernet-ciphertext",
        )
        await session.commit()

        with pytest.raises(ProviderProfileUnavailableError) as exc_info:
            await resolve_structured_model(session, agent_model_id=broken_model.id)
        assert "not-a-valid-fernet-ciphertext" not in str(exc_info.value)

        outcome = await extract_or_fail(
            session,
            SampleContract,
            raw_output="Summary of work done",
            contract_instructions="Extract summary.",
            agent_model_id=broken_model.id,
        )
        assert outcome.status == "failed"
        assert outcome.error is not None
        assert "not-a-valid-fernet-ciphertext" not in outcome.error


@pytest.mark.parametrize("provider", list(ProviderKind))
async def test_complete_structured_routes_all_seven_providers(
    monkeypatch: pytest.MonkeyPatch,
    provider: ProviderKind,
) -> None:
    captured: dict[str, Any] = {}

    async def fake_acompletion(**kwargs: Any) -> ModelResponse:
        captured.update(kwargs)
        _, mode_label = resolve_instructor_mode(InstructorMode.AUTO, provider)
        body = {"summary": "Normalized summary", "items": ["a"]}
        if mode_label == "tools":
            tool_name = kwargs["tools"][0]["function"]["name"]
            return _tool_response(body, tool_name=tool_name, cache_read_tokens=12, cache_write_tokens=4)
        if mode_label == "md_json":
            return _json_response(body, markdown_fence=True, cache_read_tokens=12, cache_write_tokens=4)
        return _json_response(body, markdown_fence=False, cache_read_tokens=12, cache_write_tokens=4)

    monkeypatch.setattr(structured_output, "acompletion", fake_acompletion)
    monkeypatch.setattr(litellm, "completion_cost", lambda **_kw: 0.00125)

    base_url = "http://localhost:11434" if provider in (ProviderKind.OLLAMA, ProviderKind.OPENAI_COMPATIBLE) else None
    target = ResolvedStructuredModel(
        model_id=uuid.uuid4(),
        title=f"Model {provider}",
        identifier="model-v1",
        harness=ModelHarness.LITELLM,
        provider_profile_id=uuid.uuid4(),
        provider=provider,
        instructor_mode=InstructorMode.AUTO,
        base_url=base_url,
        api_key="sk-provider-secret",
    )

    parsed, metrics = await complete_structured(
        target,
        SampleContract,
        messages=[{"role": "user", "content": "Normalize this"}],
    )

    assert parsed == SampleContract(summary="Normalized summary", items=["a"])
    assert captured["model"] == "model-v1"
    assert captured["custom_llm_provider"] == LITELLM_PROVIDER_MAP[provider]
    assert captured["api_key"] == "sk-provider-secret"
    assert captured["api_base"] == base_url
    assert captured["temperature"] == 0
    assert captured["timeout"] == DEFAULT_TIMEOUT_SECONDS
    assert isinstance(metrics, RawCallMetrics)
    assert metrics.provider == provider
    assert metrics.effective_mode == resolve_instructor_mode(InstructorMode.AUTO, provider)[1]
    assert metrics.cache_read_tokens == 12
    assert metrics.cache_write_tokens == 4
    assert metrics.provider_cost_usd == 0.00125
    backend_usage = metrics.to_backend_usage()
    assert backend_usage.model == "model-v1"
    assert backend_usage.provider_cost_usd == 0.00125


async def test_complete_structured_retries_on_validation_error_and_suppresses_cost_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attempts = 0

    async def flaky_acompletion(**kwargs: Any) -> ModelResponse:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            # `summary` has min_length=3 -> triggers Pydantic ValidationError retry inside Instructor.
            return _json_response({"summary": "no", "items": []}, prompt_tokens=30, completion_tokens=10)
        return _json_response({"summary": "Valid after retry", "items": ["x"]}, prompt_tokens=45, completion_tokens=15)

    def broken_cost(**_kwargs: Any) -> float:
        raise ValueError("Unmapped custom model")

    monkeypatch.setattr(structured_output, "acompletion", flaky_acompletion)
    monkeypatch.setattr(litellm, "completion_cost", broken_cost)

    target = ResolvedStructuredModel(
        model_id=uuid.uuid4(),
        title="DeepSeek Chat",
        identifier="deepseek-chat",
        harness=ModelHarness.LITELLM,
        provider_profile_id=uuid.uuid4(),
        provider=ProviderKind.DEEPSEEK,
        instructor_mode=InstructorMode.JSON,
        base_url=None,
        api_key="sk-deepseek-key",
    )

    parsed, metrics = await complete_structured(
        target,
        SampleContract,
        messages=[{"role": "user", "content": "Fix format"}],
        max_retries=2,
    )

    assert attempts == 2
    assert parsed.summary == "Valid after retry"
    assert metrics.input_tokens == 75
    assert metrics.output_tokens == 25
    assert metrics.provider_cost_usd is None


async def test_extract_or_fail_extracted_vs_unrecoverable_and_unavailable(
    configured_db: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with db.session() as session:
        # 1. Inactive when no model/profile exists.
        inactive: StructuredCallOutcome[SampleContract] = await extract_or_fail(
            session,
            SampleContract,
            raw_output="Some text",
            contract_instructions="Extract summary.",
        )
        assert inactive.status == "unavailable"
        assert inactive.data is None
        assert inactive.metrics is None
        assert inactive.usage is None

        _, model = await _seed_profile_and_model(
            session,
            title="Gemini Normalizer",
            identifier="gemini-2.5-flash",
            provider=ProviderKind.GEMINI,
            instructor_mode=InstructorMode.JSON,
            token="sk-gemini-secret",
        )
        session.add(AppSettings(id=SINGLETON_ID, structured_output_model_id=model.id))
        await session.commit()

        # 2. ExtractedResult path when raw output has substantive content.
        async def return_extracted(**_kwargs: Any) -> ModelResponse:
            return _json_response(
                {
                    "content": {
                        "outcome": "extracted",
                        "data": {"summary": "Implemented OAuth callback", "items": ["tests green"]},
                    }
                },
                prompt_tokens=110,
                completion_tokens=28,
            )

        monkeypatch.setattr(structured_output, "acompletion", return_extracted)
        extracted = await extract_or_fail(
            session,
            SampleContract,
            raw_output="Implemented OAuth callback; tests green.",
            contract_instructions="Extract summary and items.",
        )
        assert extracted.status == "extracted"
        assert isinstance(extracted, ExtractedResult) is False
        assert extracted.data == SampleContract(summary="Implemented OAuth callback", items=["tests green"])
        assert extracted.reason is None
        assert extracted.error is None
        assert extracted.metrics is not None
        assert extracted.metrics.input_tokens == 110
        assert extracted.usage is not None
        assert extracted.usage.input_tokens == 110

        # 3. SC-002: UnrecoverableOutput path when raw output is empty/refusal -> zero hallucination.
        async def return_unrecoverable(**_kwargs: Any) -> ModelResponse:
            return _json_response(
                {
                    "content": {
                        "outcome": "unrecoverable",
                        "reason": "Raw output is a refusal without any summary or items.",
                    }
                },
                prompt_tokens=95,
                completion_tokens=16,
            )

        monkeypatch.setattr(structured_output, "acompletion", return_unrecoverable)
        unrecoverable = await extract_or_fail(
            session,
            SampleContract,
            raw_output="I cannot fulfill this request.",
            contract_instructions="Extract summary and items.",
        )
        assert unrecoverable.status == "unrecoverable"
        assert unrecoverable.data is None
        assert unrecoverable.reason == "Raw output is a refusal without any summary or items."
        assert unrecoverable.error is None
        assert unrecoverable.metrics is not None
        assert unrecoverable.metrics.output_tokens == 16


async def test_timeout_override_and_token_redaction(
    configured_db: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret_token = "sk-top-secret-credential-999"

    async with db.session() as session:
        _, model = await _seed_profile_and_model(
            session,
            title="OpenAI Fast",
            identifier="gpt-4o-mini",
            provider=ProviderKind.OPENAI,
            token=secret_token,
        )
        session.add(AppSettings(id=SINGLETON_ID, structured_output_model_id=model.id))
        await session.commit()

        target = await resolve_structured_model(session)
        assert target is not None

        # 1. Fast timeout override aborts slow calls promptly.
        async def slow_acompletion(**_kwargs: Any) -> ModelResponse:
            await asyncio.sleep(5.0)
            return _json_response({"summary": "never"})

        monkeypatch.setattr(structured_output, "acompletion", slow_acompletion)
        with pytest.raises(StructuredOutputTimeoutError) as timeout_exc:
            await complete_structured(
                target,
                SampleContract,
                messages=[{"role": "user", "content": "hi"}],
                timeout=0.05,
            )
        assert isinstance(timeout_exc.value, TimeoutError)
        assert secret_token not in str(timeout_exc.value)

        timed_out_outcome = await extract_or_fail(
            session,
            SampleContract,
            raw_output="Some raw output",
            contract_instructions="Extract summary.",
            timeout=0.05,
        )
        assert timed_out_outcome.status == "failed"
        assert timed_out_outcome.error is not None
        assert secret_token not in timed_out_outcome.error

        # 2. FR-017: Provider exception leaking api_key in its message is redacted everywhere.
        async def leaking_acompletion(**kwargs: Any) -> ModelResponse:
            raise RuntimeError(f"401 Unauthorized for Authorization: Bearer {kwargs['api_key']}")

        monkeypatch.setattr(structured_output, "acompletion", leaking_acompletion)
        with pytest.raises(StructuredOutputError) as leak_exc:
            await complete_structured(
                target,
                SampleContract,
                messages=[{"role": "user", "content": "hi"}],
            )
        assert secret_token not in str(leak_exc.value)
        assert "***" in str(leak_exc.value)
        assert leak_exc.value.__cause__ is None

        leaked_outcome = await extract_or_fail(
            session,
            SampleContract,
            raw_output="Some raw output",
            contract_instructions="Extract summary.",
        )
        assert leaked_outcome.status == "failed"
        assert leaked_outcome.error is not None
        assert secret_token not in leaked_outcome.error
        assert "***" in leaked_outcome.error


async def test_probe_structured_output_validation_success_and_redacted_failure(
    configured_db: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret_token = "AIzaSySecretProbeKey777"

    async with db.session() as session:
        # 1. Missing model -> NotFoundError.
        with pytest.raises(NotFoundError):
            await probe_structured_output(session, uuid.uuid4())

        # 2. Model without provider_profile_id -> ValidationFailed on body.model_id.
        no_profile_model = ModelCatalogEntry(
            title="CLI Only",
            identifier="claude-sonnet-4-5",
            harness=ModelHarness.CLAUDE,
            provider_profile_id=None,
        )
        session.add(no_profile_model)
        await session.flush()

        with pytest.raises(ValidationFailed) as val_exc:
            await probe_structured_output(session, no_profile_model.id)
        assert val_exc.value.extra.get("errors") == [
            {"loc": ["body", "model_id"], "msg": "model must have a provider profile configured"}
        ]

        # 3. Undecryptable token -> ProviderProfileUnavailableError.
        _, broken_model = await _seed_profile_and_model(
            session,
            title="Corrupt Probe",
            identifier="gemini-pro",
            provider=ProviderKind.GEMINI,
            raw_encrypted_token="corrupt-ciphertext",
        )
        with pytest.raises(ProviderProfileUnavailableError):
            await probe_structured_output(session, broken_model.id)

        # 4. Successful probe -> ok=True, max_retries=1, zero UsageRecords written.
        _, healthy_model = await _seed_profile_and_model(
            session,
            title="Gemini Flash Probe",
            identifier="gemini-2.5-flash",
            provider=ProviderKind.GEMINI,
            instructor_mode=InstructorMode.AUTO,
            token=secret_token,
        )
        await session.commit()

        seen_kwargs: dict[str, Any] = {}

        async def ok_probe(**kwargs: Any) -> ModelResponse:
            seen_kwargs.update(kwargs)
            return _json_response({"status": "ok", "echo": "ready"}, prompt_tokens=94, completion_tokens=18)

        monkeypatch.setattr(structured_output, "acompletion", ok_probe)
        ok_result: ProbeResult = await probe_structured_output(session, healthy_model.id)
        assert ok_result.ok is True
        assert ok_result.provider == ProviderKind.GEMINI
        assert ok_result.model_identifier == "gemini-2.5-flash"
        assert ok_result.effective_mode == "json"
        assert ok_result.latency_ms >= 0
        assert ok_result.input_tokens == 94
        assert ok_result.output_tokens == 18
        assert ok_result.error is None
        assert seen_kwargs["timeout"] == PROBE_TIMEOUT_SECONDS

        # 5. Failed probe with secret in error -> ok=False with redacted error, no exception raised.
        async def failing_probe(**kwargs: Any) -> ModelResponse:
            raise RuntimeError(f"Invalid API key provided: {kwargs['api_key']}")

        monkeypatch.setattr(structured_output, "acompletion", failing_probe)
        fail_result = await probe_structured_output(session, healthy_model.id, timeout=5.0)
        assert fail_result.ok is False
        assert fail_result.provider == ProviderKind.GEMINI
        assert fail_result.model_identifier == "gemini-2.5-flash"
        assert fail_result.effective_mode == "json"
        assert fail_result.latency_ms >= 0
        assert fail_result.error is not None
        assert secret_token not in fail_result.error
        assert "***" in fail_result.error

        # Probe must never write UsageRecord rows (FR-013 / R12).
        usage_count = await session.scalar(select(func.count(UsageRecord.id)))
        assert usage_count == 0
