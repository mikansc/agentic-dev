import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints, computed_field

from app.models.enums import TokenScope

TokenState = Literal["active", "expired", "revoked"]


def as_utc(value: datetime) -> datetime:
    """SQLite hands timestamps back without a zone; they are always stored in UTC."""
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def token_state(revoked_at: datetime | None, expires_at: datetime | None, now: datetime) -> TokenState:
    if revoked_at is not None:
        return "revoked"
    if expires_at is not None and as_utc(expires_at) <= now:
        return "expired"
    return "active"


class PersonalTokenCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    scope: Literal["read", "write", "runner"]
    # None = never expires.
    expires_in_days: Literal[30, 90] | None = 30


class PersonalTokenRead(BaseModel):
    """A token without its value or hash."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    scope: TokenScope
    token_prefix: str
    created_at: datetime
    expires_at: datetime | None
    last_used_at: datetime | None
    revoked_at: datetime | None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def state(self) -> TokenState:
        return token_state(self.revoked_at, self.expires_at, datetime.now(UTC))


class PersonalTokenIssued(PersonalTokenRead):
    # Plaintext value; only in the creation response.
    token: str
