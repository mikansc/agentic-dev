from fastapi import APIRouter, Depends

from app.api.deps import SessionDep
from app.core.permissions import Permission, require
from app.schemas.app_settings import (
    AppSettingsRead,
    AppSettingsUpdate,
    StructuredOutputTestRequest,
    StructuredOutputTestResult,
)
from app.services import app_settings as service
from app.services import structured_output

router = APIRouter(tags=["settings"])


@router.get("/settings", response_model=AppSettingsRead)
async def get_app_settings(session: SessionDep) -> AppSettingsRead:
    """The instance-wide settings in effect; readable by every user."""
    return await service.effective_for(session)


@router.put(
    "/settings", response_model=AppSettingsRead, dependencies=[Depends(require(Permission.SETTINGS_MANAGE))]
)
async def update_app_settings(data: AppSettingsUpdate, session: SessionDep) -> AppSettingsRead:
    """Saves the instance name, default auto-advance, and structured output model (last write wins)."""
    return await service.update(session, data)


@router.post(
    "/settings/reset", response_model=AppSettingsRead, dependencies=[Depends(require(Permission.SETTINGS_MANAGE))]
)
async def reset_app_settings(session: SessionDep) -> AppSettingsRead:
    """Back to the defaults: the name follows AGENTIC_APP_NAME again, columns are off, and model is cleared."""
    return await service.reset(session)


@router.post(
    "/settings/structured-output/test",
    response_model=StructuredOutputTestResult,
    dependencies=[Depends(require(Permission.SETTINGS_MANAGE))],
)
async def test_structured_output(
    data: StructuredOutputTestRequest, session: SessionDep
) -> StructuredOutputTestResult:
    """Runs a real diagnostic structured extraction against `model_id` without recording usage (FR-013)."""
    probe = await structured_output.probe_structured_output(session, data.model_id)
    return StructuredOutputTestResult.model_validate(probe)
