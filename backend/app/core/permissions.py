"""Named permissions and the single rule that grants them.

Routes and the frontend only ask "does the current user have permission X?", never "is the
user an admin?". When RBAC arrives it replaces `permissions_for` alone.
"""

from collections.abc import Callable
from enum import StrEnum

from app.core.config import get_settings
from app.core.current_user import CurrentUser, CurrentUserDep
from app.services.errors import PermissionDeniedError


class Permission(StrEnum):
    DELIVERY_DELETE = "delivery.delete"
    DELIVERY_UNARCHIVE = "delivery.unarchive"


def is_admin(user: CurrentUser) -> bool:
    return user.username in get_settings().admin_users


def permissions_for(user: CurrentUser) -> frozenset[Permission]:
    """Single grant rule; RBAC replaces only this function. Admins get every permission."""
    return frozenset(Permission) if is_admin(user) else frozenset()


def require(permission: Permission) -> Callable[[CurrentUser], None]:
    """FastAPI dependency that refuses the request (403 forbidden) without `permission`."""

    def check(user: CurrentUserDep) -> None:
        if permission not in permissions_for(user):
            raise PermissionDeniedError("Permission required", permission=permission.value)

    return check
