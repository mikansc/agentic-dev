"""Provider profiles: an endpoint and a Fernet-encrypted token that catalog models run against (perfis de provedor, D1/D3).

The token is write-only: it is encrypted on the way in and no read returns it. Deleting a profile takes a
row lock and refuses while a model uses it, so a link made meanwhile waits for the commit.
"""

import uuid
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import InvalidToken, decrypt, encrypt
from app.models import REQUIRED_URL_PROVIDERS, ModelCatalogEntry, ModelHarness, ProviderKind, ProviderProfile
from app.schemas.agents import StepSpec
from app.schemas.provider_profiles import (
    ProviderProfileCreate,
    ProviderProfileModelRef,
    ProviderProfileRead,
    ProviderProfileUpdate,
)
from app.services.errors import (
    ConflictError,
    NotFoundError,
    ProviderProfileClaudeModelsError,
    ProviderProfileInUseError,
    ProviderProfileUnavailableError,
    ValidationFailed,
)

PROFILE_UNAVAILABLE = "Não foi possível usar o perfil de provedor do modelo do agente. Reinforme o token do perfil."


def _read(profile: ProviderProfile) -> ProviderProfileRead:
    return ProviderProfileRead(
        id=profile.id,
        name=profile.name,
        provider=ProviderKind(profile.provider),
        base_url=profile.base_url,
        token_configured=bool(profile.token_encrypted),
        created_at=profile.created_at,
        updated_at=profile.updated_at,
    )


async def list_profiles(session: AsyncSession) -> list[ProviderProfileRead]:
    profiles = (await session.scalars(select(ProviderProfile).order_by(ProviderProfile.name))).all()
    return [_read(p) for p in profiles]


async def get_profile(session: AsyncSession, profile_id: uuid.UUID, *, lock: bool = False) -> ProviderProfile:
    query = select(ProviderProfile).where(ProviderProfile.id == profile_id)
    if lock:
        query = query.with_for_update()
    profile = await session.scalar(query)
    if profile is None:
        raise NotFoundError("Provider profile not found")
    return profile


async def models_of(
    session: AsyncSession, profile_id: uuid.UUID, *, harness: ModelHarness | None = None
) -> list[ProviderProfileModelRef]:
    query = select(ModelCatalogEntry.id, ModelCatalogEntry.title, ModelCatalogEntry.identifier).where(
        ModelCatalogEntry.provider_profile_id == profile_id
    )
    if harness is not None:
        query = query.where(ModelCatalogEntry.harness == harness)
    rows = await session.execute(query.order_by(ModelCatalogEntry.title))
    return [ProviderProfileModelRef(id=i, title=t, identifier=n) for i, t, n in rows.all()]


async def _ensure_name_free(session: AsyncSession, name: str, exclude: uuid.UUID | None = None) -> None:
    query = select(ProviderProfile.id).where(ProviderProfile.name == name)
    if exclude is not None:
        query = query.where(ProviderProfile.id != exclude)
    if await session.scalar(query) is not None:
        raise ConflictError("Provider profile name already in use")


async def _commit(session: AsyncSession) -> None:
    """A concurrent write of the same name slips past the check and hits the unique constraint."""
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise ConflictError("Provider profile name already in use") from None


async def create_profile(session: AsyncSession, data: ProviderProfileCreate) -> ProviderProfileRead:
    await _ensure_name_free(session, data.name)
    profile = ProviderProfile(
        name=data.name,
        provider=data.provider,
        base_url=data.base_url,
        token_encrypted=encrypt(data.token),
    )
    session.add(profile)
    await _commit(session)
    return _read(profile)


async def update_profile(
    session: AsyncSession, profile_id: uuid.UUID, data: ProviderProfileUpdate
) -> ProviderProfileRead:
    """Applies the fields sent. The token is replaced only when a filled one is sent."""
    profile = await get_profile(session, profile_id, lock=True)
    effective_provider = data.provider if data.provider is not None else ProviderKind(profile.provider)
    effective_base_url = data.base_url if "base_url" in data.model_fields_set else profile.base_url

    if effective_provider in REQUIRED_URL_PROVIDERS and effective_base_url is None:
        raise ValidationFailed(
            "Base URL is required for this provider",
            errors=[{"loc": ["body", "base_url"], "msg": "base_url is required for this provider"}],
        )

    if profile.provider == ProviderKind.ANTHROPIC and effective_provider != ProviderKind.ANTHROPIC:
        claude_models = await models_of(session, profile.id, harness=ModelHarness.CLAUDE)
        if claude_models:
            raise ProviderProfileClaudeModelsError(
                "Provider profile is used by Claude CLI models",
                models=[m.model_dump(mode="json") for m in claude_models],
            )

    if data.name is not None and data.name != profile.name:
        await _ensure_name_free(session, data.name, exclude=profile.id)
        profile.name = data.name
    if data.provider is not None:
        profile.provider = data.provider
    if "base_url" in data.model_fields_set:
        profile.base_url = effective_base_url
    if data.token is not None:
        profile.token_encrypted = encrypt(data.token)
    await _commit(session)
    return _read(profile)


async def delete_profile(session: AsyncSession, profile_id: uuid.UUID) -> None:
    """Deletes an unused profile; while models use it, raises with the list of those models."""
    profile = await get_profile(session, profile_id, lock=True)
    # Listed after the lock: a link made while the user decided is seen here.
    models = await models_of(session, profile.id)
    if models:
        raise ProviderProfileInUseError(
            "Provider profile is used by models", models=[m.model_dump(mode="json") for m in models]
        )
    await session.delete(profile)
    try:
        await session.commit()
    except IntegrityError:
        # The foreign key (RESTRICT) is the backstop where the row lock is not enforced (SQLite).
        await session.rollback()
        raise ProviderProfileInUseError(
            "Provider profile is used by models", models=[m.model_dump(mode="json") for m in await models_of(session, profile_id)]
        ) from None


async def agent_envs(session: AsyncSession, identifiers: Iterable[str | None]) -> dict[str, dict[str, str]]:
    """The `agent_env` of each CLI model identifier that runs against a provider profile (D4, D6).

    Resolved at every dispatch, never cached or stored: the token is decrypted only here and travels in
    the message to the runner. Models without a profile (or `litellm` backend-only models) are absent from
    the result. When `base_url` is null (official Anthropic cloud), `ANTHROPIC_BASE_URL` is omitted.
    """
    wanted = {i for i in identifiers if i}
    if not wanted:
        return {}
    rows = await session.execute(
        select(ModelCatalogEntry.identifier, ProviderProfile.base_url, ProviderProfile.token_encrypted)
        .join(ProviderProfile, ProviderProfile.id == ModelCatalogEntry.provider_profile_id)
        .where(
            ModelCatalogEntry.identifier.in_(wanted),
            ModelCatalogEntry.harness == ModelHarness.CLAUDE,
        )
    )
    envs: dict[str, dict[str, str]] = {}
    for identifier, base_url, token_encrypted in rows.all():
        try:
            token = decrypt(token_encrypted)
        except InvalidToken:
            raise ProviderProfileUnavailableError(PROFILE_UNAVAILABLE) from None
        env: dict[str, str] = {}
        if base_url is not None:
            env["ANTHROPIC_BASE_URL"] = base_url
        env["ANTHROPIC_AUTH_TOKEN"] = token
        envs[identifier] = env
    return envs


async def attach_agent_env(session: AsyncSession, specs: list[StepSpec]) -> None:
    """Sets `agent_env` on the specs whose model has a provider profile; the others stay without it."""
    envs = await agent_envs(session, (spec.model for spec in specs))
    for spec in specs:
        if spec.model in envs:
            spec.agent_env = envs[spec.model]
