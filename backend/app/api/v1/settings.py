from fastapi import APIRouter, Depends

from app.api.deps import SessionDep
from app.core.permissions import Permission, require
from app.schemas.app_settings import AppSettingsRead, AppSettingsUpdate
from app.services import app_settings as service

router = APIRouter(tags=["settings"])


@router.get("/settings", response_model=AppSettingsRead)
async def get_app_settings(session: SessionDep) -> AppSettingsRead:
    """The instance-wide settings in effect; readable by every user."""
    return await service.effective_for(session)


@router.put(
    "/settings", response_model=AppSettingsRead, dependencies=[Depends(require(Permission.SETTINGS_MANAGE))]
)
async def update_app_settings(data: AppSettingsUpdate, session: SessionDep) -> AppSettingsRead:
    """Saves the instance name and the default auto-advance of new projects (last write wins)."""
    return await service.update(session, data)


@router.post(
    "/settings/reset", response_model=AppSettingsRead, dependencies=[Depends(require(Permission.SETTINGS_MANAGE))]
)
async def reset_app_settings(session: SessionDep) -> AppSettingsRead:
    """Back to the defaults: the name follows AGENTIC_APP_NAME again and every column is off."""
    return await service.reset(session)
