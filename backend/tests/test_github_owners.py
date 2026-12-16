"""Unified GitHub owners (D3): installations metadata, personal PAT status and mock organizations."""

import asyncio
from typing import Any

import httpx
import pytest
import respx

from app.services.errors import GitHubAppPermissionError
from app.services.github_client import GitHubClient

pytestmark = pytest.mark.real_github

API = "https://api.github.com"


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
