"""The instance's model catalog: reads, writes and the atomic edit / delete of models agents use (D5).

Editing an identifier and deleting a model in use change every linked agent in the same transaction
as the catalog row, under a row lock on that entry, so a link created meanwhile waits for the commit.
The write functions return the projects whose agents changed: the router tells their clients after commit.
"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Agent, ModelCatalogEntry, Project, ProviderProfile
from app.schemas.model_catalog import ModelCreate, ModelRead, ModelUpdate, ModelUsage
from app.services.errors import ConflictError, ModelInUseError, NotFoundError, ValidationFailed


def _read(entry: ModelCatalogEntry, usage_count: int, profile_names: dict[uuid.UUID, str]) -> ModelRead:
    name = profile_names.get(entry.provider_profile_id) if entry.provider_profile_id else None
    return ModelRead.model_validate(entry).model_copy(update={"usage_count": usage_count, "provider_profile_name": name})


async def _profile_names(session: AsyncSession) -> dict[uuid.UUID, str]:
    rows = await session.execute(select(ProviderProfile.id, ProviderProfile.name))
    return {profile_id: name for profile_id, name in rows.all()}


async def _ensure_profile(session: AsyncSession, profile_id: uuid.UUID | None) -> None:
    """An unknown profile is a 422 on the field, not a 500 on the foreign key."""
    if profile_id is not None and await session.get(ProviderProfile, profile_id) is None:
        raise ValidationFailed(
            "Provider profile not found",
            errors=[{"loc": ["body", "provider_profile_id"], "msg": "provider profile not found"}],
        )


async def list_models(session: AsyncSession) -> list[ModelRead]:
    counts = dict(
        (
            await session.execute(
                select(Agent.model_id, func.count()).where(Agent.model_id.is_not(None)).group_by(Agent.model_id)
            )
        ).all()
    )
    entries = (await session.scalars(select(ModelCatalogEntry).order_by(ModelCatalogEntry.title))).all()
    names = await _profile_names(session)
    return [_read(e, counts.get(e.id, 0), names) for e in entries]


async def get_model(session: AsyncSession, model_id: uuid.UUID, *, lock: bool = False) -> ModelCatalogEntry:
    query = select(ModelCatalogEntry).where(ModelCatalogEntry.id == model_id)
    if lock:
        query = query.with_for_update()
    entry = await session.scalar(query)
    if entry is None:
        raise NotFoundError("Model not found")
    return entry


async def usages_of(session: AsyncSession, model_id: uuid.UUID) -> list[ModelUsage]:
    rows = await session.execute(
        select(Agent.project_id, Project.name, Agent.id, Agent.name)
        .join(Project, Project.id == Agent.project_id)
        .where(Agent.model_id == model_id)
        .order_by(Project.name, Agent.name)
    )
    return [
        ModelUsage(project_id=project_id, project_name=project_name, agent_id=agent_id, agent_name=agent_name)
        for project_id, project_name, agent_id, agent_name in rows.all()
    ]


async def get_usages(session: AsyncSession, model_id: uuid.UUID) -> list[ModelUsage]:
    await get_model(session, model_id)
    return await usages_of(session, model_id)


async def _ensure_free(
    session: AsyncSession, *, title: str | None, identifier: str | None, exclude: uuid.UUID | None = None
) -> None:
    for column, value, message in (
        (ModelCatalogEntry.title, title, "Model title already in use"),
        (ModelCatalogEntry.identifier, identifier, "Model identifier already in use"),
    ):
        if value is None:
            continue
        query = select(ModelCatalogEntry.id).where(column == value)
        if exclude is not None:
            query = query.where(ModelCatalogEntry.id != exclude)
        if await session.scalar(query) is not None:
            raise ConflictError(message)


async def _commit(session: AsyncSession) -> None:
    """A concurrent write of the same title / identifier slips past the checks and hits the unique constraint."""
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise ConflictError("Model title or identifier already in use") from None


async def create_model(session: AsyncSession, data: ModelCreate) -> ModelRead:
    await _ensure_free(session, title=data.title, identifier=data.identifier)
    await _ensure_profile(session, data.provider_profile_id)
    entry = ModelCatalogEntry(
        title=data.title,
        identifier=data.identifier,
        harness=data.harness,
        provider_profile_id=data.provider_profile_id,
        input_price_per_mtok=data.input_price_per_mtok,
        output_price_per_mtok=data.output_price_per_mtok,
    )
    session.add(entry)
    await _commit(session)
    return _read(entry, 0, await _profile_names(session))


async def update_model(
    session: AsyncSession, model_id: uuid.UUID, data: ModelUpdate
) -> tuple[ModelRead, set[uuid.UUID]]:
    """Applies the fields sent. A new identifier or profile bumps the version of every linked agent (it changes
    what they run); a title or a price never does. Profile and prices accept null to clear them; the other
    fields ignore it. Returns the model and the projects whose agents show it."""
    entry = await get_model(session, model_id, lock=True)
    nullable = {"provider_profile_id", "input_price_per_mtok", "output_price_per_mtok"}
    changes = {k: v for k, v in data.model_dump(exclude_unset=True).items() if v is not None or k in nullable}
    await _ensure_profile(session, changes.get("provider_profile_id"))
    # Only values that differ from the current ones can collide with another entry.
    await _ensure_free(
        session,
        title=changes["title"] if changes.get("title", entry.title) != entry.title else None,
        identifier=changes["identifier"] if changes.get("identifier", entry.identifier) != entry.identifier else None,
        exclude=entry.id,
    )
    agents = (await session.scalars(select(Agent).where(Agent.model_id == entry.id))).all()
    runs_differently = ("identifier" in changes and changes["identifier"] != entry.identifier) or (
        "provider_profile_id" in changes and changes["provider_profile_id"] != entry.provider_profile_id
    )
    if runs_differently:
        for agent in agents:
            agent.version += 1
    for key, value in changes.items():
        setattr(entry, key, value)
    await _commit(session)
    return _read(entry, len(agents), await _profile_names(session)), {a.project_id for a in agents}


async def delete_model(
    session: AsyncSession, model_id: uuid.UUID, confirm_title: str | None
) -> set[uuid.UUID]:
    """Deletes a model. Unused: no confirmation. In use: `confirm_title` must repeat the title, and then the
    agents go back to the default model (version + 1) before the entry is removed. Returns the affected projects."""
    entry = await get_model(session, model_id, lock=True)
    # Counted after the lock: a link made while the confirmation modal was open is seen here.
    agents = (await session.scalars(select(Agent).where(Agent.model_id == entry.id))).all()
    if agents:
        if confirm_title is None:
            raise ModelInUseError(
                "Model is used by agents", usages=[u.model_dump(mode="json") for u in await usages_of(session, entry.id)]
            )
        if confirm_title.strip() != entry.title:
            raise ValidationFailed(
                "Confirmation does not match",
                errors=[{"loc": ["query", "confirm_title"], "msg": "must match the model title"}],
            )
        for agent in agents:
            agent.model = None
            agent.model_id = None
            agent.version += 1
        await session.flush()
    await session.delete(entry)
    await _commit(session)
    return {a.project_id for a in agents}
