"""Who is making the request.

The login from HTTP basic auth or the owner of a personal access token (both stored by
AuthMiddleware), or the configured local user name otherwise. Kept as its own type so RBAC can attach roles later.
"""

from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import Depends, Request

from app.core.config import get_settings


AuthMethod = Literal["basic", "local", "token"]
TokenScopeName = Literal["read", "write"]


@dataclass(frozen=True)
class CurrentUser:
    username: str
    # How the request authenticated. Display only; permissions depend on `username` alone.
    auth_method: AuthMethod = "basic"
    # Set when auth_method is "token".
    token_scope: TokenScopeName | None = None


def current_user(request: Request) -> CurrentUser:
    username = getattr(request.state, "username", None)
    return CurrentUser(
        username=username or get_settings().local_username,
        auth_method=getattr(request.state, "auth_method", None) or ("basic" if username else "local"),
        token_scope=getattr(request.state, "token_scope", None),
    )


CurrentUserDep = Annotated[CurrentUser, Depends(current_user)]
