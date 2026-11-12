import uuid
from datetime import datetime

from pydantic import BaseModel


class RunnerWhoami(BaseModel):
    """Who a runner token belongs to; `setup` shows it before saving the token (D8)."""

    user_id: uuid.UUID
    github_login: str
    name: str | None
    token_name: str
    token_prefix: str
    scope: str
    expires_at: datetime | None
