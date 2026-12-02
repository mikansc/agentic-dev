"""The instance-wide settings and their effective values (data-model.md, "Valor em vigor")."""

from typing import Any

from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.harnesses import get_harness
from app.models import AppSettings, ModelCatalogEntry
from app.models.app_settings import SINGLETON_ID
from app.schemas.app_settings import AppSettingsRead, AppSettingsUpdate, advanceable_columns
from app.schemas.model_catalog import ModelRef
from app.services.errors import ValidationFailed


async def get_or_create(session: AsyncSession) -> AppSettings:
    """The single row; created with the defaults when missing (databases built without migrations).

    Concurrent first reads may all find it missing, so the insert skips a row another request
    already wrote instead of failing on the primary key.
    """
    row = await session.get(AppSettings, SINGLETON_ID)
    if row is None:
        insert = postgresql.insert if session.get_bind().dialect.name == "postgresql" else sqlite.insert
        values: dict[str, Any] = {
            "id": SINGLETON_ID,
            "instance_name": None,
            "new_project_auto_advance": {},
            "structured_output_model_id": None,
        }
        await session.execute(insert(AppSettings).values(**values).on_conflict_do_nothing(index_elements=["id"]))
        row = await session.get_one(AppSettings, SINGLETON_ID)
    return row


def effective(row: AppSettings, model: ModelCatalogEntry | None = None) -> AppSettingsRead:
    saved = row.new_project_auto_advance or {}
    model_ref = ModelRef.model_validate(model) if model is not None else None
    model_id = model.id if model is not None else None
    return AppSettingsRead(
        instance_name=row.instance_name or get_settings().app_name,
        new_project_auto_advance={key: bool(saved.get(key, False)) for key in advanceable_columns()},
        structured_output_model_id=model_id,
        structured_output_model=model_ref,
    )


async def effective_for(session: AsyncSession) -> AppSettingsRead:
    row = await get_or_create(session)
    model = (
        await session.get(ModelCatalogEntry, row.structured_output_model_id)
        if row.structured_output_model_id is not None
        else None
    )
    return effective(row, model)


async def update(session: AsyncSession, data: AppSettingsUpdate) -> AppSettingsRead:
    """Saves instance settings and validates `structured_output_model_id` when set (FR-012)."""
    entry: ModelCatalogEntry | None = None
    if data.structured_output_model_id is not None:
        entry = await session.get(ModelCatalogEntry, data.structured_output_model_id)
        if entry is None:
            raise ValidationFailed(
                "Unknown model",
                errors=[{"loc": ["body", "structured_output_model_id"], "msg": "model not found"}],
            )
        if not get_harness(entry.harness).supports_structured_output:
            raise ValidationFailed(
                "Model harness does not support structured output",
                errors=[
                    {
                        "loc": ["body", "structured_output_model_id"],
                        "msg": "model harness does not support structured output",
                    }
                ],
            )
        if entry.provider_profile_id is None:
            raise ValidationFailed(
                "Structured output model requires a provider profile",
                errors=[
                    {
                        "loc": ["body", "structured_output_model_id"],
                        "msg": "model must have a provider profile configured",
                    }
                ],
            )
    row = await get_or_create(session)
    row.instance_name = data.instance_name
    row.new_project_auto_advance = dict(data.new_project_auto_advance)
    row.structured_output_model_id = data.structured_output_model_id
    await session.commit()
    return effective(row, entry)


async def reset(session: AsyncSession) -> AppSettingsRead:
    """Back to the defaults: the name follows AGENTIC_APP_NAME again, columns are off, and model is cleared."""
    row = await get_or_create(session)
    row.instance_name = None
    row.new_project_auto_advance = {}
    row.structured_output_model_id = None
    await session.commit()
    return effective(row)
