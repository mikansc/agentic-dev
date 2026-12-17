"""Personal GitHub PAT: validation, encrypted storage and the session-only route (D2, RF-04, US-03)."""

from collections.abc import Iterator
from typing import Any

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import crypto
from app.models import User, UserGitHubPat
from tests.conftest import bearer, get_user, issue, run_db

GITHUB_USER_URL = "https://api.github.com/user"
CLASSIC_PAT = "ghp_classicSecret123"
FINE_GRAINED_PAT = "github_pat_fineSecret456"
PATH = "/api/v1/me/github-pat"


@pytest.fixture
def github() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as router:
        yield router


def identity(
    router: respx.MockRouter,
    user: User,
    *,
    scopes: str = "repo, delete_repo, read:user",
    classic: bool = True,
    status_code: int = 200,
    github_id: int | None = None,
) -> respx.Route:
    headers = {"X-OAuth-Scopes": scopes} if classic else {}
    return router.get(GITHUB_USER_URL).mock(
        return_value=httpx.Response(
            status_code,
            headers=headers,
            json={
                "id": user.github_id if github_id is None else github_id,
                "login": user.github_login,
                "name": user.name,
                "avatar_url": user.avatar_url,
            },
        )
    )


def stored(user_id: Any) -> UserGitHubPat | None:
    async def work(session: AsyncSession) -> UserGitHubPat | None:
        return await session.get(UserGitHubPat, user_id)

    return run_db(work)


def admin_stored() -> UserGitHubPat | None:
    return stored(get_user().id)


def unlink_github(user: User) -> None:
    """Leaves the user with no GitHub identity, as an invite created without a login would be."""

    async def work(session: AsyncSession) -> None:
        row = await session.get_one(User, user.id)
        row.github_id = None
        row.github_login = None

    run_db(work)


def assert_no_secret(response: Any, secret: str) -> None:
    assert secret not in response.text
    assert "input" not in response.text


def test_unconfigured_returns_status_without_a_token(client: TestClient) -> None:
    response = client.get(PATH)
    assert response.status_code == 200
    assert response.json() == {
        "configured": False,
        "token_type": None,
        "github_login": None,
        "scopes": [],
        "updated_at": None,
    }


def test_classic_pat_with_required_scopes_is_stored_encrypted(
    client: TestClient, github: respx.MockRouter
) -> None:
    admin = get_user()
    identity(github, admin)

    response = client.put(PATH, json={"token": CLASSIC_PAT})

    assert response.status_code == 200
    body = response.json()
    assert body["configured"] is True
    assert body["token_type"] == "classic"
    assert body["github_login"] == admin.github_login
    assert body["scopes"] == ["repo", "delete_repo", "read:user"]
    assert body["updated_at"] is not None
    assert "token" not in body
    assert_no_secret(response, CLASSIC_PAT)

    row = admin_stored()
    assert row is not None
    assert row.token_enc != CLASSIC_PAT
    assert crypto.decrypt(row.token_enc) == CLASSIC_PAT
    assert (row.token_type, row.github_login, row.scopes) == (
        "classic",
        admin.github_login,
        "repo,delete_repo,read:user",
    )

    status = client.get(PATH).json()
    assert status["configured"] is True
    assert status["scopes"] == ["repo", "delete_repo", "read:user"]


def test_long_scope_list_is_stored_without_truncation(client: TestClient, github: respx.MockRouter) -> None:
    admin = get_user()
    scopes = ["repo", "delete_repo", *(f"scope-{index:03d}" for index in range(30))]
    assert len(",".join(scopes)) > 200
    identity(github, admin, scopes=",".join(scopes))

    response = client.put(PATH, json={"token": CLASSIC_PAT})

    assert response.status_code == 200
    assert response.json()["scopes"] == scopes
    row = admin_stored()
    assert row is not None
    assert row.scopes == ",".join(scopes)
    assert client.get(PATH).json()["scopes"] == scopes


def test_fine_grained_pat_is_accepted_without_the_scopes_header(
    client: TestClient, github: respx.MockRouter
) -> None:
    admin = get_user()
    identity(github, admin, classic=False)

    response = client.put(PATH, json={"token": FINE_GRAINED_PAT})

    assert response.status_code == 200
    assert response.json()["token_type"] == "fine-grained"
    assert response.json()["scopes"] == []
    row = admin_stored()
    assert row is not None
    assert crypto.decrypt(row.token_enc) == FINE_GRAINED_PAT
    assert row.token_type == "fine-grained"


def test_put_replaces_the_existing_token(client: TestClient, github: respx.MockRouter) -> None:
    identity(github, get_user())
    assert client.put(PATH, json={"token": CLASSIC_PAT}).status_code == 200
    assert client.put(PATH, json={"token": "ghp_replacement789"}).json()["configured"] is True

    row = admin_stored()
    assert row is not None
    assert crypto.decrypt(row.token_enc) == "ghp_replacement789"


def test_two_puts_keep_a_single_row(client: TestClient, github: respx.MockRouter) -> None:
    """Idempotency regression: a second PUT replaces the row instead of adding one.

    This is not a concurrency test: the two requests run in sequence, and the upsert in `save()` is what
    keeps a repeated PUT on a single PK. Exercising two truly concurrent INSERTs is left to a database
    that runs them in parallel (the SQLite test setup cannot).
    """
    identity(github, get_user())
    first = client.put(PATH, json={"token": CLASSIC_PAT})
    second = client.put(PATH, json={"token": "ghp_secondSecret789"})

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json()["configured"] is True

    async def count(session: AsyncSession) -> int:
        return int(await session.scalar(select(func.count()).select_from(UserGitHubPat)) or 0)

    assert run_db(count) == 1
    row = admin_stored()
    assert row is not None
    assert crypto.decrypt(row.token_enc) == "ghp_secondSecret789"


def test_invalid_token_is_refused_without_storing(client: TestClient, github: respx.MockRouter) -> None:
    identity(github, get_user(), status_code=401)

    response = client.put(PATH, json={"token": CLASSIC_PAT})

    assert response.status_code == 422
    assert response.json()["code"] == "github_pat_invalid"
    assert_no_secret(response, CLASSIC_PAT)
    assert admin_stored() is None


def test_invalid_replacement_keeps_the_previous_token(client: TestClient, github: respx.MockRouter) -> None:
    route = identity(github, get_user())
    assert client.put(PATH, json={"token": CLASSIC_PAT}).status_code == 200
    route.mock(return_value=httpx.Response(401, json={"message": "Bad credentials"}))

    response = client.put(PATH, json={"token": "ghp_revokedReplacement"})

    assert response.status_code == 422
    assert response.json()["code"] == "github_pat_invalid"
    assert_no_secret(response, "ghp_revokedReplacement")
    row = admin_stored()
    assert row is not None
    assert crypto.decrypt(row.token_enc) == CLASSIC_PAT
    assert client.get(PATH).json()["github_login"] == get_user().github_login


@pytest.mark.parametrize("status_code", [403, 404])
def test_github_refusal_is_reported_as_an_invalid_token(
    client: TestClient, github: respx.MockRouter, status_code: int
) -> None:
    """403/404 from GET /user are not an outage: the token is refused, with an actionable message."""
    identity(github, get_user(), status_code=status_code)

    response = client.put(PATH, json={"token": CLASSIC_PAT})

    assert response.status_code == 422
    assert response.json()["code"] == "github_pat_invalid"
    assert "GitHub refused this token" in response.json()["detail"]
    assert admin_stored() is None


def test_github_outage_stays_unavailable(client: TestClient, github: respx.MockRouter) -> None:
    identity(github, get_user(), status_code=503)

    response = client.put(PATH, json={"token": CLASSIC_PAT})

    assert response.status_code == 503
    assert response.json()["code"] == "github_unavailable"
    assert admin_stored() is None


def test_token_of_another_account_is_refused(client: TestClient, github: respx.MockRouter) -> None:
    identity(github, get_user(), github_id=get_user().github_id + 1)

    response = client.put(PATH, json={"token": CLASSIC_PAT})

    assert response.status_code == 422
    assert response.json()["code"] == "github_pat_invalid"
    assert "another GitHub account" in response.json()["detail"]
    assert admin_stored() is None


def test_user_without_a_github_link_gets_its_own_message(
    client: TestClient, github: respx.MockRouter, login_as: Any
) -> None:
    other, user = login_as()
    unlink_github(user)
    identity(github, get_user())

    response = other.put(PATH, json={"token": CLASSIC_PAT})

    assert response.status_code == 422
    assert response.json()["code"] == "github_pat_invalid"
    detail = response.json()["detail"]
    assert "not linked to a GitHub account" in detail
    assert "another GitHub account" not in detail
    assert stored(user.id) is None


def test_without_a_github_id_the_login_identifies_the_account(
    client: TestClient, github: respx.MockRouter, login_as: Any
) -> None:
    other, user = login_as(github_id=None, github_login="octocat")
    identity(github, user, github_id=4242)

    response = other.put(PATH, json={"token": CLASSIC_PAT})

    assert response.status_code == 200
    assert response.json()["github_login"] == "octocat"


def test_without_a_github_id_another_login_is_refused(
    client: TestClient, github: respx.MockRouter, login_as: Any
) -> None:
    other, _ = login_as(github_id=None, github_login="octocat")
    identity(github, get_user())

    response = other.put(PATH, json={"token": CLASSIC_PAT})

    assert response.status_code == 422
    assert response.json()["code"] == "github_pat_invalid"
    assert "another GitHub account" in response.json()["detail"]


def test_classic_token_without_repo_scope_is_refused(client: TestClient, github: respx.MockRouter) -> None:
    identity(github, get_user(), scopes="read:user")

    response = client.put(PATH, json={"token": CLASSIC_PAT})

    assert response.status_code == 422
    assert response.json()["code"] == "github_pat_invalid"
    assert "repo" in response.json()["detail"]
    assert admin_stored() is None


def test_classic_token_without_delete_repo_scope_is_refused(
    client: TestClient, github: respx.MockRouter
) -> None:
    # `repo` creates the repository but cannot remove the orphan when provisioning fails (#338).
    identity(github, get_user(), scopes="repo, read:user")

    response = client.put(PATH, json={"token": CLASSIC_PAT})

    assert response.status_code == 422
    assert response.json()["code"] == "github_pat_invalid"
    assert "delete_repo" in response.json()["detail"]
    assert admin_stored() is None


def test_delete_removes_the_token_and_is_idempotent(client: TestClient, github: respx.MockRouter) -> None:
    identity(github, get_user())
    assert client.put(PATH, json={"token": CLASSIC_PAT}).status_code == 200

    assert client.delete(PATH).status_code == 204
    assert admin_stored() is None
    assert client.get(PATH).json()["configured"] is False
    assert client.delete(PATH).status_code == 204


def test_bearer_token_is_refused_on_every_method(client: TestClient) -> None:
    _, token = issue()

    for method, kwargs in (
        ("get", {}),
        ("put", {"json": {"token": CLASSIC_PAT}}),
        ("delete", {}),
    ):
        response = getattr(client, method)(PATH, headers=bearer(token), **kwargs)
        assert response.status_code == 401
        assert response.json() == {"detail": "Invalid or expired access token", "code": "unauthenticated"}


@pytest.mark.parametrize("token", ["", "   "])
def test_blank_token_is_refused(client: TestClient, token: str) -> None:
    """`strip_whitespace` + `min_length` in the single StringConstraints rule reject an empty token."""
    response = client.put(PATH, json={"token": token})

    assert response.status_code == 422
    assert response.json()["detail"][0]["type"] == "string_too_short"
    assert admin_stored() is None


def test_validation_error_does_not_echo_the_token(client: TestClient) -> None:
    secret = "ghp_" + "x" * 600

    response = client.put(PATH, json={"token": secret})

    assert response.status_code == 422
    assert_no_secret(response, secret)
    body: Any = response.json()
    assert all("input" not in error and "ctx" not in error for error in body["detail"])
