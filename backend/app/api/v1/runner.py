from fastapi import APIRouter, Request

from app.api.deps import SessionDep
from app.schemas.runner import RunnerWhoami
from app.services import personal_tokens

router = APIRouter(prefix="/runner", tags=["runner"])


@router.get("/whoami", response_model=RunnerWhoami)
async def whoami(request: Request, session: SessionDep) -> RunnerWhoami:
    """The owner of the runner token in `Authorization: Bearer`; only a `runner` token is accepted (D3, D8).

    Exempt from AuthMiddleware (like /ws/runners), so a refusal can tell why: invalid, revoked, expired,
    owner not active or another scope."""
    scheme, _, credentials = request.headers.get("authorization", "").partition(" ")
    raw = credentials.strip() if scheme.lower() == "bearer" else ""
    token, owner = await personal_tokens.runner_identity(session, raw)
    await personal_tokens.touch_last_used(session, token)
    return RunnerWhoami(
        user_id=owner.id,
        github_login=owner.github_login or owner.email,
        name=owner.name,
        token_name=token.name,
        token_prefix=token.token_prefix,
        scope="runner",
        expires_at=token.expires_at,
    )
