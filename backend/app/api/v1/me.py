from fastapi import APIRouter

from app.core.current_user import CurrentUserDep
from app.core.permissions import is_admin, permissions_for
from app.schemas.me import MeRead

router = APIRouter(tags=["me"])


@router.get("/me", response_model=MeRead)
async def read_me(user: CurrentUserDep) -> MeRead:
    """The current user and the permissions the UI uses to show restricted actions."""
    return MeRead(
        username=user.username,
        is_admin=is_admin(user),
        permissions=sorted(p.value for p in permissions_for(user)),
        auth_method=user.auth_method,
        token_scope=user.token_scope,
    )
