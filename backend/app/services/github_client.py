"""GitHub API calls made on behalf of a user (GitHub App user-to-server tokens, research R1 and R7).

Nothing here logs or returns a token: callers pass them in and get typed results back. Network
failures, 5xx and rate limits become GitHubUnavailableError, and a rate limit also says so in `reason` and
`retry_after`; a 401 means the user's authorization is gone (App revoked or token invalid) and becomes
GitHubTokenRevokedError. A search GitHub refuses (422) becomes ValidationFailed.
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal
from urllib.parse import urlencode

import httpx

from app.core.config import get_settings
from app.models.mixins import utcnow
from app.services.errors import GitHubIssuesPermissionError, GitHubUnavailableError, ValidationFailed

OAUTH_BASE = "https://github.com/login/oauth"
API_BASE = "https://api.github.com"
TIMEOUT = httpx.Timeout(10.0)
API_HEADERS = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
PAGE_SIZE = 100
ISSUES_PAGE_SIZE = 30
SearchOrder = Literal["asc", "desc"]
# Tokens of an App without "Expire user authorization tokens" never expire and come without a refresh token.
NON_EXPIRING = timedelta(days=3650)


class GitHubAuthError(Exception):
    """GitHub refused a code or refresh token (`error` in the response body)."""

    def __init__(self, error: str) -> None:
        super().__init__(error)
        self.error = error


class GitHubTokenRevokedError(Exception):
    """GitHub answered 401 to a user token."""


@dataclass(frozen=True)
class GitHubTokens:
    access_token: str
    access_expires_at: datetime
    refresh_token: str
    refresh_expires_at: datetime


@dataclass(frozen=True)
class GitHubUser:
    id: int
    login: str
    name: str | None
    avatar_url: str | None


@dataclass(frozen=True)
class GitHubPatIdentity:
    """Who a personal GitHub token belongs to, plus the metadata GitHub exposes about the token (D2)."""

    user: GitHubUser
    token_type: Literal["classic", "fine-grained"]
    scopes: tuple[str, ...]


@dataclass(frozen=True)
class GitHubEmail:
    email: str
    verified: bool
    primary: bool


@dataclass(frozen=True)
class GitHubInstallation:
    """An installation visible to the user, with the metadata the owners endpoint needs (D3)."""

    id: int
    login: str
    target_type: str
    avatar_url: str | None
    repository_selection: str | None
    permissions: dict[str, str] | None

    @property
    def can_create_repositories(self) -> bool | None:
        """Whether the App has the permissions needed to create a repository, or None when GitHub omits them."""
        if self.permissions is None:
            return None
        return self.permissions.get("administration") == "write" and self.permissions.get("contents") == "write"


@dataclass(frozen=True)
class GitHubRepo:
    full_name: str
    html_url: str
    default_branch: str
    private: bool
    owner: str


@dataclass(frozen=True)
class GitHubIssue:
    number: int
    title: str
    html_url: str
    labels: list[str]
    created_at: str
    comments: int
    body: str | None


@dataclass(frozen=True)
class GitHubIssueSearch:
    items: list[GitHubIssue]
    total_count: int
    incomplete_results: bool


def authorize_url(state: str, code_challenge: str) -> str:
    settings = get_settings()
    query = urlencode(
        {
            "client_id": settings.github_client_id,
            "redirect_uri": settings.github_redirect_uri,
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
    )
    base = f"{settings.public_url}/_mock/github/login/oauth" if settings.mock_github else OAUTH_BASE
    return f"{base}/authorize?{query}"


def install_url() -> str:
    return f"https://github.com/apps/{get_settings().github_app_slug}/installations/new"


def _installation(data: dict[str, Any]) -> GitHubInstallation:
    raw_account = data.get("account")
    account = raw_account if isinstance(raw_account, dict) else {}
    raw_permissions = data.get("permissions")
    permissions = (
        {str(name): str(level) for name, level in raw_permissions.items()}
        if isinstance(raw_permissions, dict)
        else None
    )
    avatar = data.get("avatar_url") or account.get("avatar_url")
    selection = data.get("repository_selection")
    return GitHubInstallation(
        id=int(data["id"]),
        login=str(account.get("login") or ""),
        target_type=str(data.get("target_type") or ""),
        avatar_url=str(avatar) if avatar is not None else None,
        repository_selection=str(selection) if selection is not None else None,
        permissions=permissions,
    )


def _repo(data: dict[str, Any]) -> GitHubRepo:
    return GitHubRepo(
        full_name=data["full_name"],
        html_url=data["html_url"],
        default_branch=data.get("default_branch") or "main",
        private=bool(data.get("private")),
        owner=data["owner"]["login"],
    )


def _issue(data: dict[str, Any]) -> GitHubIssue:
    return GitHubIssue(
        number=int(data["number"]),
        title=data["title"],
        html_url=data["html_url"],
        labels=[label["name"] for label in data.get("labels", [])],
        created_at=data["created_at"],
        comments=int(data.get("comments") or 0),
        body=data.get("body"),
    )


def _rate_limited(response: httpx.Response) -> bool:
    """429, or a 403 with the primary (`x-ratelimit-remaining: 0`) or the secondary (`retry-after`) limit's header."""
    if response.status_code == 429:
        return True
    headers = response.headers
    return response.status_code == 403 and (headers.get("x-ratelimit-remaining") == "0" or "retry-after" in headers)


def _retry_after(response: httpx.Response) -> int | None:
    """Seconds until GitHub takes requests again, when it says so."""
    wait = response.headers.get("retry-after", "")
    if wait.isdigit():
        return int(wait)
    reset = response.headers.get("x-ratelimit-reset", "")
    if reset.isdigit():
        return max(0, int(reset) - int(utcnow().timestamp()))
    return None


def _tokens(body: dict[str, Any]) -> GitHubTokens:
    if "error" in body or "access_token" not in body:
        raise GitHubAuthError(str(body.get("error", "invalid_response")))
    now = utcnow()
    expires_in = body.get("expires_in")
    refresh_in = body.get("refresh_token_expires_in")
    return GitHubTokens(
        access_token=body["access_token"],
        access_expires_at=now + (timedelta(seconds=int(expires_in)) if expires_in else NON_EXPIRING),
        refresh_token=body.get("refresh_token", ""),
        refresh_expires_at=now + (timedelta(seconds=int(refresh_in)) if refresh_in else timedelta(0)),
    )


class GitHubClient:
    @staticmethod
    def _http_target() -> tuple[httpx.AsyncClient, str, str]:
        if get_settings().mock_github:
            from app.services.mock_github import MOCK_API_BASE, MOCK_OAUTH_BASE, get_mock_github_app

            transport = httpx.ASGITransport(app=get_mock_github_app())
            return httpx.AsyncClient(timeout=TIMEOUT, transport=transport), MOCK_OAUTH_BASE, MOCK_API_BASE
        return httpx.AsyncClient(timeout=TIMEOUT), OAUTH_BASE, API_BASE

    async def _oauth(self, data: dict[str, str]) -> GitHubTokens:
        settings = get_settings()
        form = {"client_id": settings.github_client_id, "client_secret": settings.github_client_secret, **data}
        client, oauth_base, _ = self._http_target()
        try:
            async with client as http:
                response = await http.post(
                    f"{oauth_base}/access_token", data=form, headers={"Accept": "application/json"}
                )
        except httpx.HTTPError as exc:
            raise GitHubUnavailableError("GitHub is unavailable") from exc
        if response.status_code >= 500 or response.status_code == 429:
            raise GitHubUnavailableError("GitHub is unavailable")
        try:
            body = response.json()
        except ValueError as exc:
            raise GitHubUnavailableError("GitHub sent an unexpected response") from exc
        return _tokens(body)

    async def exchange_code(self, code: str, code_verifier: str) -> GitHubTokens:
        return await self._oauth(
            {"code": code, "code_verifier": code_verifier, "redirect_uri": get_settings().github_redirect_uri}
        )

    async def refresh(self, refresh_token: str) -> GitHubTokens:
        return await self._oauth({"grant_type": "refresh_token", "refresh_token": refresh_token})

    async def _get(self, token: str, path: str, params: dict[str, Any] | None = None) -> httpx.Response:
        client, _, api_base = self._http_target()
        try:
            async with client as http:
                response = await http.get(
                    f"{api_base}{path}", params=params, headers={**API_HEADERS, "Authorization": f"Bearer {token}"}
                )
        except httpx.HTTPError as exc:
            raise GitHubUnavailableError("GitHub is unavailable") from exc
        if response.status_code == 401:
            raise GitHubTokenRevokedError()
        if _rate_limited(response):
            raise GitHubUnavailableError(
                "GitHub is unavailable", reason="rate_limited", retry_after=_retry_after(response)
            )
        if response.status_code >= 500:
            raise GitHubUnavailableError("GitHub is unavailable")
        return response

    async def _get_json(self, token: str, path: str, params: dict[str, Any] | None = None) -> Any:
        response = await self._get(token, path, params)
        if response.status_code != 200:
            raise GitHubUnavailableError(f"GitHub answered {response.status_code}")
        return response.json()

    async def get_user(self, token: str) -> GitHubUser:
        data = await self._get_json(token, "/user")
        return GitHubUser(id=int(data["id"]), login=data["login"], name=data.get("name"), avatar_url=data.get("avatar_url"))

    async def get_pat_identity(self, token: str) -> GitHubPatIdentity:
        """Validates a personal token with GET /user and classifies it as Classic or Fine-grained.

        Fine-grained tokens do not send `X-OAuth-Scopes`; Classic ones do (possibly empty), and `ghp_`
        is the Classic prefix. A fine-grained token's permissions are only checked by GitHub on use.
        """
        response = await self._get(token, "/user")
        if response.status_code != 200:
            raise GitHubUnavailableError(f"GitHub answered {response.status_code}")
        data = response.json()
        scopes = tuple(scope.strip() for scope in response.headers.get("x-oauth-scopes", "").split(",") if scope.strip())
        classic = "x-oauth-scopes" in response.headers or token.startswith("ghp_")
        return GitHubPatIdentity(
            user=GitHubUser(
                id=int(data["id"]), login=data["login"], name=data.get("name"), avatar_url=data.get("avatar_url")
            ),
            token_type="classic" if classic else "fine-grained",
            scopes=scopes,
        )

    async def get_emails(self, token: str) -> list[GitHubEmail]:
        data = await self._get_json(token, "/user/emails", {"per_page": PAGE_SIZE})
        return [
            GitHubEmail(email=item["email"], verified=bool(item.get("verified")), primary=bool(item.get("primary")))
            for item in data
        ]

    async def _pages(self, token: str, path: str, key: str) -> AsyncIterator[dict[str, Any]]:
        page = 1
        while True:
            data = await self._get_json(token, path, {"per_page": PAGE_SIZE, "page": page})
            items: list[dict[str, Any]] = data.get(key, [])
            for item in items:
                yield item
            if len(items) < PAGE_SIZE:
                return
            page += 1

    async def list_installation_ids(self, token: str) -> list[int]:
        return [int(item["id"]) async for item in self._pages(token, "/user/installations", "installations")]

    async def list_installations(self, token: str) -> list[GitHubInstallation]:
        return [_installation(item) async for item in self._pages(token, "/user/installations", "installations")]

    async def list_installation_repos(self, token: str, installation_id: int, limit: int) -> list[GitHubRepo]:
        repos: list[GitHubRepo] = []
        async for item in self._pages(token, f"/user/installations/{installation_id}/repositories", "repositories"):
            repos.append(_repo(item))
            if len(repos) >= limit:
                break
        return repos

    async def get_repo(self, token: str, owner: str, repo: str) -> GitHubRepo | None:
        """The repository when the user can see it through the App; None when GitHub says it is not there."""
        response = await self._get(token, f"/repos/{owner}/{repo}")
        if response.status_code in (403, 404):
            return None
        if response.status_code != 200:
            raise GitHubUnavailableError(f"GitHub answered {response.status_code}")
        return _repo(response.json())

    async def list_labels(self, token: str, owner: str, repo: str, limit: int) -> list[str]:
        """Names of the repository's labels, at most `limit`. This endpoint answers a bare list, unlike `_pages`.

        It is also the probe for Issues: Read (D4): the search can come back empty instead of refusing.
        """
        names: list[str] = []
        page = 1
        while True:
            response = await self._get(token, f"/repos/{owner}/{repo}/labels", {"per_page": PAGE_SIZE, "page": page})
            if response.status_code == 403:
                raise GitHubIssuesPermissionError("The GitHub App is missing the Issues: Read permission")
            if response.status_code != 200:
                raise GitHubUnavailableError(f"GitHub answered {response.status_code}")
            items: list[dict[str, Any]] = response.json()
            names.extend(item["name"] for item in items)
            if len(names) >= limit or len(items) < PAGE_SIZE:
                return names[:limit]
            page += 1

    async def search_issues(
        self, token: str, query: str, page: int, order: SearchOrder = "desc"
    ) -> GitHubIssueSearch:
        """One page of `GET /search/issues`, sorted by creation date."""
        response = await self._get(
            token,
            "/search/issues",
            {"q": query, "sort": "created", "order": order, "per_page": ISSUES_PAGE_SIZE, "page": page},
        )
        # GitHub also answers 422 for a repository the user cannot see, so the text cannot blame the filters alone.
        if response.status_code == 422:
            raise ValidationFailed(
                "O GitHub recusou esta busca. Confira o termo, os labels e o acesso ao repositório.",
                errors=[{"loc": ["query", "q"], "msg": "refused by GitHub"}],
            )
        if response.status_code != 200:
            raise GitHubUnavailableError(f"GitHub answered {response.status_code}")
        data = response.json()
        return GitHubIssueSearch(
            items=[_issue(item) for item in data.get("items", [])],
            total_count=int(data.get("total_count") or 0),
            incomplete_results=bool(data.get("incomplete_results")),
        )


_client = GitHubClient()


def get_github_client() -> GitHubClient:
    return _client
