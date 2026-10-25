"""Personal access tokens: issue, list, revoke and authenticate (ADR-0007, contracts/tokens-api.md)."""

import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import generate_personal_token, hash_token
from app.models import PersonalAccessToken, TokenScope
from app.models.mixins import utcnow
from app.schemas.personal_token import (
    PersonalTokenCreate,
    PersonalTokenIssued,
    PersonalTokenRead,
    as_utc,
    token_state,
)
from app.services.errors import ConflictError, NotFoundError

# last_used_at is written at most this often per token, so reads do not turn into writes.
LAST_USED_INTERVAL = timedelta(seconds=60)


def _is_active(token: PersonalAccessToken) -> bool:
    return token_state(token.revoked_at, token.expires_at, utcnow()) == "active"


async def list_for(session: AsyncSession, owner: str) -> list[PersonalTokenRead]:
    """Every token of `owner` (any state), newest first."""
    rows = await session.scalars(
        select(PersonalAccessToken)
        .where(PersonalAccessToken.owner_username == owner)
        .order_by(PersonalAccessToken.created_at.desc(), PersonalAccessToken.id.desc())
    )
    return [PersonalTokenRead.model_validate(row) for row in rows]


async def issue(session: AsyncSession, owner: str, data: PersonalTokenCreate) -> PersonalTokenIssued:
    """Creates a token and returns its plaintext once. Names are unique among the owner's active tokens."""
    existing = await session.scalars(
        select(PersonalAccessToken).where(
            PersonalAccessToken.owner_username == owner, PersonalAccessToken.name == data.name
        )
    )
    if any(_is_active(token) for token in existing):
        raise ConflictError("An active token with this name already exists", field="name")
    plaintext, digest, prefix = generate_personal_token()
    now = utcnow()
    token = PersonalAccessToken(
        owner_username=owner,
        name=data.name,
        scope=TokenScope(data.scope),
        token_hash=digest,
        token_prefix=prefix,
        created_at=now,
        updated_at=now,
        expires_at=now + timedelta(days=data.expires_in_days) if data.expires_in_days is not None else None,
    )
    session.add(token)
    await session.commit()
    return PersonalTokenIssued(**PersonalTokenRead.model_validate(token).model_dump(exclude={"state"}), token=plaintext)


async def revoke(session: AsyncSession, owner: str, token_id: uuid.UUID) -> None:
    """Idempotent. A token of another user is reported as missing, so its existence is not revealed."""
    token = await session.get(PersonalAccessToken, token_id)
    if token is None or token.owner_username != owner:
        raise NotFoundError("Token not found")
    if token.revoked_at is None:
        token.revoked_at = utcnow()
        await session.commit()


async def authenticate(session: AsyncSession, raw: str) -> PersonalAccessToken | None:
    """The token with this plaintext, only while active (not revoked, not expired)."""
    token = await session.scalar(select(PersonalAccessToken).where(PersonalAccessToken.token_hash == hash_token(raw)))
    if token is None or not _is_active(token):
        return None
    return token


async def touch_last_used(session: AsyncSession, token: PersonalAccessToken) -> None:
    now = utcnow()
    if token.last_used_at is None or now - as_utc(token.last_used_at) >= LAST_USED_INTERVAL:
        token.last_used_at = now
        await session.commit()
