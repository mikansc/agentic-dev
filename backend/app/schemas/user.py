import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator

from app.models import UserRole, UserStatus

# Deliberately loose: GitHub decides which emails exist; this only rejects obvious typos.
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_email(value: str) -> str:
    value = value.strip().lower()
    if len(value) > 320 or not EMAIL_RE.match(value):
        raise ValueError("must be an email address")
    return value


class UserRef(BaseModel):
    """Who did something, in lists and the audit trail."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    github_login: str | None


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    github_login: str | None
    name: str | None
    avatar_url: str | None
    role: UserRole
    status: UserStatus
    is_root: bool
    invited_by: UserRef | None = None
    created_at: datetime
    last_login_at: datetime | None


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str
    role: Literal["admin", "member"] = "member"

    _check_email = field_validator("email")(normalize_email)


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str | None = None
    role: Literal["admin", "member"] | None = None

    @field_validator("email")
    @classmethod
    def _check_email(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("email must not be null")
        return normalize_email(value)
