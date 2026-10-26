"""Browser sessions behind the `agd_session` cookie (research R2, contracts/auth-api.md)."""

import uuid
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import generate_session_token, hash_token
from app.models import User, UserSession, UserStatus
from app.models.mixins import utcnow
from app.schemas.personal_token import as_utc

SESSION_COOKIE = "agd_session"
SESSION_TTL = timedelta(days=14)
# last_seen_at (and with it expires_at) is written at most this often, so reads do not turn into writes.
TOUCH_INTERVAL = timedelta(seconds=60)


async def create(session: AsyncSession, user_id: uuid.UUID, user_agent: str | None) -> str:
    """Opens a session and returns the cookie value. Also drops the user's expired sessions."""
    now = utcnow()
    await session.execute(delete(UserSession).where(UserSession.user_id == user_id, UserSession.expires_at <= now))
    plaintext, digest = generate_session_token()
    session.add(
        UserSession(
            user_id=user_id,
            token_hash=digest,
            created_at=now,
            last_seen_at=now,
            expires_at=now + SESSION_TTL,
            user_agent=(user_agent or "")[:300] or None,
        )
    )
    return plaintext


async def authenticate(session: AsyncSession, raw: str) -> tuple[UserSession, User] | None:
    """The session with this cookie value and its user, only while unexpired and the user is active."""
    row = (
        await session.execute(
            select(UserSession, User)
            .join(User, User.id == UserSession.user_id)
            .where(UserSession.token_hash == hash_token(raw))
        )
    ).first()
    if row is None:
        return None
    user_session, user = row
    if as_utc(user_session.expires_at) <= utcnow() or user.status != UserStatus.ACTIVE:
        return None
    return user_session, user


async def touch(session: AsyncSession, user_session: UserSession) -> bool:
    """Slides the expiry (FR-015). True when it was written, so the cookie's Max-Age is renewed too."""
    now = utcnow()
    if now - as_utc(user_session.last_seen_at) < TOUCH_INTERVAL:
        return False
    user_session.last_seen_at = now
    user_session.expires_at = now + SESSION_TTL
    await session.commit()
    return True


async def delete_by_cookie(session: AsyncSession, raw: str) -> uuid.UUID | None:
    """Ends the session with this cookie value; returns its user, or None when there was none."""
    user_session = await session.scalar(select(UserSession).where(UserSession.token_hash == hash_token(raw)))
    if user_session is None:
        return None
    await session.delete(user_session)
    return user_session.user_id


async def delete_all_for(session: AsyncSession, user_id: uuid.UUID) -> None:
    await session.execute(delete(UserSession).where(UserSession.user_id == user_id))
