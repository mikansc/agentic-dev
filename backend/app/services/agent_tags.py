"""Global agent tag catalog (epic b88e5fc2, D1-D3). Tags never touch the execution fields or the version of agents."""

import uuid
from dataclasses import dataclass

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Agent, AgentTag, Project, agent_tag_links
from app.schemas.agent_tags import (
    TAG_COLORS,
    AgentTagCreate,
    AgentTagRead,
    AgentTagUpdate,
    normalize_tag_name,
)
from app.services.errors import NotFoundError, TagInUseError, TagNameConflictError


@dataclass(frozen=True)
class TagUsage:
    agent_count: int = 0
    global_agent_count: int = 0
    project_count: int = 0

    def as_extra(self) -> dict[str, int]:
        return {
            "agent_count": self.agent_count,
            "global_agent_count": self.global_agent_count,
            "project_count": self.project_count,
        }


async def _usages(session: AsyncSession, tag_ids: list[uuid.UUID] | None = None) -> dict[uuid.UUID, TagUsage]:
    stmt = (
        select(
            agent_tag_links.c.tag_id,
            func.count(Agent.id),
            func.count(Agent.id).filter(Agent.project_id.is_(None)),
            func.count(func.distinct(Agent.project_id)),
        )
        .join(Agent, Agent.id == agent_tag_links.c.agent_id)
        .group_by(agent_tag_links.c.tag_id)
    )
    if tag_ids is not None:
        stmt = stmt.where(agent_tag_links.c.tag_id.in_(tag_ids))
    rows = (await session.execute(stmt)).all()
    total_projects: int | None = None
    usages: dict[uuid.UUID, TagUsage] = {}
    for tag_id, agents, global_agents, local_projects in rows:
        if global_agents:
            if total_projects is None:
                total_projects = (await session.execute(select(func.count(Project.id)))).scalar_one()
            projects = total_projects
        else:
            projects = local_projects
        usages[tag_id] = TagUsage(agents, global_agents, projects)
    return usages


def _read(tag: AgentTag, usage: TagUsage) -> AgentTagRead:
    return AgentTagRead(
        id=tag.id,
        name=tag.name,
        color=tag.color,
        created_at=tag.created_at,
        updated_at=tag.updated_at,
        **usage.as_extra(),
    )


async def list_tags(session: AsyncSession) -> list[AgentTagRead]:
    tags = (await session.execute(select(AgentTag))).scalars().all()
    usages = await _usages(session)
    ordered = sorted(tags, key=lambda t: (t.name_key, t.name))
    return [_read(tag, usages.get(tag.id, TagUsage())) for tag in ordered]


async def _get(session: AsyncSession, tag_id: uuid.UUID) -> AgentTag:
    tag = await session.get(AgentTag, tag_id)
    if tag is None:
        raise NotFoundError("Tag not found")
    return tag


async def _ensure_free_name(session: AsyncSession, name_key: str, *, except_id: uuid.UUID | None = None) -> None:
    stmt = select(AgentTag.id).where(AgentTag.name_key == name_key)
    if except_id is not None:
        stmt = stmt.where(AgentTag.id != except_id)
    if (await session.execute(stmt)).first() is not None:
        raise TagNameConflictError("Another tag already has this name")


async def _least_used_color(session: AsyncSession) -> str:
    rows = (await session.execute(select(AgentTag.color, func.count()).group_by(AgentTag.color))).all()
    used = {color: count for color, count in rows}
    return min(TAG_COLORS, key=lambda color: (used.get(color, 0), TAG_COLORS.index(color)))


async def create_tag(session: AsyncSession, data: AgentTagCreate) -> AgentTagRead:
    name_key = normalize_tag_name(data.name)
    await _ensure_free_name(session, name_key)
    color = data.color or await _least_used_color(session)
    tag = AgentTag(name=data.name, name_key=name_key, color=color)
    session.add(tag)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise TagNameConflictError("Another tag already has this name") from None
    await session.refresh(tag)
    return _read(tag, TagUsage())


async def update_tag(session: AsyncSession, tag_id: uuid.UUID, data: AgentTagUpdate) -> AgentTagRead:
    tag = await _get(session, tag_id)
    if data.name is not None:
        name_key = normalize_tag_name(data.name)
        await _ensure_free_name(session, name_key, except_id=tag.id)
        tag.name, tag.name_key = data.name, name_key
    if data.color is not None:
        tag.color = data.color
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise TagNameConflictError("Another tag already has this name") from None
    await session.refresh(tag)
    usage = (await _usages(session, [tag.id])).get(tag.id, TagUsage())
    return _read(tag, usage)


async def delete_tag(session: AsyncSession, tag_id: uuid.UUID, *, confirm: bool) -> None:
    tag = await _get(session, tag_id)
    usage = (await _usages(session, [tag.id])).get(tag.id, TagUsage())
    if usage.agent_count > 0 and not confirm:
        raise TagInUseError("Tag is linked to agents", **usage.as_extra())
    # Explicit: SQLite (tests) does not enforce ON DELETE CASCADE without PRAGMA foreign_keys.
    await session.execute(delete(agent_tag_links).where(agent_tag_links.c.tag_id == tag.id))
    await session.delete(tag)
    await session.commit()
