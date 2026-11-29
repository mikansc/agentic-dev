"""Provider profile service: encryption, token replacement, uniqueness and the guarded delete (perfis de provedor, D1/D3)."""

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import decrypt
from app.models import CLOUD_DEFAULT_URL_PROVIDERS, REQUIRED_URL_PROVIDERS, ModelCatalogEntry, ModelHarness, ProviderKind, ProviderProfile
from app.schemas.provider_profiles import ProviderProfileCreate, ProviderProfileUpdate
from app.services import provider_profiles as service
from app.services.errors import (
    ConflictError,
    NotFoundError,
    ProviderProfileClaudeModelsError,
    ProviderProfileInUseError,
    ValidationFailed,
)
from tests.conftest import run_db


def new(name: str = "GLM", token: str = "secret") -> ProviderProfileCreate:
    return ProviderProfileCreate(name=name, base_url="https://api.example.com", token=token)


def test_create_encrypts_the_token_and_reads_without_it(client: object) -> None:
    async def work(session: AsyncSession) -> tuple[str, str, str]:
        read = await service.create_profile(session, new())
        stored = await session.scalar(select(ProviderProfile.token_encrypted).where(ProviderProfile.id == read.id))
        assert stored is not None
        return read.model_dump_json(), stored, decrypt(stored)

    dumped, stored, plain = run_db(work)
    assert plain == "secret" and stored != "secret"
    assert "token_configured\":true" in dumped
    assert "secret" not in dumped and stored not in dumped


def test_update_keeps_the_token_unless_a_new_one_is_sent(client: object) -> None:
    async def work(session: AsyncSession) -> tuple[str, str, str]:
        profile_id = (await service.create_profile(session, new())).id
        await service.update_profile(session, profile_id, ProviderProfileUpdate(name="Renamed", token=""))
        kept = decrypt((await service.get_profile(session, profile_id)).token_encrypted)
        await service.update_profile(session, profile_id, ProviderProfileUpdate(base_url="https://other.example.com"))
        still = decrypt((await service.get_profile(session, profile_id)).token_encrypted)
        await service.update_profile(session, profile_id, ProviderProfileUpdate(token="replaced"))
        return kept, still, decrypt((await service.get_profile(session, profile_id)).token_encrypted)

    assert run_db(work) == ("secret", "secret", "replaced")


def test_repeated_name_is_a_conflict_but_keeping_your_own_is_not(client: object) -> None:
    async def work(session: AsyncSession) -> None:
        first = await service.create_profile(session, new("A"))
        await service.create_profile(session, new("B"))
        with pytest.raises(ConflictError):
            await service.create_profile(session, new("A"))
        with pytest.raises(ConflictError):
            await service.update_profile(session, first.id, ProviderProfileUpdate(name="B"))
        await service.update_profile(session, first.id, ProviderProfileUpdate(name="A"))

    run_db(work)


def test_unknown_profile_is_not_found(client: object) -> None:
    async def work(session: AsyncSession) -> None:
        with pytest.raises(NotFoundError):
            await service.update_profile(session, uuid.uuid4(), ProviderProfileUpdate(name="X"))
        with pytest.raises(NotFoundError):
            await service.delete_profile(session, uuid.uuid4())

    run_db(work)


def test_delete_is_refused_with_the_models_and_works_once_they_are_unlinked(client: object) -> None:
    async def work(session: AsyncSession) -> list[str]:
        profile_id = (await service.create_profile(session, new())).id
        for title in ("Zeta", "Alpha"):
            session.add(ModelCatalogEntry(title=title, identifier=title.lower(), provider_profile_id=profile_id))
        await session.commit()
        with pytest.raises(ProviderProfileInUseError) as error:
            await service.delete_profile(session, profile_id)
        assert error.value.code == "provider_profile_in_use"
        for entry in (await session.scalars(select(ModelCatalogEntry))).all():
            entry.provider_profile_id = None
        await session.commit()
        await service.delete_profile(session, profile_id)
        assert await session.scalar(select(ProviderProfile).where(ProviderProfile.id == profile_id)) is None
        return [m["title"] for m in error.value.extra["models"]]

    assert run_db(work) == ["Alpha", "Zeta"]


def test_seven_providers_and_conditional_base_url(client: object) -> None:
    from pydantic import ValidationError

    for kind in CLOUD_DEFAULT_URL_PROVIDERS:
        created = ProviderProfileCreate(name=f"Cloud {kind}", provider=kind, base_url="   ", token="secret")
        assert created.provider == kind and created.base_url is None

    for kind in REQUIRED_URL_PROVIDERS:
        with pytest.raises(ValidationError):
            ProviderProfileCreate(name=f"Local {kind}", provider=kind, token="secret")
        with pytest.raises(ValidationError):
            ProviderProfileCreate(name=f"Local {kind}", provider=kind, base_url="  ", token="secret")
        valid = ProviderProfileCreate(
            name=f"Local {kind}", provider=kind, base_url="http://localhost:11434", token="secret"
        )
        assert valid.base_url == "http://localhost:11434"

    async def work(session: AsyncSession) -> None:
        cloud = await service.create_profile(
            session, ProviderProfileCreate(name="Anthropic Cloud", provider=ProviderKind.ANTHROPIC, token="sk-1")
        )
        assert cloud.provider == ProviderKind.ANTHROPIC and cloud.base_url is None

        # Cannot switch a profile without base_url to a provider that requires one unless base_url is supplied too.
        with pytest.raises(ValidationFailed) as err:
            await service.update_profile(session, cloud.id, ProviderProfileUpdate(provider=ProviderKind.OLLAMA))
        assert err.value.extra["errors"][0]["loc"] == ["body", "base_url"]

        switched = await service.update_profile(
            session,
            cloud.id,
            ProviderProfileUpdate(provider=ProviderKind.OLLAMA, base_url="http://localhost:11434"),
        )
        assert switched.provider == ProviderKind.OLLAMA and switched.base_url == "http://localhost:11434"

        # Cannot clear base_url while provider requires it.
        with pytest.raises(ValidationFailed):
            await service.update_profile(session, cloud.id, ProviderProfileUpdate(base_url=""))
        with pytest.raises(ValidationFailed):
            await service.update_profile(session, cloud.id, ProviderProfileUpdate(base_url=None))

        # Switching back to a cloud provider allows clearing base_url via "" or None, while omitting keeps it.
        back = await service.update_profile(session, cloud.id, ProviderProfileUpdate(provider=ProviderKind.GEMINI))
        assert back.provider == ProviderKind.GEMINI and back.base_url == "http://localhost:11434"
        cleared = await service.update_profile(session, cloud.id, ProviderProfileUpdate(base_url=""))
        assert cleared.base_url is None

    run_db(work)


def test_changing_provider_away_from_anthropic_is_blocked_while_claude_models_use_it(client: object) -> None:
    async def work(session: AsyncSession) -> list[str]:
        profile = await service.create_profile(session, new("Anthropic Proxy"))
        session.add_all(
            [
                ModelCatalogEntry(
                    title="Sonnet", identifier="claude-sonnet", harness=ModelHarness.CLAUDE, provider_profile_id=profile.id
                ),
                ModelCatalogEntry(
                    title="Haiku", identifier="claude-haiku", harness=ModelHarness.CLAUDE, provider_profile_id=profile.id
                ),
                ModelCatalogEntry(
                    title="Normalizer",
                    identifier="gpt-4o-mini",
                    harness=ModelHarness.LITELLM,
                    provider_profile_id=profile.id,
                ),
            ]
        )
        await session.commit()

        with pytest.raises(ProviderProfileClaudeModelsError) as error:
            await service.update_profile(session, profile.id, ProviderProfileUpdate(provider=ProviderKind.OPENAI))
        assert error.value.code == "provider_profile_claude_models"
        blocked_titles = [m["title"] for m in error.value.extra["models"]]

        # Unlinking only the claude models allows changing the provider even while litellm models remain linked.
        claude_entries = (
            await session.scalars(select(ModelCatalogEntry).where(ModelCatalogEntry.harness == ModelHarness.CLAUDE))
        ).all()
        for entry in claude_entries:
            entry.provider_profile_id = None
        await session.commit()

        updated = await service.update_profile(session, profile.id, ProviderProfileUpdate(provider=ProviderKind.OPENAI))
        assert updated.provider == ProviderKind.OPENAI
        return blocked_titles

    assert run_db(work) == ["Haiku", "Sonnet"]


def test_agent_envs_omits_base_url_when_cloud_default_and_skips_litellm_models(client: object) -> None:
    async def work(session: AsyncSession) -> dict[str, dict[str, str]]:
        cloud = await service.create_profile(
            session, ProviderProfileCreate(name="Official Anthropic", provider=ProviderKind.ANTHROPIC, token="sk-cloud")
        )
        custom = await service.create_profile(
            session,
            ProviderProfileCreate(
                name="Gateway Anthropic",
                provider=ProviderKind.ANTHROPIC,
                base_url="https://gw.example.com",
                token="sk-gw",
            ),
        )
        gemini = await service.create_profile(
            session, ProviderProfileCreate(name="Gemini", provider=ProviderKind.GEMINI, token="ai-key")
        )
        session.add_all(
            [
                ModelCatalogEntry(
                    title="Cloud Sonnet",
                    identifier="claude-sonnet-cloud",
                    harness=ModelHarness.CLAUDE,
                    provider_profile_id=cloud.id,
                ),
                ModelCatalogEntry(
                    title="GW Sonnet",
                    identifier="claude-sonnet-gw",
                    harness=ModelHarness.CLAUDE,
                    provider_profile_id=custom.id,
                ),
                ModelCatalogEntry(
                    title="Gemini Flash",
                    identifier="gemini-2.5-flash",
                    harness=ModelHarness.LITELLM,
                    provider_profile_id=gemini.id,
                ),
            ]
        )
        await session.commit()
        return await service.agent_envs(
            session, ["claude-sonnet-cloud", "claude-sonnet-gw", "gemini-2.5-flash"]
        )

    assert run_db(work) == {
        "claude-sonnet-cloud": {"ANTHROPIC_AUTH_TOKEN": "sk-cloud"},
        "claude-sonnet-gw": {"ANTHROPIC_BASE_URL": "https://gw.example.com", "ANTHROPIC_AUTH_TOKEN": "sk-gw"},
    }
