from fastapi import APIRouter, Response, status

from app.api.deps import SessionDep
from app.core.current_user import CurrentUserDep
from app.schemas.github_pat import GitHubPatRead, GitHubPatWrite
from app.services import github_pat as service

# Session only: AuthMiddleware refuses a Bearer token on this path, like /api/v1/tokens (D2).
router = APIRouter(prefix="/me/github-pat", tags=["github-pat"])


@router.get("", response_model=GitHubPatRead)
async def read_github_pat(user: CurrentUserDep, session: SessionDep) -> GitHubPatRead:
    """The stored token's type, GitHub login, scopes and update time; never its value."""
    return await service.read(session, user.id)


@router.put("", response_model=GitHubPatRead)
async def save_github_pat(data: GitHubPatWrite, user: CurrentUserDep, session: SessionDep) -> GitHubPatRead:
    """Validates and stores (or replaces) the token, encrypted; the value is never returned."""
    return await service.save(session, user.id, data.token)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def delete_github_pat(user: CurrentUserDep, session: SessionDep) -> Response:
    """Removes the token; idempotent, so a second call is still 204."""
    await service.delete(session, user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
