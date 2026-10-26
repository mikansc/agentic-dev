"""Audit trail of logins and user management (FR-024a, contracts/users-api.md)."""

import uuid
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditEvent, AuditEventType


def record(
    session: AsyncSession,
    type: AuditEventType,
    *,
    actor_id: uuid.UUID | None = None,
    target_id: uuid.UUID | None = None,
    github_login: str | None = None,
    reason: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Adds the event to `session`; it is saved with the caller's commit, together with what it describes."""
    session.add(
        AuditEvent(
            type=type,
            actor_id=actor_id,
            target_id=target_id,
            github_login=github_login,
            reason=reason,
            details=details or {},
        )
    )


async def list_events(
    session: AsyncSession, *, limit: int, offset: int, user_id: uuid.UUID | None = None
) -> tuple[list[AuditEvent], int | None]:
    """A page of events, newest first, and the offset of the next page (None on the last one)."""
    query = select(AuditEvent).order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
    if user_id is not None:
        query = query.where(or_(AuditEvent.actor_id == user_id, AuditEvent.target_id == user_id))
    rows = list(await session.scalars(query.offset(offset).limit(limit + 1)))
    next_offset = offset + limit if len(rows) > limit else None
    return rows[:limit], next_offset
