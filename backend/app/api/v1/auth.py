"""Sign in with GitHub and sign out (contracts/auth-api.md). Open routes: AuthMiddleware lets /auth/* through."""

from fastapi import APIRouter, Request, Response, status
from fastapi.responses import RedirectResponse

from app.api.deps import SessionDep
from app.core.config import get_settings
from app.core.cookies import OAUTH_COOKIE, clear_oauth_cookie, clear_session_cookie, oauth_cookie, session_cookie
from app.services import auth_login
from app.services.errors import PermissionDeniedError
from app.services.sessions import SESSION_COOKIE

router = APIRouter(prefix="/auth", tags=["auth"])


def _redirect(location: str, *cookies: str) -> RedirectResponse:
    response = RedirectResponse(location, status_code=status.HTTP_302_FOUND)
    for cookie in cookies:
        response.headers.append("set-cookie", cookie)
    return response


@router.get("/github/login")
async def github_login(next: str | None = None) -> RedirectResponse:
    """Sends the browser to GitHub; the flow's state and PKCE verifier ride in a short-lived cookie."""
    url, flow = auth_login.start(next)
    return _redirect(url, oauth_cookie(flow, get_settings().cookie_secure))


@router.get("/github/callback")
async def github_callback(
    request: Request,
    session: SessionDep,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    secure = get_settings().cookie_secure
    if error == "access_denied":
        return _redirect("/login?error=cancelled", clear_oauth_cookie(secure))
    if error:
        return _redirect("/login?error=github_error", clear_oauth_cookie(secure))
    try:
        result = await auth_login.complete(
            session,
            code=code,
            state=state,
            cookie=request.cookies.get(OAUTH_COOKIE),
            user_agent=request.headers.get("user-agent"),
        )
    except auth_login.LoginRefused as refused:
        return _redirect(f"/login?error={refused.reason}", clear_oauth_cookie(secure))
    return _redirect(result.next_path, clear_oauth_cookie(secure), session_cookie(result.session_cookie, secure))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request, session: SessionDep) -> Response:
    settings = get_settings()
    origin = (request.headers.get("origin") or "").rstrip("/")
    if origin not in settings.allowed_origins:
        # Same rule as other writes made with the cookie (FR-017): no forced sign-out from other sites.
        raise PermissionDeniedError("Request origin not allowed")
    await auth_login.logout(session, request.cookies.get(SESSION_COOKIE))
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.headers.append("set-cookie", clear_session_cookie(settings.cookie_secure))
    return response
