"""User management and the audit trail; admins only (contracts/users-api.md)."""

import uuid

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import SessionDep
from app.core.current_user import CurrentUserDep
from app.core.permissions import Permission, require
from app.schemas.audit import AuditEventPage
from app.schemas.user import UserCreate, UserRead, UserUpdate
from app.services import users as service

router = APIRouter(tags=["users"], dependencies=[Depends(require(Permission.USERS_MANAGE))])


async def _read(session: SessionDep, user_id: uuid.UUID) -> UserRead:
    return (await service.to_reads(session, [await service.get_user(session, user_id)]))[0]


@router.get("/users", response_model=list[UserRead])
async def list_users(
    session: SessionDep, limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)
) -> list[UserRead]:
    return await service.list_users(session, limit=limit, offset=offset)


@router.post("/users", response_model=UserRead, status_code=status.HTTP_201_CREATED)
async def create_user(data: UserCreate, user: CurrentUserDep, session: SessionDep) -> UserRead:
    created = await service.create_user(session, data, user)
    return await _read(session, created.id)


@router.patch("/users/{user_id}", response_model=UserRead)
async def update_user(user_id: uuid.UUID, data: UserUpdate, user: CurrentUserDep, session: SessionDep) -> UserRead:
    await service.update_user(session, await service.get_user(session, user_id), data, user)
    return await _read(session, user_id)


@router.post("/users/{user_id}/deactivate", response_model=UserRead)
async def deactivate_user(user_id: uuid.UUID, user: CurrentUserDep, session: SessionDep) -> UserRead:
    await service.deactivate(session, await service.get_user(session, user_id), user)
    return await _read(session, user_id)


@router.post("/users/{user_id}/reactivate", response_model=UserRead)
async def reactivate_user(user_id: uuid.UUID, user: CurrentUserDep, session: SessionDep) -> UserRead:
    await service.reactivate(session, await service.get_user(session, user_id), user)
    return await _read(session, user_id)


@router.get("/audit-events", response_model=AuditEventPage)
async def list_audit_events(
    session: SessionDep,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user_id: uuid.UUID | None = None,
) -> AuditEventPage:
    items, next_offset = await service.list_audit(session, limit=limit, offset=offset, user_id=user_id)
    return AuditEventPage(items=items, next_offset=next_offset)
