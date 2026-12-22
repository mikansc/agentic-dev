"""The instance's model catalog: reads, writes and the atomic edit / delete of models agents use (D5).

Editing an identifier and deleting a model in use change every linked agent (as primary or fallback model,
epic f80aaa16 D6) in the same transaction as the catalog row, under a row lock on that entry, so a link created
meanwhile waits for the commit.
The write functions return the projects whose agents changed: the router tells their clients after commit.
"""

import uuid

from sqlalchemy import ColumnElement, func, or_, select, union
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.harnesses import get_harness
from app.models import Agent, AppSettings, ModelCatalogEntry, ModelHarness, Project, ProviderKind, ProviderProfile
from app.models.app_settings import SINGLETON_ID
from app.schemas.model_catalog import ModelCreate, ModelRead, ModelUpdate, ModelUsage
from app.services.errors import (
    ConflictError,
    ModelInUseError,
    ModelProfileRequiredBySettingsError,
    NotFoundError,
    ValidationFailed,
)


def _read(
    entry: ModelCatalogEntry,
    usage_count: int,
    profile_names: dict[uuid.UUID, str],
    *,
    used_in_settings: bool = False,
    adjusted_agents: int = 0,
) -> ModelRead:
    name = profile_names.get(entry.provider_profile_id) if entry.provider_profile_id else None
    return ModelRead.model_validate(entry).model_copy(
        update={
            "usage_count": usage_count,
            "provider_profile_name": name,
            "used_in_settings": used_in_settings,
            "adjusted_agents": adjusted_agents,
        }
    )


async def _profile_names(session: AsyncSession) -> dict[uuid.UUID, str]:
    rows = await session.execute(select(ProviderProfile.id, ProviderProfile.name))
    return {profile_id: name for profile_id, name in rows.all()}


async def _settings_row(session: AsyncSession, *, lock: bool = False) -> AppSettings | None:
    query = select(AppSettings).where(AppSettings.id == SINGLETON_ID)
    if lock:
        query = query.with_for_update()
    return await session.scalar(query)


async def _settings_model_id(session: AsyncSession) -> uuid.UUID | None:
    row = await _settings_row(session)
    return row.structured_output_model_id if row is not None else None


def _normalize_efforts(harness: ModelHarness, efforts: list[str]) -> list[str]:
    """Validate the requested levels against the harness registry and return them in canonical order.

    Duplicates collapse and an empty list means the model accepts no effort at all (RF-07, D3)."""
    spec = get_harness(harness)
    if not spec.effort_levels:
        if efforts:
            raise ValidationFailed(
                "This harness does not support effort levels",
                errors=[{"loc": ["body", "available_efforts"], "msg": "this harness does not accept effort levels"}],
            )
        return []
    allowed = {level.value for level in spec.effort_levels}
    unknown = next((effort for effort in efforts if effort not in allowed), None)
    if unknown is not None:
        raise ValidationFailed(
            "Unsupported effort level",
            errors=[{"loc": ["body", "available_efforts"], "msg": f"unsupported effort level: {unknown}"}],
        )
    requested = set(efforts)
    return [level.value for level in spec.effort_levels if level.value in requested]


async def _validate_profile_for_harness(
    session: AsyncSession, harness: ModelHarness, profile_id: uuid.UUID | None
) -> None:
    """Validates profile existence and `harness` × `provider` compatibility using `HarnessSpec`."""
    spec = get_harness(harness)
    if profile_id is None:
        if spec.profile_policy == "required":
            raise ValidationFailed(
                "Provider profile is required for this harness",
                errors=[{"loc": ["body", "provider_profile_id"], "msg": "provider profile is required for this harness"}],
            )
        return
    if spec.profile_policy == "none":
        raise ValidationFailed(
            "This harness does not accept a provider profile",
            errors=[{"loc": ["body", "provider_profile_id"], "msg": "this harness does not accept a provider profile"}],
        )
    profile = await session.get(ProviderProfile, profile_id)
    if profile is None:
        raise ValidationFailed(
            "Provider profile not found",
            errors=[{"loc": ["body", "provider_profile_id"], "msg": "provider profile not found"}],
        )
    if spec.allowed_providers is not None and ProviderKind(profile.provider) not in spec.allowed_providers:
        raise ValidationFailed(
            "Provider profile is incompatible with this harness",
            errors=[{"loc": ["body", "provider_profile_id"], "msg": "provider profile is incompatible with this harness"}],
        )


def _linked_to(model_id: uuid.UUID) -> ColumnElement[bool]:
    """Agents that use the model as their primary or their fallback model."""
    return or_(Agent.model_id == model_id, Agent.fallback_model_id == model_id)


async def list_models(session: AsyncSession) -> list[ModelRead]:
    # UNION drops repeated (agent, model) pairs: an agent counts once per model whatever its roles.
    links = union(
        select(Agent.id.label("agent_id"), Agent.model_id.label("model_id")).where(Agent.model_id.is_not(None)),
        select(Agent.id, Agent.fallback_model_id).where(Agent.fallback_model_id.is_not(None)),
    ).subquery()
    rows = await session.execute(select(links.c.model_id, func.count()).group_by(links.c.model_id))
    counts: dict[uuid.UUID, int] = {model_id: count for model_id, count in rows.all()}
    entries = (await session.scalars(select(ModelCatalogEntry).order_by(ModelCatalogEntry.title))).all()
    names = await _profile_names(session)
    settings_model_id = await _settings_model_id(session)
    return [
        _read(e, counts.get(e.id, 0), names, used_in_settings=(e.id == settings_model_id))
        for e in entries
    ]


async def get_model(session: AsyncSession, model_id: uuid.UUID, *, lock: bool = False) -> ModelCatalogEntry:
    query = select(ModelCatalogEntry).where(ModelCatalogEntry.id == model_id)
    if lock:
        query = query.with_for_update()
    entry = await session.scalar(query)
    if entry is None:
        raise NotFoundError("Model not found")
    return entry


async def usages_of(session: AsyncSession, model_id: uuid.UUID) -> list[ModelUsage]:
    """One row per link, globals first: an agent with the model in both roles lists the primary row first."""
    rows = await session.execute(
        select(Agent.project_id, Project.name, Agent.id, Agent.name, Agent.model_id, Agent.fallback_model_id)
        .outerjoin(Project, Project.id == Agent.project_id)
        .where(_linked_to(model_id))
        .order_by(Project.name.asc().nulls_first(), Agent.name.asc())
    )
    usages: list[ModelUsage] = []
    for project_id, project_name, agent_id, agent_name, primary_id, fallback_id in rows.all():
        base = {"project_id": project_id, "project_name": project_name, "agent_id": agent_id, "agent_name": agent_name}
        if primary_id == model_id:
            usages.append(ModelUsage(**base, role="primary"))
        if fallback_id == model_id:
            usages.append(ModelUsage(**base, role="fallback"))
    return usages


async def get_usages(session: AsyncSession, model_id: uuid.UUID) -> list[ModelUsage]:
    await get_model(session, model_id)
    return await usages_of(session, model_id)


async def _ensure_free(
    session: AsyncSession,
    *,
    harness: ModelHarness,
    title: str | None,
    identifier: str | None,
    exclude: uuid.UUID | None = None,
) -> None:
    if title is not None:
        title_query = select(ModelCatalogEntry.id).where(ModelCatalogEntry.title == title)
        if exclude is not None:
            title_query = title_query.where(ModelCatalogEntry.id != exclude)
        if await session.scalar(title_query) is not None:
            raise ConflictError("Model title already in use")
    if identifier is not None:
        ident_query = select(ModelCatalogEntry.id).where(
            ModelCatalogEntry.harness == harness,
            ModelCatalogEntry.identifier == identifier,
        )
        if exclude is not None:
            ident_query = ident_query.where(ModelCatalogEntry.id != exclude)
        if await session.scalar(ident_query) is not None:
            raise ConflictError("Model identifier already in use")


async def _commit(session: AsyncSession) -> None:
    """A concurrent write of the same title / identifier slips past the checks and hits the unique constraint."""
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise ConflictError("Model title or identifier already in use") from None


async def create_model(session: AsyncSession, data: ModelCreate) -> ModelRead:
    await _ensure_free(session, harness=data.harness, title=data.title, identifier=data.identifier)
    await _validate_profile_for_harness(session, data.harness, data.provider_profile_id)
    entry = ModelCatalogEntry(
        title=data.title,
        identifier=data.identifier,
        harness=data.harness,
        instructor_mode=data.instructor_mode,
        provider_profile_id=data.provider_profile_id,
        input_price_per_mtok=data.input_price_per_mtok,
        output_price_per_mtok=data.output_price_per_mtok,
        available_efforts=_normalize_efforts(data.harness, data.available_efforts),
    )
    session.add(entry)
    await _commit(session)
    return _read(entry, 0, await _profile_names(session), used_in_settings=False)


async def update_model(
    session: AsyncSession, model_id: uuid.UUID, data: ModelUpdate
) -> tuple[ModelRead, set[uuid.UUID | None]]:
    """Applies the fields sent. A new identifier or profile bumps the version of every linked agent, primary or
    fallback (it changes what they run); a title, mode or price never does. Profile and prices accept null to clear them; the other
    fields ignore it. Returns the model and the projects whose agents show it."""
    entry = await get_model(session, model_id, lock=True)
    settings_model_id = await _settings_model_id(session)
    used_in_settings = settings_model_id == entry.id

    nullable = {"provider_profile_id", "input_price_per_mtok", "output_price_per_mtok"}
    changes = {k: v for k, v in data.model_dump(exclude_unset=True).items() if v is not None or k in nullable}

    if "provider_profile_id" in changes:
        await _validate_profile_for_harness(session, ModelHarness(entry.harness), changes["provider_profile_id"])
        if changes["provider_profile_id"] is None and used_in_settings:
            raise ModelProfileRequiredBySettingsError(
                "Model is configured in instance settings and requires a provider profile"
            )
    if "available_efforts" in changes:
        changes["available_efforts"] = _normalize_efforts(
            ModelHarness(entry.harness), changes["available_efforts"]
        )

    # Only values that differ from the current ones can collide with another entry.
    await _ensure_free(
        session,
        harness=ModelHarness(entry.harness),
        title=changes["title"] if changes.get("title", entry.title) != entry.title else None,
        identifier=changes["identifier"] if changes.get("identifier", entry.identifier) != entry.identifier else None,
        exclude=entry.id,
    )
    agents = (await session.scalars(select(Agent).where(_linked_to(entry.id)))).all()
    # Removing a level invalidates the effort (primary link) or fallback effort (fallback link) of the agents using
    # it: clear it in the same transaction (D4, f80aaa16 D6). This is a derived-field adjustment, so it does not
    # bump `Agent.version` by itself; an agent counts once even if both of its efforts were cleared.
    adjusted_agents = 0
    if "available_efforts" in changes:
        available = set(changes["available_efforts"])
        for agent in agents:
            adjusted = False
            if agent.model_id == entry.id and agent.effort is not None and agent.effort not in available:
                agent.effort = None
                adjusted = True
            if (
                agent.fallback_model_id == entry.id
                and agent.fallback_effort is not None
                and agent.fallback_effort not in available
            ):
                agent.fallback_effort = None
                adjusted = True
            if adjusted:
                adjusted_agents += 1
    runs_differently = ("identifier" in changes and changes["identifier"] != entry.identifier) or (
        "provider_profile_id" in changes and changes["provider_profile_id"] != entry.provider_profile_id
    )
    if runs_differently:
        for agent in agents:
            agent.version += 1
    for key, value in changes.items():
        setattr(entry, key, value)
    await _commit(session)
    return (
        _read(
            entry,
            len(agents),
            await _profile_names(session),
            used_in_settings=used_in_settings,
            adjusted_agents=adjusted_agents,
        ),
        {a.project_id for a in agents},
    )


async def delete_model(
    session: AsyncSession, model_id: uuid.UUID, confirm_title: str | None
) -> set[uuid.UUID | None]:
    """Deletes a model. Unused: no confirmation. In use (by agents or instance settings): `confirm_title` must
    repeat the title, and then agents using it as primary go back to the default model, agents using it as
    fallback lose their fallback (version + 1 once per agent), and `AppSettings` is cleared before the entry is
    removed. Returns the affected projects."""
    entry = await get_model(session, model_id, lock=True)
    settings_row = await _settings_row(session, lock=True)
    used_in_settings = settings_row is not None and settings_row.structured_output_model_id == entry.id
    # Counted after the lock: a link made while the confirmation modal was open is seen here.
    agents = (await session.scalars(select(Agent).where(_linked_to(entry.id)))).all()
    if agents or used_in_settings:
        if confirm_title is None:
            raise ModelInUseError(
                "Model is used by agents or instance settings" if used_in_settings else "Model is used by agents",
                usages=[u.model_dump(mode="json") for u in await usages_of(session, entry.id)],
                used_in_settings=used_in_settings,
            )
        if confirm_title.strip() != entry.title:
            raise ValidationFailed(
                "Confirmation does not match",
                errors=[{"loc": ["query", "confirm_title"], "msg": "must match the model title"}],
            )
        for agent in agents:
            if agent.model_id == entry.id:
                agent.model = None
                agent.model_id = None
                # The effort belonged to the deleted model; the default model starts without one (D5).
                agent.effort = None
            if agent.fallback_model_id == entry.id:
                # No fallback replaces it: the agent simply runs without one (f80aaa16 D6).
                agent.fallback_model = None
                agent.fallback_model_id = None
                agent.fallback_effort = None
            agent.version += 1
        if used_in_settings and settings_row is not None:
            settings_row.structured_output_model_id = None
        await session.flush()
    await session.delete(entry)
    await _commit(session)
    return {a.project_id for a in agents}
