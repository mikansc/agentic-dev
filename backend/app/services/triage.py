"""Current triage decision of a group of calls: stage + agent (registro de chamadas, D9). No history is kept."""

import uuid
from typing import Any

from sqlalchemy import ColumnElement, and_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import UsageRecord, UsageTriage, UsageTriageDecision, User
from app.models.mixins import utcnow
from app.schemas.usage import AgentCallTriageRead, AgentCallTriageWrite
from app.schemas.user import UserRef
from app.services.errors import ConflictError, NotFoundError

TriageKey = tuple[str, str, uuid.UUID | None, str | None]


def triage_key(stage_kind: str, stage_key: str, agent_id: uuid.UUID | None, agent_name: str) -> TriageKey:
    """The agent is told apart by its id, or by its name once it was deleted."""
    return (stage_kind, stage_key, agent_id, None if agent_id is not None else agent_name)


def _identity(table: Any, data: AgentCallTriageWrite) -> list[ColumnElement[bool]]:
    agent = table.agent_id == data.agent_id if data.agent_id else and_(table.agent_id.is_(None), table.agent_name == data.agent_name)
    return [table.stage_kind == data.stage_kind, table.stage_key == data.stage_key, agent]


async def read_all(session: AsyncSession, project_id: uuid.UUID) -> dict[TriageKey, AgentCallTriageRead]:
    """The project's triages by group key, with their authors."""
    rows = (
        await session.execute(
            select(UsageTriage, User)
            .outerjoin(User, User.id == UsageTriage.decided_by_id)
            .where(UsageTriage.project_id == project_id)
        )
    ).all()
    return {
        triage_key(t.stage_kind, t.stage_key, t.agent_id, t.agent_name): _read(t, author) for t, author in rows
    }


def _read(triage: UsageTriage, author: User | None) -> AgentCallTriageRead:
    return AgentCallTriageRead(
        decision=triage.decision,
        note=triage.note,
        decided_by=UserRef.model_validate(author) if author else None,
        decided_at=triage.decided_at,
        agent_version=triage.agent_version,
    )


async def save(
    session: AsyncSession, project_id: uuid.UUID, data: AgentCallTriageWrite, user_id: uuid.UUID
) -> AgentCallTriageRead | None:
    """Replaces the group's decision; `none` removes it and returns None."""
    latest = await session.scalar(
        select(UsageRecord)
        .where(UsageRecord.project_id == project_id, *_identity(UsageRecord, data))
        .order_by(UsageRecord.occurred_at.desc())
        .limit(1)
    )
    if latest is None:
        raise NotFoundError("Call group not found")
    existing = await session.scalar(select(UsageTriage).where(UsageTriage.project_id == project_id, *_identity(UsageTriage, data)))

    if data.decision == "none":
        if existing is not None:
            await session.delete(existing)
            await session.commit()
        return None

    note = (data.note or "").strip() or None
    values: dict[str, Any] = {
        "decision": UsageTriageDecision(data.decision),
        "note": note,
        "decided_by_id": user_id,
        "decided_at": utcnow(),
        "agent_version": latest.agent_version,
    }
    if existing is None:
        existing = UsageTriage(
            project_id=project_id,
            stage_kind=data.stage_kind,
            stage_key=data.stage_key,
            agent_id=data.agent_id,
            agent_name=latest.agent_name,
            **values,
        )
        session.add(existing)
    else:
        for field, value in values.items():
            setattr(existing, field, value)
    try:
        await session.commit()
    except IntegrityError as exc:  # two first saves of the same group raced
        await session.rollback()
        raise ConflictError("The group was triaged at the same time; try again") from exc
    author = await session.get(User, user_id)
    return _read(existing, author)
