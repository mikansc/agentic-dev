"""Who is making the request.

The login from HTTP basic auth (stored by BasicAuthMiddleware), or the configured local
user name when basic auth is off. Kept as its own type so RBAC can attach roles later.
"""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request

from app.core.config import get_settings


@dataclass(frozen=True)
class CurrentUser:
    username: str


def current_user(request: Request) -> CurrentUser:
    username = getattr(request.state, "username", None)
    return CurrentUser(username=username or get_settings().local_username)


CurrentUserDep = Annotated[CurrentUser, Depends(current_user)]
