import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.models import AuditEventType
from app.schemas.user import UserRef


class AuditEventRead(BaseModel):
    id: uuid.UUID
    created_at: datetime
    type: AuditEventType
    actor: UserRef | None
    target: UserRef | None
    github_login: str | None
    reason: str | None
    details: dict[str, Any]


class AuditEventPage(BaseModel):
    items: list[AuditEventRead]
    next_offset: int | None
