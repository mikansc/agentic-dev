"""Sign in with GitHub: start the authorization flow and complete it into a session (research R1, R3, R5).

Who may sign in is decided here: a user already linked to the GitHub account, or exactly one pending
user whose email is among the account's *verified* emails. Nobody is created on login (FR-013). Every
refusal is recorded in the audit trail with the GitHub login that tried (FR-024a).
"""

import json
import secrets
from dataclasses import dataclass

from cryptography.fernet import InvalidToken
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import crypto
from app.core.cookies import OAUTH_TTL_SECONDS
from app.core.security import generate_pkce_pair
from app.models import AuditEventType, User, UserStatus
from app.models.mixins import utcnow
from app.services import audit, github_auth, sessions
from app.services.errors import GitHubUnavailableError
from app.services.github_client import (
    GitHubAuthError,
    GitHubEmail,
    GitHubTokenRevokedError,
    GitHubTokens,
    GitHubUser,
    authorize_url,
    get_github_client,
)


class LoginRefused(Exception):
    """The login cannot go on; `reason` is the code shown on /login?error= (contracts/ui.md)."""

    def __init__(self, reason: str, github_login: str | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.github_login = github_login


@dataclass(frozen=True)
class LoginResult:
    session_cookie: str
    next_path: str


def sanitize_next(value: str | None) -> str:
    """Only paths of this app: no scheme, host or protocol-relative `//` (no open redirect)."""
    if not value or not value.startswith("/") or value.startswith("//") or "\\" in value:
        return "/"
    return value


def start(next_path: str | None) -> tuple[str, str]:
    """(GitHub authorization URL, encrypted value of the flow cookie)."""
    state = secrets.token_urlsafe(32)
    verifier, challenge = generate_pkce_pair()
    cookie = crypto.encrypt(json.dumps({"state": state, "verifier": verifier, "next": sanitize_next(next_path)}))
    return authorize_url(state, challenge), cookie


def _read_flow(cookie: str | None, state: str | None) -> tuple[str, str]:
    """(code_verifier, next path) of the flow this browser started, or LoginRefused("state_invalid")."""
    if not cookie or not state:
        raise LoginRefused("state_invalid")
    try:
        flow = json.loads(crypto.decrypt(cookie, ttl=OAUTH_TTL_SECONDS))
    except (InvalidToken, ValueError):
        raise LoginRefused("state_invalid") from None
    if not secrets.compare_digest(str(flow.get("state", "")), state):
        raise LoginRefused("state_invalid")
    return str(flow["verifier"]), sanitize_next(flow.get("next"))


async def _match(session: AsyncSession, account: GitHubUser, emails: list[GitHubEmail]) -> tuple[User, bool]:
    """(user, linked now) for this GitHub account, or LoginRefused (research R5)."""
    linked = await session.scalar(select(User).where(User.github_id == account.id))
    if linked is not None:
        if linked.status == UserStatus.DISABLED:
            raise LoginRefused("user_disabled", account.login)
        return linked, False
    verified = {e.email.strip().lower() for e in emails if e.verified}
    if not verified:
        raise LoginRefused("email_not_authorized", account.login)
    candidates = list(await session.scalars(select(User).where(User.email.in_(verified))))
    if not candidates:
        raise LoginRefused("email_not_authorized", account.login)
    if any(user.github_id is not None for user in candidates):
        raise LoginRefused("github_account_mismatch", account.login)
    if any(user.status == UserStatus.DISABLED for user in candidates):
        raise LoginRefused("user_disabled", account.login)
    if len(candidates) > 1:
        raise LoginRefused("multiple_matches", account.login)
    return candidates[0], True


async def _github_identity(code: str, verifier: str) -> tuple[GitHubUser, list[GitHubEmail], GitHubTokens]:
    client = get_github_client()
    try:
        tokens = await client.exchange_code(code, verifier)
        account = await client.get_user(tokens.access_token)
        emails = await client.get_emails(tokens.access_token)
    except (GitHubAuthError, GitHubUnavailableError, GitHubTokenRevokedError):
        raise LoginRefused("github_error") from None
    return account, emails, tokens


async def complete(
    session: AsyncSession, *, code: str | None, state: str | None, cookie: str | None, user_agent: str | None
) -> LoginResult:
    """Finishes the flow started by `start`; on refusal records it and raises LoginRefused."""
    try:
        verifier, next_path = _read_flow(cookie, state)
        if not code:
            raise LoginRefused("state_invalid")
        account, emails, tokens = await _github_identity(code, verifier)
        user, linked_now = await _match(session, account, emails)
        user.github_id = account.id
        user.github_login = account.login
        user.name = account.name
        user.avatar_url = account.avatar_url
        user.status = UserStatus.ACTIVE
        user.last_login_at = utcnow()
        try:
            await session.flush()
        except IntegrityError:
            # Two pending users of the same account signing in at once: the unique github_id lets one win.
            await session.rollback()
            raise LoginRefused("github_account_mismatch", account.login) from None
    except LoginRefused as refused:
        audit.record(
            session, AuditEventType.LOGIN_REFUSED, github_login=refused.github_login, reason=refused.reason
        )
        await session.commit()
        raise
    await github_auth.save(session, user.id, tokens)
    cookie_value = await sessions.create(session, user.id, user_agent)
    if linked_now:
        audit.record(session, AuditEventType.ACCOUNT_LINKED, actor_id=user.id, target_id=user.id, github_login=account.login)
    audit.record(session, AuditEventType.LOGIN, actor_id=user.id, target_id=user.id, github_login=account.login)
    await session.commit()
    return LoginResult(session_cookie=cookie_value, next_path=next_path)


async def logout(session: AsyncSession, cookie: str | None) -> None:
    """Ends the session behind `cookie`, if any (idempotent)."""
    if not cookie:
        return
    user_id = await sessions.delete_by_cookie(session, cookie)
    if user_id is not None:
        audit.record(session, AuditEventType.LOGOUT, actor_id=user_id, target_id=user_id)
    await session.commit()
