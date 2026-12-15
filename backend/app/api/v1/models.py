import uuid

from fastapi import APIRouter, Depends, Response, status

from app.api.deps import SessionDep
from app.core.permissions import Permission, require
from app.schemas.model_catalog import ModelCreate, ModelRead, ModelUpdate, ModelUsage
from app.schemas.ws_messages import AgentsChanged
from app.services import model_catalog as service
from app.services.connection_manager import manager

router = APIRouter(prefix="/models", tags=["models"])

# Everyone reads the catalog (agents show their model); changing it takes `settings.manage`.
manage = [Depends(require(Permission.SETTINGS_MANAGE))]


async def _notify(project_ids: set[uuid.UUID | None]) -> None:
    """After the commit: the agents of these projects changed (identifier, title or link)."""
    if None in project_ids:
        await manager.broadcast_all_projects(lambda pid: AgentsChanged(project_id=pid))
        return
    for project_id in sorted((pid for pid in project_ids if pid is not None), key=str):
        await manager.broadcast(project_id, AgentsChanged(project_id=project_id))


@router.get("", response_model=list[ModelRead])
async def list_models(session: SessionDep) -> list[ModelRead]:
    return await service.list_models(session)


@router.post("", response_model=ModelRead, status_code=status.HTTP_201_CREATED, dependencies=manage)
async def create_model(data: ModelCreate, session: SessionDep) -> ModelRead:
    return await service.create_model(session, data)


@router.patch("/{model_id}", response_model=ModelRead, dependencies=manage)
async def update_model(model_id: uuid.UUID, data: ModelUpdate, session: SessionDep) -> ModelRead:
    model, projects = await service.update_model(session, model_id, data)
    await _notify(projects)
    return model


@router.delete("/{model_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=manage)
async def delete_model(model_id: uuid.UUID, session: SessionDep, confirm_title: str | None = None) -> Response:
    """Unused models go without confirmation; models in use (by agents or instance settings) need `confirm_title` to repeat the title."""
    await _notify(await service.delete_model(session, model_id, confirm_title))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{model_id}/usage", response_model=list[ModelUsage], dependencies=manage)
async def model_usage(model_id: uuid.UUID, session: SessionDep) -> list[ModelUsage]:
    return await service.get_usages(session, model_id)
