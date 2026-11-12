"""Who is making the request: the user behind the session cookie or the personal access token.

Stored on request.state by AuthMiddleware (ADR-0009). Requests that reach a route without one were let
through on purpose (the login routes); asking for the user there is a 401.
"""

import uuid
from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import Depends, Request

from app.models import User, UserRole
from app.services.errors import UnauthenticatedError

AuthMethod = Literal["session", "token"]
TokenScopeName = Literal["read", "write", "runner"]


@dataclass(frozen=True)
class CurrentUser:
    id: uuid.UUID
    github_login: str
    email: str
    role: UserRole
    is_root: bool = False
    name: str | None = None
    avatar_url: str | None = None
    # How the request authenticated. Display only; permissions depend on `role` alone.
    auth_method: AuthMethod = "session"
    # Set when auth_method is "token".
    token_scope: TokenScopeName | None = None

    @property
    def username(self) -> str:
        """The GitHub login, kept under its old name for authorship labels and per-user UI preferences."""
        return self.github_login

    @classmethod
    def from_user(
        cls, user: User, *, auth_method: AuthMethod, token_scope: TokenScopeName | None = None
    ) -> "CurrentUser":
        return cls(
            id=user.id,
            # Only active users authenticate, and activation happens on the GitHub login that sets it.
            github_login=user.github_login or user.email,
            email=user.email,
            role=user.role,
            is_root=user.is_root,
            name=user.name,
            avatar_url=user.avatar_url,
            auth_method=auth_method,
            token_scope=token_scope,
        )


def current_user(request: Request) -> CurrentUser:
    user = getattr(request.state, "user", None)
    if not isinstance(user, CurrentUser):
        raise UnauthenticatedError("Authentication required")
    return user


CurrentUserDep = Annotated[CurrentUser, Depends(current_user)]
