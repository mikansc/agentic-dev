"""Named permissions and the single rule that grants them.

Routes and the frontend only ask "does the current user have permission X?", never "is the
user an admin?". When RBAC arrives it replaces `permissions_for` alone.
"""

from collections.abc import Callable
from enum import StrEnum

from app.core.current_user import CurrentUser, CurrentUserDep
from app.models import UserRole
from app.services.errors import PermissionDeniedError


class Permission(StrEnum):
    DELIVERY_DELETE = "delivery.delete"
    SETTINGS_MANAGE = "settings.manage"
    USERS_MANAGE = "users.manage"


def is_admin(user: CurrentUser) -> bool:
    return user.role == UserRole.ADMIN


def permissions_for(user: CurrentUser) -> frozenset[Permission]:
    """Single grant rule; RBAC replaces only this function. Admins get every permission."""
    return frozenset(Permission) if is_admin(user) else frozenset()


def require(permission: Permission) -> Callable[[CurrentUser], None]:
    """FastAPI dependency that refuses the request (403 forbidden) without `permission`."""

    def check(user: CurrentUserDep) -> None:
        if permission not in permissions_for(user):
            raise PermissionDeniedError("Permission required", permission=permission.value)

    return check
