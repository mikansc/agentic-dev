"""Set-Cookie values of the session and of the GitHub login flow (contracts/auth-api.md).

Built here so the login routes and AuthMiddleware (which renews the session cookie) emit the same
attributes. `Secure` follows AGENTIC_PUBLIC_URL: browsers drop Secure cookies on http://localhost.
"""

from http.cookies import SimpleCookie

from app.services.sessions import SESSION_COOKIE, SESSION_TTL

OAUTH_COOKIE = "agd_oauth"
OAUTH_COOKIE_PATH = "/api/v1/auth/github"
OAUTH_TTL_SECONDS = 600


def _cookie(name: str, value: str, *, max_age: int, path: str, secure: bool) -> str:
    jar: SimpleCookie = SimpleCookie()
    jar[name] = value
    morsel = jar[name]
    morsel["max-age"] = max_age
    morsel["path"] = path
    morsel["httponly"] = True
    morsel["samesite"] = "Lax"
    if secure:
        morsel["secure"] = True
    return morsel.OutputString()


def session_cookie(value: str, secure: bool) -> str:
    return _cookie(SESSION_COOKIE, value, max_age=int(SESSION_TTL.total_seconds()), path="/", secure=secure)


def clear_session_cookie(secure: bool) -> str:
    return _cookie(SESSION_COOKIE, "", max_age=0, path="/", secure=secure)


def oauth_cookie(value: str, secure: bool) -> str:
    return _cookie(OAUTH_COOKIE, value, max_age=OAUTH_TTL_SECONDS, path=OAUTH_COOKIE_PATH, secure=secure)


def clear_oauth_cookie(secure: bool) -> str:
    return _cookie(OAUTH_COOKIE, "", max_age=0, path=OAUTH_COOKIE_PATH, secure=secure)
