"""The instance-wide settings and their effective values (data-model.md, "Valor em vigor")."""

from typing import Any

from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import AppSettings
from app.models.app_settings import SINGLETON_ID
from app.schemas.app_settings import AppSettingsRead, AppSettingsUpdate, advanceable_columns


async def get_or_create(session: AsyncSession) -> AppSettings:
    """The single row; created with the defaults when missing (databases built without migrations).

    Concurrent first reads may all find it missing, so the insert skips a row another request
    already wrote instead of failing on the primary key.
    """
    row = await session.get(AppSettings, SINGLETON_ID)
    if row is None:
        insert = postgresql.insert if session.get_bind().dialect.name == "postgresql" else sqlite.insert
        values: dict[str, Any] = {"id": SINGLETON_ID, "instance_name": None, "new_project_auto_advance": {}}
        await session.execute(insert(AppSettings).values(**values).on_conflict_do_nothing(index_elements=["id"]))
        row = await session.get_one(AppSettings, SINGLETON_ID)
    return row


def effective(row: AppSettings) -> AppSettingsRead:
    saved = row.new_project_auto_advance or {}
    return AppSettingsRead(
        instance_name=row.instance_name or get_settings().app_name,
        new_project_auto_advance={c: bool(saved.get(c.value, False)) for c in advanceable_columns()},
    )


async def effective_for(session: AsyncSession) -> AppSettingsRead:
    return effective(await get_or_create(session))


async def update(session: AsyncSession, data: AppSettingsUpdate) -> AppSettingsRead:
    """Saves both values (last write wins)."""
    row = await get_or_create(session)
    row.instance_name = data.instance_name
    row.new_project_auto_advance = dict(data.new_project_auto_advance)
    await session.commit()
    return effective(row)


async def reset(session: AsyncSession) -> AppSettingsRead:
    """Back to the defaults: the name follows AGENTIC_APP_NAME again and every column is off."""
    row = await get_or_create(session)
    row.instance_name = None
    row.new_project_auto_advance = {}
    await session.commit()
    return effective(row)
