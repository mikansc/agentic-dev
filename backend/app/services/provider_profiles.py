"""Provider profiles: an endpoint and a Fernet-encrypted token that catalog models run against (perfis de provedor, D1/D3).

The token is write-only: it is encrypted on the way in and no read returns it. Deleting a profile takes a
row lock and refuses while a model uses it, so a link made meanwhile waits for the commit.
"""

import uuid
from collections.abc import Iterable, Mapping

from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import InvalidToken, decrypt, encrypt
from app.core.harnesses import HARNESS_REGISTRY, get_harness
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

    if effective_provider != ProviderKind(profile.provider):
        linked_entries = (
            await session.scalars(
                select(ModelCatalogEntry)
                .where(ModelCatalogEntry.provider_profile_id == profile.id)
                .order_by(ModelCatalogEntry.title)
            )
        ).all()
        incompatible = [
            ProviderProfileModelRef(id=entry.id, title=entry.title, identifier=entry.identifier)
            for entry in linked_entries
            if (allowed := get_harness(entry.harness).allowed_providers) is not None
            and effective_provider not in allowed
        ]
        if incompatible:
            raise ProviderProfileClaudeModelsError(
                "Provider profile is used by models incompatible with this provider",
                models=[m.model_dump(mode="json") for m in incompatible],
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


def _build_harness_env(
    env_mapping: Mapping[str, str], base_url: str | None, token_encrypted: str
) -> dict[str, str]:
    try:
        token = decrypt(token_encrypted)
    except InvalidToken:
        raise ProviderProfileUnavailableError(PROFILE_UNAVAILABLE) from None
    env: dict[str, str] = {}
    if base_url is not None and "base_url" in env_mapping:
        env[env_mapping["base_url"]] = base_url
    if "token" in env_mapping:
        env[env_mapping["token"]] = token
    return env


async def agent_envs(session: AsyncSession, identifiers: Iterable[str | None]) -> dict[str, dict[str, str]]:
    """The `agent_env` of each CLI model identifier that runs against a provider profile (D4, D6).

    Resolved at every dispatch, never cached or stored: the token is decrypted only here and travels in
    the message to the runner. Models without a profile (or harnesses without `env_mapping`) are absent from
    the result. When `base_url` is null (official Anthropic cloud), `ANTHROPIC_BASE_URL` is omitted.
    """
    wanted = {i for i in identifiers if i}
    if not wanted:
        return {}
    env_harnesses = [spec.id.value for spec in HARNESS_REGISTRY.values() if spec.env_mapping]
    if not env_harnesses:
        return {}
    rows = await session.execute(
        select(
            ModelCatalogEntry.harness,
            ModelCatalogEntry.identifier,
            ProviderProfile.base_url,
            ProviderProfile.token_encrypted,
        )
        .join(ProviderProfile, ProviderProfile.id == ModelCatalogEntry.provider_profile_id)
        .where(
            ModelCatalogEntry.identifier.in_(wanted),
            ModelCatalogEntry.harness.in_(env_harnesses),
        )
    )
    envs: dict[str, dict[str, str]] = {}
    for harness, identifier, base_url, token_encrypted in rows.all():
        spec = HARNESS_REGISTRY.get(harness)
        if spec is None or not spec.env_mapping:
            continue
        envs[identifier] = _build_harness_env(spec.env_mapping, base_url, token_encrypted)
    return envs


def _env_pair(harness: str | None, model: str | None) -> tuple[str, str] | None:
    """The `(harness, identifier)` whose profile may give `agent_env`, or None when the harness maps no env."""
    if not model:
        return None
    harness = harness or ModelHarness.CLAUDE.value
    meta = HARNESS_REGISTRY.get(harness)
    if meta is None or not meta.env_mapping:
        return None
    return harness, model


async def _profile_rows(
    session: AsyncSession, wanted_pairs: set[tuple[str, str]]
) -> list[tuple[str, str, Mapping[str, str], str | None, str]]:
    """`(harness, identifier, env_mapping, base_url, token_encrypted)` of each wanted pair linked to a profile."""
    if not wanted_pairs:
        return []
    rows = await session.execute(
        select(
            ModelCatalogEntry.harness,
            ModelCatalogEntry.identifier,
            ProviderProfile.base_url,
            ProviderProfile.token_encrypted,
        )
        .join(ProviderProfile, ProviderProfile.id == ModelCatalogEntry.provider_profile_id)
        .where(
            or_(*(and_(ModelCatalogEntry.harness == h, ModelCatalogEntry.identifier == i) for h, i in sorted(wanted_pairs)))
        )
    )
    found: list[tuple[str, str, Mapping[str, str], str | None, str]] = []
    for harness, identifier, base_url, token_encrypted in rows.all():
        meta = HARNESS_REGISTRY.get(harness)
        if meta is None or not meta.env_mapping:
            continue
        found.append((harness, identifier, meta.env_mapping, base_url, token_encrypted))
    return found


async def agent_envs_for_specs(
    session: AsyncSession, specs: Iterable[StepSpec]
) -> dict[tuple[str, str], dict[str, str]]:
    """Resolves `agent_env` keyed by `(harness, identifier)` using each harness's declared `env_mapping`."""
    wanted_pairs = {pair for step in specs if (pair := _env_pair(step.harness, step.model)) is not None}
    return {
        (harness, identifier): _build_harness_env(env_mapping, base_url, token_encrypted)
        for harness, identifier, env_mapping, base_url, token_encrypted in await _profile_rows(session, wanted_pairs)
    }


async def attach_agent_env(session: AsyncSession, specs: list[StepSpec], *, include_fallback: bool = True) -> None:
    """Sets `agent_env` on the specs whose `(harness, model)` has a provider profile; the others stay without it.

    The step's own profile failing to decrypt raises (the dispatch fails). The fallback's never does: its spec
    gets `profile_unavailable` and the step only fails on it if the primary fails for an eligible reason (D2).
    `include_fallback=False` (pre-v17 runners, which never run the fallback) leaves the fallback without a token.
    """
    envs = await agent_envs_for_specs(session, specs)
    for spec in specs:
        if not spec.model:
            continue
        key = (spec.harness or ModelHarness.CLAUDE.value, spec.model)
        if key in envs:
            spec.agent_env = envs[key]
    if include_fallback:
        await _attach_fallback_env(session, specs)


async def _attach_fallback_env(session: AsyncSession, specs: list[StepSpec]) -> None:
    fallbacks = [spec.fallback for spec in specs if spec.fallback is not None]
    wanted_pairs = {pair for fb in fallbacks if (pair := _env_pair(fb.harness, fb.model)) is not None}
    envs: dict[tuple[str, str], dict[str, str] | None] = {}
    for harness, identifier, env_mapping, base_url, token_encrypted in await _profile_rows(session, wanted_pairs):
        try:
            envs[(harness, identifier)] = _build_harness_env(env_mapping, base_url, token_encrypted)
        except ProviderProfileUnavailableError:
            envs[(harness, identifier)] = None
    for fb in fallbacks:
        key = (fb.harness or ModelHarness.CLAUDE.value, fb.model)
        if key not in envs:
            continue
        env = envs[key]
        if env is None:
            fb.profile_unavailable = True
        else:
            fb.agent_env = env
