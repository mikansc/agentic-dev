import uuid

from fastapi import APIRouter, status

from app.api.deps import SessionDep
from app.core.current_user import CurrentUserDep
from app.schemas.personal_token import PersonalTokenCreate, PersonalTokenIssued, PersonalTokenRead
from app.services import personal_tokens as service

router = APIRouter(prefix="/tokens", tags=["tokens"])


@router.get("", response_model=list[PersonalTokenRead])
async def list_tokens(user: CurrentUserDep, session: SessionDep) -> list[PersonalTokenRead]:
    """The current user's personal access tokens (every state), newest first."""
    return await service.list_for(session, user.username)


@router.post("", response_model=PersonalTokenIssued, status_code=status.HTTP_201_CREATED)
async def create_token(data: PersonalTokenCreate, user: CurrentUserDep, session: SessionDep) -> PersonalTokenIssued:
    """Issues a token; its value is in this response only."""
    return await service.issue(session, user.username, data)


@router.delete("/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_token(token_id: uuid.UUID, user: CurrentUserDep, session: SessionDep) -> None:
    """Revokes a token of the current user; it stops working on the next request."""
    await service.revoke(session, user.username, token_id)
