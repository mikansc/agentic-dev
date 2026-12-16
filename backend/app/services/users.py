"""User management: pre-registration by email, roles, deactivation, root bootstrap (contracts/users-api.md).

Every change is recorded in the audit trail in the same commit. Users are never deleted (FR-022).
"""

import logging
import uuid
from collections.abc import Callable, Iterable

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.current_user import CurrentUser
from app.models import AuditEvent, AuditEventType, User, UserRole, UserStatus
from app.schemas.audit import AuditEventRead
from app.schemas.user import UserCreate, UserRead, UserRef, UserUpdate
from app.services import audit, github_auth, github_pat, personal_tokens, sessions
from app.services.errors import (
    ConflictError,
    EmailLockedError,
    NotFoundError,
    RootProtectedError,
    SelfDeactivationError,
)

logger = logging.getLogger(__name__)


async def _refs(session: AsyncSession, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, UserRef]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = await session.scalars(select(User).where(User.id.in_(wanted)))
    return {row.id: UserRef.model_validate(row) for row in rows}


async def to_reads(session: AsyncSession, users: list[User]) -> list[UserRead]:
    refs = await _refs(session, (u.invited_by_id for u in users))
    return [
        UserRead.model_validate(u).model_copy(update={"invited_by": refs.get(u.invited_by_id) if u.invited_by_id else None})
        for u in users
    ]


async def get_user(session: AsyncSession, user_id: uuid.UUID) -> User:
    user = await session.get(User, user_id)
    if user is None:
        raise NotFoundError("User not found")
    return user


async def list_users(session: AsyncSession, *, limit: int, offset: int) -> list[UserRead]:
    rows = await session.scalars(
        select(User).order_by(User.created_at.desc(), User.id.desc()).offset(offset).limit(limit)
    )
    return await to_reads(session, list(rows))


async def _email_taken(session: AsyncSession, email: str, except_id: uuid.UUID | None = None) -> bool:
    query = select(User.id).where(User.email == email)
    if except_id is not None:
        query = query.where(User.id != except_id)
    return await session.scalar(query) is not None


def _duplicate() -> ConflictError:
    return ConflictError("A user with this email already exists", field="email")


async def create_user(session: AsyncSession, data: UserCreate, actor: CurrentUser) -> User:
    if await _email_taken(session, data.email):
        raise _duplicate()
    user = User(email=data.email, role=UserRole(data.role), status=UserStatus.PENDING, invited_by_id=actor.id)
    session.add(user)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise _duplicate() from None
    audit.record(session, AuditEventType.USER_CREATED, actor_id=actor.id, target_id=user.id, details={"role": data.role})
    await session.commit()
    return user


async def update_user(session: AsyncSession, user: User, data: UserUpdate, actor: CurrentUser) -> User:
    fields = data.model_fields_set
    if "email" in fields and data.email is not None and data.email != user.email:
        if user.status != UserStatus.PENDING:
            raise EmailLockedError("The email can only change before the first sign-in")
        if await _email_taken(session, data.email, except_id=user.id):
            raise _duplicate()
        audit.record(
            session,
            AuditEventType.EMAIL_CHANGED,
            actor_id=actor.id,
            target_id=user.id,
            details={"from": user.email, "to": data.email},
        )
        user.email = data.email
    if "role" in fields and data.role is not None and data.role != user.role.value:
        if user.is_root:
            raise RootProtectedError("The root administrator's role cannot change")
        audit.record(
            session,
            AuditEventType.ROLE_CHANGED,
            actor_id=actor.id,
            target_id=user.id,
            details={"from": user.role.value, "to": data.role},
        )
        user.role = UserRole(data.role)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise _duplicate() from None
    return user


async def deactivate(session: AsyncSession, user: User, actor: CurrentUser) -> User:
    """Signs the user out everywhere, revokes their tokens and forgets their GitHub credentials (FR-021)."""
    if user.is_root:
        raise RootProtectedError("The root administrator cannot be disabled")
    if user.id == actor.id:
        raise SelfDeactivationError("You cannot disable yourself")
    if user.status == UserStatus.DISABLED:
        return user
    user.status = UserStatus.DISABLED
    await sessions.delete_all_for(session, user.id)
    await personal_tokens.revoke_all_for(session, user.id)
    await github_auth.delete(session, user.id)
    await github_pat.delete_for(session, user.id)
    audit.record(session, AuditEventType.USER_DISABLED, actor_id=actor.id, target_id=user.id)
    await session.commit()
    return user


async def reactivate(session: AsyncSession, user: User, actor: CurrentUser) -> User:
    """Back to active, or to pending when they never signed in. Revoked tokens stay revoked."""
    if user.status != UserStatus.DISABLED:
        return user
    user.status = UserStatus.ACTIVE if user.github_id is not None else UserStatus.PENDING
    audit.record(session, AuditEventType.USER_REACTIVATED, actor_id=actor.id, target_id=user.id)
    await session.commit()
    return user


async def list_audit(
    session: AsyncSession, *, limit: int, offset: int, user_id: uuid.UUID | None
) -> tuple[list[AuditEventRead], int | None]:
    rows, next_offset = await audit.list_events(session, limit=limit, offset=offset, user_id=user_id)
    refs = await _refs(session, [i for row in rows for i in (row.actor_id, row.target_id)])

    def read(row: AuditEvent) -> AuditEventRead:
        return AuditEventRead(
            id=row.id,
            created_at=row.created_at,
            type=row.type,
            actor=refs.get(row.actor_id) if row.actor_id else None,
            target=refs.get(row.target_id) if row.target_id else None,
            github_login=row.github_login,
            reason=row.reason,
            details=row.details or {},
        )

    return [read(row) for row in rows], next_offset


async def ensure_root_admin(session_factory: Callable[[], AsyncSession]) -> bool:
    """Creates the root administrator from AGENTIC_ROOT_ADMIN_EMAIL when there is no admin (FR-005).

    Idempotent; once any admin exists the setting is ignored. True when the root was created.
    """
    email = get_settings().root_admin_email
    async with session_factory() as session:
        admins = await session.scalar(select(func.count()).select_from(User).where(User.role == UserRole.ADMIN))
        if admins:
            return False
        root = User(email=email, role=UserRole.ADMIN, status=UserStatus.PENDING, is_root=True)
        session.add(root)
        try:
            await session.flush()
        except IntegrityError:
            # Another process created it first (or the email belongs to a member): leave it alone.
            await session.rollback()
            return False
        audit.record(session, AuditEventType.ROOT_CREATED, target_id=root.id, details={"email": email})
        await session.commit()
    logger.info("Created the root administrator %s; they can now sign in with GitHub", email)
    return True
