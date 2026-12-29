import uuid

from fastapi import APIRouter, Response, status

from app.api.deps import SessionDep
from app.schemas.agent_tags import AgentTagCreate, AgentTagRead, AgentTagUpdate
from app.schemas.ws_messages import AgentTagsChanged
from app.services import agent_tags as service
from app.services.connection_manager import manager

# Global tag catalog shared by every project: any authenticated credential reads, writes need the write scope (D3).
router = APIRouter(prefix="/agent-tags", tags=["agent-tags"])


async def _notify_tags_changed() -> None:
    await manager.broadcast_all_projects(lambda pid: AgentTagsChanged(project_id=pid))


@router.get("", response_model=list[AgentTagRead])
async def list_agent_tags(session: SessionDep) -> list[AgentTagRead]:
    return await service.list_tags(session)


@router.post("", response_model=AgentTagRead, status_code=status.HTTP_201_CREATED)
async def create_agent_tag(data: AgentTagCreate, session: SessionDep) -> AgentTagRead:
    tag = await service.create_tag(session, data)
    await _notify_tags_changed()
    return tag


@router.patch("/{tag_id}", response_model=AgentTagRead)
async def update_agent_tag(tag_id: uuid.UUID, data: AgentTagUpdate, session: SessionDep) -> AgentTagRead:
    tag = await service.update_tag(session, tag_id, data)
    await _notify_tags_changed()
    return tag


@router.delete("/{tag_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_agent_tag(tag_id: uuid.UUID, session: SessionDep, confirm: bool = False) -> Response:
    await service.delete_tag(session, tag_id, confirm=confirm)
    await _notify_tags_changed()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
