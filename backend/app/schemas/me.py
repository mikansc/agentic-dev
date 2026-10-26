import uuid

from pydantic import BaseModel

from app.core.current_user import AuthMethod, TokenScopeName
from app.models import UserRole


class MeRead(BaseModel):
    id: uuid.UUID
    # Same as github_login; kept for clients written before user accounts (frontend preferences, MCP).
    username: str
    github_login: str
    name: str | None
    email: str
    avatar_url: str | None
    role: UserRole
    is_root: bool
    # Display only; the frontend decides on `permissions`.
    is_admin: bool
    permissions: list[str]
    auth_method: AuthMethod
    token_scope: TokenScopeName | None = None
