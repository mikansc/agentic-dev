"""Unified GitHub owners (D3): installations metadata, personal PAT status and mock organizations."""

import asyncio
import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import crypto
from app.models import GitHubAuthorization
from app.models.mixins import utcnow
from app.services import github_auth
from app.services.errors import GitHubAppPermissionError
from app.services.github_client import GitHubClient, GitHubTokens
from tests.conftest import get_user, run_db

pytestmark = pytest.mark.real_github

API = "https://api.github.com"
OWNERS = "/api/v1/github/owners"
INSTALL_URL = "https://github.com/apps/agentic-dev-test/installations/new"


def installation_json(
    id: int,
    login: str,
    *,
    target_type: str = "Organization",
    avatar_url: str | None = None,
    repository_selection: str = "all",
    permissions: dict[str, str] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": id,
        "account": {"login": login, "avatar_url": avatar_url},
        "target_type": target_type,
        "repository_selection": repository_selection,
    }
    if permissions is not None:
        payload["permissions"] = permissions
    return payload


def test_list_installations_reads_metadata_and_permissions() -> None:
    payload = {
        "total_count": 2,
        "installations": [
            installation_json(
                7,
                "acme",
                avatar_url="https://avatars.githubusercontent.com/u/1",
                repository_selection="selected",
                permissions={"administration": "write", "contents": "write", "metadata": "read"},
            ),
            installation_json(8, "beta", permissions={"administration": "read", "contents": "write"}),
            installation_json(9, "gamma"),
        ],
    }
    with respx.mock(assert_all_called=True) as router:
        route = router.get(f"{API}/user/installations").mock(return_value=httpx.Response(200, json=payload))
        installations = asyncio.run(GitHubClient().list_installations("ghu_test"))

    assert route.calls.last.request.headers["authorization"] == "Bearer ghu_test"
    assert [(i.id, i.login, i.target_type) for i in installations] == [
        (7, "acme", "Organization"),
        (8, "beta", "Organization"),
        (9, "gamma", "Organization"),
    ]
    assert installations[0].avatar_url == "https://avatars.githubusercontent.com/u/1"
    assert installations[0].repository_selection == "selected"
    assert installations[0].permissions == {
        "administration": "write",
        "contents": "write",
        "metadata": "read",
    }
    assert [i.can_create_repositories for i in installations] == [True, False, None]


def test_list_installations_follows_pages_and_list_installation_ids_still_works() -> None:
    first_page = [installation_json(index + 1, f"org{index + 1}") for index in range(100)]
    second_page = [installation_json(101, "org101")]
    responses = [
        {"total_count": 101, "installations": first_page},
        {"total_count": 101, "installations": second_page},
        {"total_count": 101, "installations": first_page},
        {"total_count": 101, "installations": second_page},
    ]

    with respx.mock(assert_all_called=True) as router:
        router.get(f"{API}/user/installations").mock(
            side_effect=[httpx.Response(200, json=body) for body in responses]
        )
        installations = asyncio.run(GitHubClient().list_installations("ghu_test"))
        ids = asyncio.run(GitHubClient().list_installation_ids("ghu_test"))

    assert len(installations) == 101
    assert installations[-1].id == 101
    assert ids == list(range(1, 102))


def test_github_app_permission_error_is_actionable() -> None:
    error = GitHubAppPermissionError()

    assert error.status_code == 403
    assert error.code == "github_app_permission_missing"
    assert error.extra == {"install_url": "https://github.com/apps/agentic-dev-test/installations/new"}
    assert "Administration: Read & Write" in error.detail
    assert "Contents: Read & Write" in error.detail


def test_github_app_permission_error_accepts_an_explicit_install_url() -> None:
    error = GitHubAppPermissionError("Update the installation", install_url="https://github.com/apps/demo/installations/new")

    assert error.detail == "Update the installation"
    assert error.extra["install_url"] == "https://github.com/apps/demo/installations/new"


@pytest.fixture
def github() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as router:
        yield router


def authorize(user_id: uuid.UUID | None = None, *, expires_in: timedelta = timedelta(hours=8)) -> uuid.UUID:
    uid = user_id or get_user().id
    now = utcnow()

    async def work(session: AsyncSession) -> None:
        await github_auth.save(
            session,
            uid,
            GitHubTokens("ghu_old", now + expires_in, "ghr_old", now + timedelta(days=180)),
        )

    run_db(work)
    return uid


def stored_authorization(user_id: uuid.UUID) -> str | None:
    async def work(session: AsyncSession) -> str | None:
        row = await session.get(GitHubAuthorization, user_id)
        return None if row is None else crypto.decrypt(row.access_token_enc)

    return run_db(work)


def mock_installations(router: respx.MockRouter, installations: list[dict[str, Any]]) -> None:
    router.get(f"{API}/user/installations").mock(
        return_value=httpx.Response(
            200, json={"total_count": len(installations), "installations": installations}
        )
    )


def test_owners_returns_personal_pat_status_and_organization_installations(
    client: TestClient, github: respx.MockRouter
) -> None:
    admin = get_user()
    login = admin.github_login or ""
    authorize()
    github.get(f"{API}/user").mock(
        return_value=httpx.Response(
            200,
            headers={"X-OAuth-Scopes": "repo, delete_repo"},
            json={
                "id": admin.github_id,
                "login": login,
                "name": admin.name,
                "avatar_url": admin.avatar_url,
            },
        )
    )
    pat = client.put("/api/v1/me/github-pat", json={"token": "ghp_secret123"})
    assert pat.status_code == 200

    mock_installations(
        github,
        [
            installation_json(
                1,
                "acme",
                avatar_url="https://avatars.githubusercontent.com/u/1",
                repository_selection="selected",
                permissions={"administration": "write", "contents": "write"},
            ),
            installation_json(2, "Beta", permissions={"administration": "read", "contents": "write"}),
            installation_json(3, "gamma"),
            installation_json(
                4,
                login,
                target_type="User",
                permissions={"administration": "write", "contents": "write"},
            ),
        ],
    )

    response = client.get(OWNERS)

    assert response.status_code == 200
    assert response.json() == {
        "personal": {
            "login": login,
            "pat_configured": True,
            "pat_updated_at": pat.json()["updated_at"],
        },
        "organizations": [
            {
                "login": "acme",
                "avatar_url": "https://avatars.githubusercontent.com/u/1",
                "repository_selection": "selected",
                "can_create_repositories": True,
            },
            {
                "login": "Beta",
                "avatar_url": None,
                "repository_selection": "all",
                "can_create_repositories": False,
            },
            {
                "login": "gamma",
                "avatar_url": None,
                "repository_selection": "all",
                "can_create_repositories": None,
            },
        ],
        "install_url": INSTALL_URL,
        "github_authorization_required": False,
    }


def test_owners_without_authorization_keeps_the_personal_account_visible(client: TestClient) -> None:
    admin = get_user()

    response = client.get(OWNERS)

    assert response.status_code == 200
    assert response.json() == {
        "personal": {
            "login": admin.github_login,
            "pat_configured": False,
            "pat_updated_at": None,
        },
        "organizations": [],
        "install_url": INSTALL_URL,
        "github_authorization_required": True,
    }


def test_owners_degrades_to_authorization_required_when_app_is_revoked(
    client: TestClient, github: respx.MockRouter
) -> None:
    uid = authorize()
    github.get(f"{API}/user/installations").mock(
        return_value=httpx.Response(401, json={"message": "Bad credentials"})
    )

    response = client.get(OWNERS)

    assert response.status_code == 200
    assert response.json()["github_authorization_required"] is True
    assert response.json()["organizations"] == []
    assert response.json()["personal"]["login"] == get_user().github_login
    assert stored_authorization(uid) is None


@pytest.mark.parametrize(
    "failure",
    [httpx.Response(502), httpx.Response(503), httpx.ConnectTimeout("slow")],
    ids=["502", "503", "timeout"],
)
def test_owners_keeps_github_unavailable_as_503(
    client: TestClient, github: respx.MockRouter, failure: Any
) -> None:
    authorize()
    route = github.get(f"{API}/user/installations")
    route.mock(side_effect=failure) if isinstance(failure, Exception) else route.mock(return_value=failure)

    response = client.get(OWNERS)

    assert (response.status_code, response.json()["code"]) == (503, "github_unavailable")
