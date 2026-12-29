"""GitHub API calls made on behalf of a user (GitHub App user-to-server tokens, research R1 and R7).

Nothing here logs or returns a token: callers pass them in and get typed results back. Network
failures, 5xx and rate limits become GitHubUnavailableError, and a rate limit also says so in `reason` and
`retry_after`; a 401 means the user's authorization is gone (App revoked or token invalid) and becomes
GitHubTokenRevokedError. A search GitHub refuses (422) becomes ValidationFailed.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, NoReturn
from urllib.parse import quote, urlencode

import httpx

from app.core.config import get_settings
from app.models.mixins import utcnow
from app.services.errors import (
    GitHubAppPermissionError,
    GitHubIssuesPermissionError,
    GitHubPatPermissionError,
    GitHubUnavailableError,
    RepoAlreadyExistsError,
    ValidationFailed,
)

OAUTH_BASE = "https://github.com/login/oauth"
API_BASE = "https://api.github.com"
TIMEOUT = httpx.Timeout(10.0)
API_HEADERS = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
PAGE_SIZE = 100
ISSUES_PAGE_SIZE = 30
# `auto_init` is eventually consistent on GitHub: the branch of a repository created a moment ago may answer
# 404/409 for a couple of seconds (2 s in #489). The ref read waits between attempts with growing delays, about
# 10 s in total, before giving up.
REF_RETRY_DELAYS_SECONDS: tuple[float, ...] = (0.25, 0.5, 1.0, 2.0, 2.0, 2.0, 2.0)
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
    # GitHub's creation timestamp, used to tell a repository born from this attempt from a pre-existing one.
    created_at: datetime | None = None


@dataclass(frozen=True)
class GitHubLicense:
    """A license of `GET /licenses`, used by the repository-options catalog (RF-02, D5)."""

    key: str
    name: str
    spdx_id: str | None
    url: str | None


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
    created_at = data.get("created_at")
    parsed_created_at: datetime | None = None
    if isinstance(created_at, str):
        try:
            parsed_created_at = datetime.fromisoformat(created_at)
            if parsed_created_at.tzinfo is None:
                parsed_created_at = parsed_created_at.replace(tzinfo=UTC)
        except ValueError:
            parsed_created_at = None
    return GitHubRepo(
        full_name=data["full_name"],
        html_url=data["html_url"],
        default_branch=data.get("default_branch") or "main",
        private=bool(data.get("private")),
        owner=data["owner"]["login"],
        created_at=parsed_created_at,
    )


def _repo_payload(repository: GitHubRepo | None) -> dict[str, Any] | None:
    """The JSON-safe shape of a repository exposed in an error's `extra`.

    `asdict` keeps `created_at` as a `datetime`, which the domain error handler's `JSONResponse`
    cannot serialize; GitHub's timestamp goes out as ISO 8601 instead (R1).
    """
    if repository is None:
        return None
    payload = asdict(repository)
    payload["created_at"] = repository.created_at.isoformat() if repository.created_at is not None else None
    return payload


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


def _creation_validation_failure(response: httpx.Response) -> NoReturn:
    """GitHub's 422 that is not a duplicate name: the caller's payload is invalid (D5, RF-07)."""
    try:
        body = response.json()
    except ValueError:
        body = {}
    message = "GitHub rejected the repository creation request"
    details: list[str] = []
    if isinstance(body, dict):
        raw_message = body.get("message")
        if isinstance(raw_message, str) and raw_message:
            message = f"{message}: {raw_message}"
        raw_errors = body.get("errors")
        if isinstance(raw_errors, list):
            for item in raw_errors:
                if isinstance(item, dict):
                    text = item.get("message") or item.get("code") or item.get("field")
                    if isinstance(text, str) and text:
                        details.append(text)
    if details:
        message = f"{message}: {', '.join(details)}"
    errors = [{"loc": ["repo_name"], "msg": detail} for detail in details] or [
        {"loc": ["repo_name"], "msg": message}
    ]
    raise ValidationFailed(message, errors=errors)


def _already_exists(response: httpx.Response) -> bool:
    """GitHub answers 422 for many creation failures; only the textual duplicate name maps to 409 (D18)."""
    try:
        body = response.json()
    except ValueError:
        return False
    if not isinstance(body, dict):
        return False
    parts = [str(body.get("message") or "")]
    errors = body.get("errors")
    if isinstance(errors, list):
        for item in errors:
            if isinstance(item, dict):
                parts.extend(str(item.get(key) or "") for key in ("message", "code", "field"))
    return "already exists" in " ".join(parts).lower()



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

    async def _public_get_json(self, path: str) -> Any:
        """A catalog endpoint that needs no token (`/gitignore/templates`, `/licenses`); failures mean fallback."""
        client, _, api_base = self._http_target()
        try:
            async with client as http:
                response = await http.get(f"{api_base}{path}", headers=API_HEADERS)
        except httpx.HTTPError as exc:
            raise GitHubUnavailableError("GitHub is unavailable") from exc
        if _rate_limited(response):
            raise GitHubUnavailableError(
                "GitHub is unavailable", reason="rate_limited", retry_after=_retry_after(response)
            )
        if response.status_code != 200:
            raise GitHubUnavailableError(f"GitHub answered {response.status_code}")
        try:
            return response.json()
        except ValueError as exc:
            raise GitHubUnavailableError("GitHub answered an invalid body") from exc

    async def list_gitignore_templates(self) -> list[str]:
        """Names accepted by `gitignore_template` when creating a repository (RF-02)."""
        data = await self._public_get_json("/gitignore/templates")
        if not isinstance(data, list) or not all(isinstance(item, str) for item in data):
            raise GitHubUnavailableError("GitHub answered an invalid .gitignore catalog")
        return data

    async def list_licenses(self) -> list[GitHubLicense]:
        """Licenses accepted by `license_template` when creating a repository (RF-02)."""
        data = await self._public_get_json("/licenses")
        if not isinstance(data, list):
            raise GitHubUnavailableError("GitHub answered an invalid license catalog")
        licenses: list[GitHubLicense] = []
        for item in data:
            if not isinstance(item, dict):
                raise GitHubUnavailableError("GitHub answered an invalid license catalog")
            key = item.get("key")
            name = item.get("name")
            if not isinstance(key, str) or not key or not isinstance(name, str) or not name:
                raise GitHubUnavailableError("GitHub answered an invalid license catalog")
            spdx = item.get("spdx_id")
            url = item.get("url")
            licenses.append(
                GitHubLicense(
                    key=key,
                    name=name,
                    spdx_id=spdx if isinstance(spdx, str) else None,
                    url=url if isinstance(url, str) else None,
                )
            )
        return licenses

    async def _send(
        self, method: str, token: str, path: str, *, payload: dict[str, Any] | None = None
    ) -> httpx.Response:
        """One write/read of the REST API; 401, rate limits and 5xx behave as in `_get`."""
        client, _, api_base = self._http_target()
        try:
            async with client as http:
                response = await http.request(
                    method,
                    f"{api_base}{path}",
                    json=payload,
                    headers={**API_HEADERS, "Authorization": f"Bearer {token}"},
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

    def _api_failure(
        self,
        response: httpx.Response,
        *,
        as_app: bool,
        action: str,
        loc: list[str] | None = None,
    ) -> NoReturn:
        """Maps the refusals that are the caller's own problem to actionable errors (D13, D14).

        A 422 is an invalid payload for this operation (it is not the duplicate-name case, handled before
        calling this); a 403/404 for an organization is the installation's missing Administration/Contents
        (D22); a 403 for a personal token is that token's missing permission (D13). Anything else stays a
        GitHub outage.
        """
        if response.status_code == 422:
            raise ValidationFailed(
                f"GitHub could not {action}: the request was rejected as invalid",
                errors=[{"loc": loc or ["request"], "msg": "rejected by GitHub as invalid"}],
            )
        if as_app and response.status_code in (403, 404):
            raise GitHubAppPermissionError()
        if response.status_code == 403:
            raise GitHubPatPermissionError()
        raise GitHubUnavailableError(f"GitHub could not {action} (answered {response.status_code})")

    async def _create_repo(
        self,
        token: str,
        path: str,
        *,
        owner: str,
        probe_owner: str | None,
        name: str,
        description: str | None,
        gitignore_template: str | None,
        license_template: str | None,
        as_app: bool,
    ) -> GitHubRepo:
        payload: dict[str, Any] = {"name": name, "private": True, "auto_init": True}
        if description is not None:
            payload["description"] = description
        if gitignore_template is not None:
            payload["gitignore_template"] = gitignore_template
        if license_template is not None:
            payload["license_template"] = license_template
        response = await self._send("POST", token, path, payload=payload)
        if response.status_code in (200, 201):
            data: dict[str, Any] = response.json()
            return _repo(data)
        if response.status_code == 422 and _already_exists(response):
            existing = await self.get_repo(token, probe_owner, name) if probe_owner else None
            if existing is None and not probe_owner:
                # POST /user/repos does not name the owner in the path: ask the token who it is.
                try:
                    identity = await self.get_user(token)
                    existing = await self.get_repo(token, identity.login, name)
                except GitHubUnavailableError:
                    existing = None
            raise RepoAlreadyExistsError(
                "A repository with this name already exists for this owner",
                existing_repo=_repo_payload(existing),
            )
        if response.status_code == 422:
            _creation_validation_failure(response)
        self._api_failure(
            response, as_app=as_app, action=f"create {owner or probe_owner or 'the repository'}", loc=["repo_name"]
        )

    async def create_user_repo(
        self,
        token: str,
        name: str,
        *,
        login: str | None = None,
        description: str | None = None,
        gitignore_template: str | None = None,
        license_template: str | None = None,
    ) -> GitHubRepo:
        """Creates a private, auto-initialized repository on the token owner's personal account (RF-06).

        `login` is only the owner used to look up an existing repository when the name is taken.
        """
        return await self._create_repo(
            token,
            "/user/repos",
            owner="",
            probe_owner=login,
            name=name,
            description=description,
            gitignore_template=gitignore_template,
            license_template=license_template,
            as_app=False,
        )

    async def create_org_repo(
        self,
        token: str,
        owner: str,
        name: str,
        *,
        description: str | None = None,
        gitignore_template: str | None = None,
        license_template: str | None = None,
    ) -> GitHubRepo:
        """Creates a private, auto-initialized repository in an organization through the App (RF-06, D3)."""
        return await self._create_repo(
            token,
            f"/orgs/{quote(owner, safe='')}/repos",
            owner=owner,
            probe_owner=owner,
            name=name,
            description=description,
            gitignore_template=gitignore_template,
            license_template=license_template,
            as_app=True,
        )

    async def rename_branch(
        self, token: str, owner: str, repo: str, branch: str, new_name: str, *, as_app: bool = False
    ) -> str:
        """Renames `branch` and returns the name GitHub reports."""
        response = await self._send(
            "POST",
            token,
            f"/repos/{owner}/{repo}/branches/{quote(branch, safe='/')}/rename",
            payload={"new_name": new_name},
        )
        if response.status_code in (200, 201):
            data: dict[str, Any] = response.json()
            return str(data.get("name") or new_name)
        self._api_failure(
            response, as_app=as_app, action=f"rename the branch of {owner}/{repo}", loc=["default_branch"]
        )

    async def commit_files(
        self,
        token: str,
        owner: str,
        repo: str,
        branch: str,
        files: Mapping[str, str],
        *,
        message: str,
        as_app: bool = False,
    ) -> str | None:
        """Writes every file in one commit through the Git Data API (D4); None when there is nothing to write.

        `base_tree` keeps the `.gitignore` and `LICENSE` created by `auto_init`; a path in `files` (such as
        `README.md`) replaces the initial file. The ref read retries for about 10 s because `auto_init` is
        eventually consistent. A branch still missing after that (404/409) is a repository that is not ready,
        not a missing permission: the App created it a moment ago, and an installation without access answers
        403. Blaming the App would also make the caller delete the repository it just created (#489).
        """
        if not files:
            return None
        ref_path = f"/repos/{owner}/{repo}/git/ref/heads/{quote(branch, safe='/')}"
        head_sha = ""
        for delay in (*REF_RETRY_DELAYS_SECONDS, None):
            response = await self._send("GET", token, ref_path)
            if response.status_code == 200:
                data: dict[str, Any] = response.json()
                target = data.get("object")
                if isinstance(target, dict) and target.get("sha"):
                    head_sha = str(target["sha"])
                    break
            elif response.status_code not in (404, 409):
                self._api_failure(
                    response, as_app=as_app, action=f"read the branch of {owner}/{repo}", loc=["files"]
                )
            if delay is not None:
                await asyncio.sleep(delay)
        if not head_sha:
            raise GitHubUnavailableError(f"The branch '{branch}' of {owner}/{repo} is not ready on GitHub")

        response = await self._send("GET", token, f"/repos/{owner}/{repo}/git/commits/{head_sha}")
        if response.status_code != 200:
            self._api_failure(
                response, as_app=as_app, action=f"read the commit of {owner}/{repo}", loc=["files"]
            )
        commit_data: dict[str, Any] = response.json()
        tree = commit_data.get("tree")
        base_tree = str(tree["sha"]) if isinstance(tree, dict) and tree.get("sha") else None

        tree_payload: dict[str, Any] = {
            "tree": [
                {"path": path, "mode": "100644", "type": "blob", "content": content}
                for path, content in sorted(files.items())
            ]
        }
        if base_tree is not None:
            tree_payload["base_tree"] = base_tree
        response = await self._send("POST", token, f"/repos/{owner}/{repo}/git/trees", payload=tree_payload)
        if response.status_code not in (200, 201):
            self._api_failure(
                response, as_app=as_app, action=f"write the tree of {owner}/{repo}", loc=["files"]
            )
        tree_data: dict[str, Any] = response.json()
        new_tree = str(tree_data["sha"])

        response = await self._send(
            "POST",
            token,
            f"/repos/{owner}/{repo}/git/commits",
            payload={"message": message, "tree": new_tree, "parents": [head_sha]},
        )
        if response.status_code not in (200, 201):
            self._api_failure(
                response, as_app=as_app, action=f"commit to {owner}/{repo}", loc=["files"]
            )
        new_commit: dict[str, Any] = response.json()
        commit_sha = str(new_commit["sha"])

        response = await self._send(
            "PATCH",
            token,
            f"/repos/{owner}/{repo}/git/refs/heads/{quote(branch, safe='/')}",
            payload={"sha": commit_sha, "force": False},
        )
        if response.status_code not in (200, 201):
            self._api_failure(
                response, as_app=as_app, action=f"update the branch of {owner}/{repo}", loc=["files"]
            )
        return commit_sha

    async def delete_repo(self, token: str, owner: str, repo: str, *, as_app: bool = False) -> None:
        """Deletes a repository, used to undo a creation whose project could not be registered (D12).

        A 404 is success: DELETE is idempotent, so the repository is already gone — a retry whose first
        DELETE lost its answer, or a repository the user removed between the probe and the call. Treating
        it as a failure would report a leftover repository that does not exist, and for an organization
        would wrongly blame the App installation's permissions (S1).
        """
        response = await self._send("DELETE", token, f"/repos/{owner}/{repo}")
        if response.status_code in (200, 204, 404):
            return
        self._api_failure(response, as_app=as_app, action=f"delete {owner}/{repo}", loc=["repo_name"])

    async def get_user(self, token: str) -> GitHubUser:
        data = await self._get_json(token, "/user")
        return GitHubUser(id=int(data["id"]), login=data["login"], name=data.get("name"), avatar_url=data.get("avatar_url"))

    async def get_pat_identity(self, token: str) -> GitHubPatIdentity:
        """Validates a personal token with GET /user and classifies it as Classic or Fine-grained.

        Fine-grained tokens do not send `X-OAuth-Scopes`; Classic ones do (possibly empty), and `ghp_`
        is the Classic prefix. A fine-grained token's permissions are only checked by GitHub on use.
        A 403/404 means GitHub does not accept the token for this endpoint (revoked, expired, SSO
        blocked or unknown), so it is refused like a 401 instead of looking like an outage; 5xx and
        rate limits stay `GitHubUnavailableError`.
        """
        response = await self._get(token, "/user")
        if response.status_code in (403, 404):
            raise GitHubTokenRevokedError()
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
