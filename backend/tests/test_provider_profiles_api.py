"""Provider profiles API: write-only token, validation, 409 on delete and permissions (perfis de provedor)."""

import uuid
from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import decrypt
from app.models import ModelCatalogEntry, ProviderProfile
from tests.conftest import run_db

PROFILES = "/api/v1/provider-profiles"
MISSING = "00000000-0000-0000-0000-000000000001"
TOKEN = "sk-very-secret-token"


def make_profile(client: TestClient, name: str = "GLM", **extra: Any) -> dict[str, Any]:
    payload = {"name": name, "base_url": "https://api.example.com/anthropic", "token": TOKEN, **extra}
    response = client.post(PROFILES, json=payload)
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created


def stored_token(profile_id: str) -> str:
    async def work(session: AsyncSession) -> str:
        encrypted = await session.scalar(select(ProviderProfile.token_encrypted).where(ProviderProfile.id == uuid.UUID(profile_id)))
        assert encrypted is not None
        return encrypted

    return run_db(work)


def link_model(profile_id: str, title: str = "GLM 4.6", identifier: str = "glm-4.6") -> str:
    async def work(session: AsyncSession) -> str:
        entry = ModelCatalogEntry(title=title, identifier=identifier, provider_profile_id=uuid.UUID(profile_id))
        session.add(entry)
        await session.flush()
        return str(entry.id)

    return run_db(work)


def unlink_models() -> None:
    async def work(session: AsyncSession) -> None:
        for entry in (await session.scalars(select(ModelCatalogEntry))).all():
            entry.provider_profile_id = None

    run_db(work)


# ---------- write-only token ----------


def test_create_and_list_never_return_the_token(client: TestClient) -> None:
    created = make_profile(client)
    assert created["token_configured"] is True
    assert set(created) == {"id", "name", "base_url", "token_configured", "created_at", "updated_at"}
    listing = client.get(PROFILES)
    assert listing.status_code == 200
    encrypted = stored_token(created["id"])
    for body in (client.post(PROFILES, json={"name": "B", "base_url": "https://b.io", "token": TOKEN}).text, listing.text):
        assert TOKEN not in body and encrypted not in body
    assert decrypt(encrypted) == TOKEN and encrypted != TOKEN


def test_list_is_sorted_by_name(client: TestClient) -> None:
    make_profile(client, "Zeta")
    make_profile(client, "Alpha")
    assert [p["name"] for p in client.get(PROFILES).json()] == ["Alpha", "Zeta"]


def test_create_without_token_or_with_blank_token_fails(client: TestClient) -> None:
    base = {"name": "GLM", "base_url": "https://api.example.com"}
    assert client.post(PROFILES, json=base).status_code == 422
    assert client.post(PROFILES, json={**base, "token": None}).status_code == 422
    assert client.post(PROFILES, json={**base, "token": ""}).status_code == 422
    assert client.post(PROFILES, json={**base, "token": "   "}).status_code == 422
    assert client.get(PROFILES).json() == []


def test_edit_keeps_the_token_when_absent_null_or_blank_and_replaces_when_filled(client: TestClient) -> None:
    profile = make_profile(client)
    url = f"{PROFILES}/{profile['id']}"
    original = stored_token(profile["id"])
    for patch in ({"name": "Renamed"}, {"base_url": "https://new.example.com", "token": None}, {"token": ""}, {"token": "  "}):
        response = client.patch(url, json=patch)
        assert response.status_code == 200, response.text
        assert response.json()["token_configured"] is True
        assert stored_token(profile["id"]) == original
    after = client.get(PROFILES).json()[0]
    assert (after["name"], after["base_url"]) == ("Renamed", "https://new.example.com")
    response = client.patch(url, json={"token": "brand-new"})
    assert response.status_code == 200 and "brand-new" not in response.text
    assert decrypt(stored_token(profile["id"])) == "brand-new"


def test_validation_errors_do_not_echo_the_token(client: TestClient) -> None:
    secret = "s3cr3t-" + "x" * 600
    response = client.post(PROFILES, json={"name": "GLM", "base_url": "https://a.io", "token": secret})
    assert response.status_code == 422
    assert "s3cr3t" not in response.text
    profile = make_profile(client)
    response = client.patch(f"{PROFILES}/{profile['id']}", json={"token": secret, "base_url": "ftp://x"})
    assert response.status_code == 422 and "s3cr3t" not in response.text


# ---------- URL / name validation ----------


def test_invalid_urls_are_rejected(client: TestClient) -> None:
    profile = make_profile(client)
    for url in ("ftp://api.example.com", "api.example.com", "https://user:pass@api.example.com", "https://", ""):
        assert client.post(PROFILES, json={"name": "X", "base_url": url, "token": "t"}).status_code == 422, url
        assert client.patch(f"{PROFILES}/{profile['id']}", json={"base_url": url}).status_code == 422, url


def test_validation_error_keeps_the_fastapi_shape_elsewhere(client: TestClient) -> None:
    response = client.post("/api/v1/models", json={"title": "", "identifier": "x"})
    assert response.status_code == 422
    assert "input" in response.json()["detail"][0]


def test_repeated_name_is_a_conflict(client: TestClient) -> None:
    first = make_profile(client, "A")
    make_profile(client, "B")
    assert client.post(PROFILES, json={"name": "A", "base_url": "https://a.io", "token": "t"}).status_code == 409
    assert client.patch(f"{PROFILES}/{first['id']}", json={"name": "B"}).status_code == 409
    assert client.patch(f"{PROFILES}/{first['id']}", json={"name": "A"}).status_code == 200


def test_unknown_profile_is_404(client: TestClient) -> None:
    assert client.patch(f"{PROFILES}/{MISSING}", json={"name": "X"}).status_code == 404
    assert client.delete(f"{PROFILES}/{MISSING}").status_code == 404


# ---------- delete ----------


def test_delete_unused_profile(client: TestClient) -> None:
    profile = make_profile(client)
    assert client.delete(f"{PROFILES}/{profile['id']}").status_code == 204
    assert client.get(PROFILES).json() == []


def test_delete_in_use_lists_the_models_and_works_after_unlinking(client: TestClient) -> None:
    profile = make_profile(client)
    zeta = link_model(profile["id"], "Zeta", "zeta")
    alpha = link_model(profile["id"], "Alpha", "alpha")
    response = client.delete(f"{PROFILES}/{profile['id']}")
    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "provider_profile_in_use"
    assert body["models"] == [
        {"id": alpha, "title": "Alpha", "identifier": "alpha"},
        {"id": zeta, "title": "Zeta", "identifier": "zeta"},
    ]
    assert TOKEN not in response.text
    assert len(client.get(PROFILES).json()) == 1
    unlink_models()
    assert client.delete(f"{PROFILES}/{profile['id']}").status_code == 204


# ---------- permissions ----------


def test_only_settings_managers_use_profiles(client: TestClient, login_as: Callable[..., tuple[TestClient, Any]]) -> None:
    profile = make_profile(client)
    member, _ = login_as(role="member")
    for response in (
        member.get(PROFILES),
        member.post(PROFILES, json={"name": "X", "base_url": "https://x.io", "token": "t"}),
        member.post(PROFILES, json={}),  # forbidden before it is invalid
        member.patch(f"{PROFILES}/{profile['id']}", json={"name": "Y"}),
        member.delete(f"{PROFILES}/{profile['id']}"),
    ):
        assert response.status_code == 403, response.text
        assert TOKEN not in response.text
    assert [p["name"] for p in client.get(PROFILES).json()] == ["GLM"]


def test_anonymous_requests_are_refused(anonymous_client: TestClient) -> None:
    assert anonymous_client.get(PROFILES).status_code == 401
