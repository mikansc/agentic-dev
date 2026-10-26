from pydantic import BaseModel

from app.core.current_user import AuthMethod, TokenScopeName


class MeRead(BaseModel):
    username: str
    # Display only; the frontend decides on `permissions`.
    is_admin: bool
    permissions: list[str]
    auth_method: AuthMethod
    token_scope: TokenScopeName | None = None
