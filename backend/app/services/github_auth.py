"""A user's stored GitHub authorization: encrypted tokens with automatic refresh (research R6).

A failed refresh, or a 401 from GitHub, deletes the authorization: the user must sign in with GitHub
again to list or check repositories. Their session in the app is never touched (FR-026, SC-008).
"""

import asyncio
import uuid
from collections import defaultdict
from collections.abc import Awaitable, Callable
from datetime import timedelta

from sqlalchemy import delete as sql_delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import crypto
from app.models import GitHubAuthorization
from app.models.mixins import utcnow
from app.schemas.personal_token import as_utc
from app.services.errors import GitHubAuthorizationRequiredError
from app.services.github_client import GitHubAuthError, GitHubTokenRevokedError, GitHubTokens, get_github_client

# Refreshed ahead of time, so a call never starts with a token about to expire.
REFRESH_MARGIN = timedelta(minutes=5)
# Concurrent requests of one user refresh once (single worker, research R6).
_locks: defaultdict[uuid.UUID, asyncio.Lock] = defaultdict(asyncio.Lock)


async def save(session: AsyncSession, user_id: uuid.UUID, tokens: GitHubTokens) -> None:
    """Stores (or replaces) the user's tokens; left to the caller's commit."""
    row = await session.get(GitHubAuthorization, user_id)
    if row is None:
        row = GitHubAuthorization(user_id=user_id)
        session.add(row)
    row.access_token_enc = crypto.encrypt(tokens.access_token)
    row.access_expires_at = tokens.access_expires_at
    row.refresh_token_enc = crypto.encrypt(tokens.refresh_token)
    row.refresh_expires_at = tokens.refresh_expires_at
    row.updated_at = utcnow()


async def delete(session: AsyncSession, user_id: uuid.UUID) -> None:
    await session.execute(sql_delete(GitHubAuthorization).where(GitHubAuthorization.user_id == user_id))


async def has_authorization(session: AsyncSession, user_id: uuid.UUID) -> bool:
    """Whether the user has a stored GitHub authorization; serialized under `_locks[user_id]`."""
    async with _locks[user_id]:
        return await session.get(GitHubAuthorization, user_id) is not None


async def _forget_locked(session: AsyncSession, user_id: uuid.UUID) -> GitHubAuthorizationRequiredError:
    await delete(session, user_id)
    await session.commit()
    return GitHubAuthorizationRequiredError("Sign in with GitHub again to access repositories")


async def _forget(session: AsyncSession, user_id: uuid.UUID) -> GitHubAuthorizationRequiredError:
    async with _locks[user_id]:
        return await _forget_locked(session, user_id)


async def get_access_token(session: AsyncSession, user_id: uuid.UUID) -> str:
    """A valid access token for the user, refreshing it when it is about to expire."""
    async with _locks[user_id]:
        # Read inside the lock: another request may have just refreshed (and rotated) the tokens.
        row = await session.get(GitHubAuthorization, user_id, populate_existing=True)
        if row is None:
            raise GitHubAuthorizationRequiredError("Sign in with GitHub again to access repositories")
        now = utcnow()
        if as_utc(row.access_expires_at) - REFRESH_MARGIN > now:
            return crypto.decrypt(row.access_token_enc)
        refresh_token = crypto.decrypt(row.refresh_token_enc)
        if not refresh_token or as_utc(row.refresh_expires_at) <= now:
            raise await _forget_locked(session, user_id)
        try:
            tokens = await get_github_client().refresh(refresh_token)
        except GitHubAuthError:
            raise await _forget_locked(session, user_id) from None
        await save(session, user_id, tokens)
        await session.commit()
        return tokens.access_token


async def call_as[T](session: AsyncSession, user_id: uuid.UUID, work: Callable[[str], Awaitable[T]]) -> T:
    """Runs `work` with the user's access token; a 401 from GitHub drops the authorization (App revoked)."""
    token = await get_access_token(session, user_id)
    try:
        return await work(token)
    except GitHubTokenRevokedError:
        raise await _forget(session, user_id) from None
