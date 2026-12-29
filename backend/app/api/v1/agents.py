import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from app.api.deps import SessionDep
from app.schemas.agents import AgentCreate, AgentDetail, AgentRead, AgentUpdate
from app.schemas.ws_messages import AgentsChanged, AgentTagsChanged
from app.services import agent_presets
from app.services import agents as service
from app.services import projects as project_service
from app.services.connection_manager import manager

router = APIRouter(prefix="/projects/{project_id}/agents", tags=["agents"])


async def _notify(project_id: uuid.UUID, *, is_global: bool = False) -> None:
    if is_global:
        await manager.broadcast_all_projects(lambda pid: AgentsChanged(project_id=pid))
        return
    await manager.broadcast(project_id, AgentsChanged(project_id=project_id))


async def _notify_tags_changed() -> None:
    await manager.broadcast_all_projects(lambda pid: AgentTagsChanged(project_id=pid))


@router.get("", response_model=list[AgentRead])
async def list_agents(
    project_id: uuid.UUID,
    session: SessionDep,
    scope: service.AgentScopeFilter = "all",
    q: str | None = None,
    tag_ids: Annotated[list[uuid.UUID] | None, Query()] = None,
    tag_mode: service.AgentTagMode = "and",
    untagged: bool = False,
) -> list[AgentRead]:
    await project_service.get_project(session, project_id)
    return await service.list_agents(
        session,
        project_id,
        scope=scope,
        q=q,
        tag_ids=tag_ids,
        tag_mode=tag_mode,
        untagged=untagged,
    )


@router.post("", response_model=AgentDetail, status_code=status.HTTP_201_CREATED)
async def create_agent(project_id: uuid.UUID, data: AgentCreate, session: SessionDep) -> AgentDetail:
    await project_service.get_project(session, project_id)
    agent = await service.create_agent(session, project_id, data)
    has_tags = bool(agent.tags)
    await _notify(project_id, is_global=agent.is_global)
    if has_tags:
        await _notify_tags_changed()
    return await service.to_detail(session, agent, project_id)


@router.post("/presets/pr-writer", response_model=AgentDetail)
async def ensure_pr_writer(project_id: uuid.UUID, session: SessionDep) -> AgentDetail:
    """The project's "PR writer" agent, created from the preset if missing (feature 027). Pipelines are untouched."""
    await project_service.get_project(session, project_id)
    agent = await agent_presets.ensure_preset(session, project_id, agent_presets.PR_WRITER)
    await _notify(project_id, is_global=agent.is_global)
    return await service.to_detail(session, agent, project_id)


@router.get("/{agent_id}", response_model=AgentDetail)
async def get_agent(project_id: uuid.UUID, agent_id: uuid.UUID, session: SessionDep) -> AgentDetail:
    await project_service.get_project(session, project_id)
    return await service.to_detail(session, await service.get_agent(session, project_id, agent_id), project_id)


@router.patch("/{agent_id}", response_model=AgentDetail)
async def update_agent(
    project_id: uuid.UUID, agent_id: uuid.UUID, data: AgentUpdate, session: SessionDep
) -> AgentDetail:
    await project_service.get_project(session, project_id)
    existing = await service.get_agent(session, project_id, agent_id)
    was_global = existing.is_global
    prev_tag_ids = {t.id for t in existing.tags}
    agent = await service.update_agent(session, existing, data)
    new_tag_ids = {t.id for t in agent.tags}
    tags_changed = new_tag_ids != prev_tag_ids or (agent.is_global != was_global and bool(new_tag_ids))
    await _notify(project_id, is_global=agent.is_global)
    if tags_changed:
        await _notify_tags_changed()
    return await service.to_detail(session, agent, project_id)


@router.delete("/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_agent(project_id: uuid.UUID, agent_id: uuid.UUID, session: SessionDep) -> Response:
    await project_service.get_project(session, project_id)
    agent = await service.get_agent(session, project_id, agent_id)
    was_global = agent.is_global
    had_tags = bool(agent.tags)
    await service.delete_agent(session, agent)
    await _notify(project_id, is_global=was_global)
    if had_tags:
        await _notify_tags_changed()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
