"""The user's personal GitHub token: validate, encrypt at rest and expose only metadata (D2).

The token is write-only. On PUT it is checked against `GET /user`, must belong to the signed-in user's
GitHub account, and a Classic token must carry the `repo` and `delete_repo` scopes: the first creates the
repository, the second lets a failed provisioning remove the orphan it left behind (issues #336, #338).
Anything else is refused without touching the stored value. Fine-grained tokens carry no scopes header, so
their permissions are only enforced by GitHub when the token is used; the UI asks for repository
Administration (Read and write), which covers both creating and deleting. The provisioning rollback is best
effort: when the scope is missing, the original error reports the leftover repository instead of hiding it.
"""

import uuid
from typing import Any

from sqlalchemy import delete as sql_delete
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import crypto
from app.models import User, UserGitHubPat
from app.models.mixins import utcnow
from app.schemas.github_pat import GitHubPatRead, GitHubPatType
from app.services.errors import GitHubPatInvalidError, NotFoundError
from app.services.github_client import GitHubTokenRevokedError, get_github_client

# `repo` creates the repository; `delete_repo` compensates a provisioning that failed after it existed (#338).
REQUIRED_CLASSIC_SCOPES = ("repo", "delete_repo")


def _scopes(raw: str | None) -> list[str]:
    return [scope.strip() for scope in (raw or "").split(",") if scope.strip()]


def _read(row: UserGitHubPat | None) -> GitHubPatRead:
    if row is None:
        return GitHubPatRead(configured=False)
    token_type: GitHubPatType = "classic" if row.token_type == "classic" else "fine-grained"
    return GitHubPatRead(
        configured=True,
        token_type=token_type,
        github_login=row.github_login,
        scopes=_scopes(row.scopes),
        updated_at=row.updated_at,
    )


async def read(session: AsyncSession, user_id: uuid.UUID) -> GitHubPatRead:
    """The stored token's metadata, or `configured: false`."""
    return _read(await session.get(UserGitHubPat, user_id))


async def get_access_token(session: AsyncSession, user_id: uuid.UUID) -> str | None:
    """The decrypted personal token for GitHub calls, or None when the user has not configured one."""
    row = await session.get(UserGitHubPat, user_id)
    return None if row is None else crypto.decrypt(row.token_enc)


async def save(session: AsyncSession, user_id: uuid.UUID, raw_token: str) -> GitHubPatRead:
    """Validates `raw_token` with GitHub, then stores it encrypted (replacing any previous one)."""
    user = await session.get(User, user_id)
    if user is None:
        raise NotFoundError("User not found")
    try:
        identity = await get_github_client().get_pat_identity(raw_token)
    except GitHubTokenRevokedError:
        raise GitHubPatInvalidError(
            "GitHub refused this token. Check that it exists, has not expired and was copied whole."
        ) from None
    if user.github_id is not None:
        if identity.user.id != user.github_id:
            raise GitHubPatInvalidError(
                "This token belongs to another GitHub account. Use a token from your own account."
            )
    elif not user.github_login:
        raise GitHubPatInvalidError(
            "Your account is not linked to a GitHub account yet. Sign in with GitHub before saving a personal token."
        )
    elif user.github_login.casefold() != identity.user.login.casefold():
        raise GitHubPatInvalidError(
            "This token belongs to another GitHub account. Use a token from your own account."
        )
    missing = [scope for scope in REQUIRED_CLASSIC_SCOPES if scope not in identity.scopes]
    if identity.token_type == "classic" and missing:
        raise GitHubPatInvalidError(
            "A Classic token needs the 'repo' and 'delete_repo' scopes. Create one with both scopes, or use "
            "a fine-grained token with repository administration permission."
        )
    now = utcnow()
    values: dict[str, Any] = {
        "user_id": user_id,
        "token_encrypted": crypto.encrypt(raw_token),
        "token_type": identity.token_type,
        "github_login": identity.user.login,
        "scopes": ",".join(identity.scopes) or None,
        "updated_at": now,
    }
    # Two concurrent PUTs for a user without a stored PAT must not race on the primary key: the upsert
    # updates the row the other request inserted instead of raising IntegrityError.
    insert = postgresql.insert if session.get_bind().dialect.name == "postgresql" else sqlite.insert
    await session.execute(
        insert(UserGitHubPat)
        .values(**values)
        .on_conflict_do_update(
            index_elements=["user_id"],
            set_={key: values[key] for key in ("token_encrypted", "token_type", "github_login", "scopes", "updated_at")},
        )
    )
    await session.commit()
    return GitHubPatRead(
        configured=True,
        token_type=identity.token_type,
        github_login=identity.user.login,
        scopes=list(identity.scopes),
        updated_at=now,
    )


async def delete_for(session: AsyncSession, user_id: uuid.UUID) -> None:
    """Forgets the user's token; left to the caller's commit (e.g. user deactivation)."""
    await session.execute(sql_delete(UserGitHubPat).where(UserGitHubPat.user_id == user_id))


async def delete(session: AsyncSession, user_id: uuid.UUID) -> None:
    """Idempotent removal through the API."""
    await delete_for(session, user_id)
    await session.commit()
