import uuid

from fastapi import APIRouter, Depends, Response, status

from app.api.deps import SessionDep
from app.core.permissions import Permission, require
from app.schemas.provider_profiles import ProviderProfileCreate, ProviderProfileRead, ProviderProfileUpdate
from app.services import provider_profiles as service

# Every route, the listing included, takes `settings.manage`: profiles hold endpoints and secrets (D10).
router = APIRouter(
    prefix="/provider-profiles",
    tags=["provider-profiles"],
    dependencies=[Depends(require(Permission.SETTINGS_MANAGE))],
)


@router.get("", response_model=list[ProviderProfileRead])
async def list_profiles(session: SessionDep) -> list[ProviderProfileRead]:
    return await service.list_profiles(session)


@router.post("", response_model=ProviderProfileRead, status_code=status.HTTP_201_CREATED)
async def create_profile(data: ProviderProfileCreate, session: SessionDep) -> ProviderProfileRead:
    return await service.create_profile(session, data)


@router.patch("/{profile_id}", response_model=ProviderProfileRead)
async def update_profile(profile_id: uuid.UUID, data: ProviderProfileUpdate, session: SessionDep) -> ProviderProfileRead:
    return await service.update_profile(session, profile_id, data)


@router.delete("/{profile_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_profile(profile_id: uuid.UUID, session: SessionDep) -> Response:
    """Refused with 409 and the list of models while any model uses the profile."""
    await service.delete_profile(session, profile_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
