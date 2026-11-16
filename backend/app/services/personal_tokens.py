"""Personal access tokens: issue, list, revoke and authenticate (ADR-0007, contracts/tokens-api.md)."""

import uuid
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import generate_personal_token, hash_token
from app.models import PersonalAccessToken, TokenScope, User, UserStatus
from app.models.mixins import utcnow
from app.schemas.personal_token import (
    PersonalTokenCreate,
    PersonalTokenIssued,
    PersonalTokenRead,
    as_utc,
    token_state,
)
from app.services.connection_manager import manager
from app.services.errors import ConflictError, NotFoundError, RunnerTokenRefusedError

# last_used_at is written at most this often per token, so reads do not turn into writes.
LAST_USED_INTERVAL = timedelta(seconds=60)


def _is_active(token: PersonalAccessToken) -> bool:
    return token_state(token.revoked_at, token.expires_at, utcnow()) == "active"


async def list_for(session: AsyncSession, owner: uuid.UUID) -> list[PersonalTokenRead]:
    """Every token of `owner` (any state), newest first."""
    rows = await session.scalars(
        select(PersonalAccessToken)
        .where(PersonalAccessToken.owner_id == owner)
        .order_by(PersonalAccessToken.created_at.desc(), PersonalAccessToken.id.desc())
    )
    return [PersonalTokenRead.model_validate(row) for row in rows]


async def issue(session: AsyncSession, owner: uuid.UUID, data: PersonalTokenCreate) -> PersonalTokenIssued:
    """Creates a token and returns its plaintext once. Names are unique among the owner's active tokens."""
    existing = await session.scalars(
        select(PersonalAccessToken).where(
            PersonalAccessToken.owner_id == owner, PersonalAccessToken.name == data.name
        )
    )
    if any(_is_active(token) for token in existing):
        raise ConflictError("An active token with this name already exists", field="name")
    plaintext, digest, prefix = generate_personal_token()
    now = utcnow()
    token = PersonalAccessToken(
        owner_id=owner,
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


async def revoke(session: AsyncSession, owner: uuid.UUID, token_id: uuid.UUID) -> None:
    """Idempotent. A token of another user is reported as missing, so its existence is not revealed."""
    token = await session.get(PersonalAccessToken, token_id)
    if token is None or token.owner_id != owner:
        raise NotFoundError("Token not found")
    if token.revoked_at is None:
        token.revoked_at = utcnow()
        await session.commit()
    if token.scope == TokenScope.RUNNER:
        # The machine using it is disconnected right away (D3, CA-06).
        await manager.disconnect_token(token.id)


async def revoke_all_for(session: AsyncSession, owner: uuid.UUID) -> None:
    """Revokes every active token of `owner` (user disabled, FR-021). Left to the caller's commit."""
    await session.execute(
        update(PersonalAccessToken)
        .where(PersonalAccessToken.owner_id == owner, PersonalAccessToken.revoked_at.is_(None))
        .values(revoked_at=utcnow())
        .execution_options(synchronize_session=False)
    )


async def authenticate(session: AsyncSession, raw: str) -> tuple[PersonalAccessToken, User] | None:
    """The token with this plaintext and its owner, only while the token is active and the owner too (FR-018)."""
    row = (
        await session.execute(
            select(PersonalAccessToken, User)
            .join(User, User.id == PersonalAccessToken.owner_id)
            .where(PersonalAccessToken.token_hash == hash_token(raw))
        )
    ).first()
    if row is None:
        return None
    token, owner = row
    if not _is_active(token) or owner.status != UserStatus.ACTIVE:
        return None
    return token, owner


async def runner_identity(session: AsyncSession, raw: str) -> tuple[PersonalAccessToken, User]:
    """The active runner token with this plaintext and its owner, or why it is refused (GET /runner/whoami, D8).

    Unlike `authenticate`, the refusal says whether the token is unknown, revoked, expired, of a disabled
    user or of another scope: whoever asks already holds the plaintext, so nothing new is revealed."""
    row = None
    if raw:
        row = (
            await session.execute(
                select(PersonalAccessToken, User)
                .join(User, User.id == PersonalAccessToken.owner_id)
                .where(PersonalAccessToken.token_hash == hash_token(raw))
            )
        ).first()
    if row is None:
        raise RunnerTokenRefusedError("Unknown access token", "token_invalid")
    token, owner = row
    state = token_state(token.revoked_at, token.expires_at, utcnow())
    if state == "revoked":
        raise RunnerTokenRefusedError("This access token was revoked", "token_revoked")
    if state == "expired":
        raise RunnerTokenRefusedError("This access token expired", "token_expired")
    if owner.status != UserStatus.ACTIVE:
        raise RunnerTokenRefusedError("The owner of this access token is not active", "user_inactive")
    if token.scope != TokenScope.RUNNER:
        raise RunnerTokenRefusedError("This access token does not have the runner scope", "token_scope_not_runner", 403)
    return token, owner


async def disconnect_invalid_runner_tokens(session: AsyncSession) -> int:
    """Closes the runner sessions whose token expired, or was revoked without `revoke` (owner disabled).

    Expiry is not an event: the heartbeat monitor calls this on every tick (D3)."""
    live = manager.token_ids()
    if not live:
        return 0
    rows = await session.execute(
        select(PersonalAccessToken, User.status)
        .join(User, User.id == PersonalAccessToken.owner_id)
        .where(PersonalAccessToken.id.in_(live))
    )
    valid = {token.id for token, owner_status in rows if _is_active(token) and owner_status == UserStatus.ACTIVE}
    closed = 0
    for token_id in live - valid:
        closed += await manager.disconnect_token(token_id)
    return closed


async def touch_last_used(session: AsyncSession, token: PersonalAccessToken) -> None:
    now = utcnow()
    if token.last_used_at is None or now - as_utc(token.last_used_at) >= LAST_USED_INTERVAL:
        token.last_used_at = now
        await session.commit()
