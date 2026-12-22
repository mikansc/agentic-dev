"""Global app settings: GET/PUT /settings, POST /settings/reset, and POST /settings/structured-output/test."""

import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.testclient import TestClient
from litellm.types.utils import Choices, Message, ModelResponse, Usage
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.database import db
from app.models import UsageRecord
from app.services import structured_output
from tests.conftest import default_board, make_project

DEFAULT_NAME = "Agentic Dev Control Plane"
ALL_OFF = {"backlog": False, "todo": False, "doing": False, "review": False, "staging": False}


@pytest.fixture(autouse=True)
def default_app_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "app_name", DEFAULT_NAME)


Login = Callable[..., tuple[TestClient, Any]]


def body(**overrides: Any) -> dict[str, Any]:
    return {"instance_name": "Minha Instância", "new_project_auto_advance": dict(ALL_OFF), **overrides}


def expected_settings(
    *,
    instance_name: str = DEFAULT_NAME,
    new_project_auto_advance: dict[str, bool] | None = None,
    structured_output_model_id: str | None = None,
    structured_output_model: dict[str, str] | None = None,
) -> dict[str, Any]:
    return {
        "instance_name": instance_name,
        "new_project_auto_advance": dict(ALL_OFF if new_project_auto_advance is None else new_project_auto_advance),
        "structured_output_model_id": structured_output_model_id,
        "structured_output_model": structured_output_model,
    }


def _create_profile(
    client: TestClient,
    *,
    name: str = "Gemini Cloud",
    provider: str = "gemini",
    token: str = "AIzaSecretToken999",
) -> dict[str, Any]:
    resp = client.post(
        "/api/v1/provider-profiles",
        json={"name": name, "provider": provider, "base_url": None, "token": token},
    )
    assert resp.status_code == 201, resp.text
    result: dict[str, Any] = resp.json()
    return result


def _create_model(
    client: TestClient,
    *,
    title: str = "Gemini 2.5 Flash (Normalizador)",
    identifier: str = "gemini-2.5-flash",
    harness: str = "litellm",
    provider_profile_id: str | None = None,
    instructor_mode: str = "auto",
) -> dict[str, Any]:
    resp = client.post(
        "/api/v1/models",
        json={
            "title": title,
            "identifier": identifier,
            "harness": harness,
            "instructor_mode": instructor_mode,
            "provider_profile_id": provider_profile_id,
        },
    )
    assert resp.status_code == 201, resp.text
    result: dict[str, Any] = resp.json()
    return result


def _probe_json_response(payload: dict[str, Any], *, prompt_tokens: int = 94, completion_tokens: int = 18) -> ModelResponse:
    import json

    return ModelResponse(
        id="chatcmpl-probe",
        choices=[Choices(finish_reason="stop", index=0, message=Message(content=json.dumps(payload), role="assistant"))],
        model="gemini-2.5-flash",
        usage=Usage(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
        ),
    )


def test_get_on_a_new_database_returns_the_defaults(client: TestClient) -> None:
    response = client.get("/api/v1/settings")
    assert response.status_code == 200
    assert response.json() == expected_settings()


def test_get_follows_the_environment_name_while_nothing_is_saved(client: TestClient) -> None:
    get_settings().app_name = "Agentic Dev"
    assert client.get("/api/v1/settings").json()["instance_name"] == "Agentic Dev"


def test_regular_users_can_read(login_as: Login) -> None:
    member, _ = login_as(role="member")
    assert member.get("/api/v1/settings").status_code == 200


def test_me_lists_settings_manage_only_for_admins(client: TestClient, login_as: Login) -> None:
    member, _ = login_as(role="member")
    assert "settings.manage" not in member.get("/api/v1/me").json()["permissions"]
    assert "settings.manage" in client.get("/api/v1/me").json()["permissions"]


def test_put_saves_and_the_saved_name_wins_over_the_environment(client: TestClient) -> None:
    auto_adv = {**ALL_OFF, "todo": True}
    saved = body(new_project_auto_advance=auto_adv)
    response = client.put("/api/v1/settings", json=saved)
    assert response.status_code == 200
    expected = expected_settings(instance_name="Minha Instância", new_project_auto_advance=auto_adv)
    assert response.json() == expected
    get_settings().app_name = "Outro Nome"
    assert client.get("/api/v1/settings").json() == expected


def test_put_trims_the_name(client: TestClient) -> None:
    assert client.put("/api/v1/settings", json=body(instance_name="  Nome  ")).json()["instance_name"] == "Nome"
    assert client.get("/api/v1/settings").json()["instance_name"] == "Nome"


@pytest.mark.parametrize("name", ["", "   ", "x" * 61])
def test_put_rejects_an_invalid_name(client: TestClient, name: str) -> None:
    response = client.put("/api/v1/settings", json=body(instance_name=name))
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"][-1] == "instance_name"


@pytest.mark.parametrize(
    "auto_advance",
    [
        {k: v for k, v in ALL_OFF.items() if k != "staging"},
        {**ALL_OFF, "production": False},
        {**ALL_OFF, "nope": False},
        {**ALL_OFF, "todo": "true"},
    ],
    ids=["missing-column", "production", "unknown-column", "string-value"],
)
def test_put_rejects_an_invalid_auto_advance_map(client: TestClient, auto_advance: dict[str, Any]) -> None:
    response = client.put("/api/v1/settings", json=body(new_project_auto_advance=auto_advance))
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"][1] == "new_project_auto_advance"


def test_put_rejects_extra_fields(client: TestClient) -> None:
    assert client.put("/api/v1/settings", json={**body(), "theme": "dark"}).status_code == 422


def test_put_without_permission_is_forbidden(client: TestClient, login_as: Login) -> None:
    member, _ = login_as(role="member")
    response = member.put("/api/v1/settings", json=body())
    assert response.status_code == 403
    assert response.json()["permission"] == "settings.manage"
    assert client.get("/api/v1/settings").json() == expected_settings()


def _auto_advance_of(client: TestClient, project_id: str) -> dict[str, bool]:
    board = default_board(client, project_id)
    columns = client.get(f"/api/v1/boards/{board['id']}/columns").json()["columns"]
    return {column["key"]: column["auto_advance"] for column in columns}


def test_new_projects_copy_the_default_auto_advance(client: TestClient) -> None:
    before = make_project(client, name="Antes")
    client.put("/api/v1/settings", json=body(new_project_auto_advance={**ALL_OFF, "todo": True, "review": True}))
    after = make_project(client, name="Depois")
    assert _auto_advance_of(client, after["id"]) == {**ALL_OFF, "todo": True, "review": True, "production": False}
    assert _auto_advance_of(client, before["id"]) == {**ALL_OFF, "production": False}


def test_reset_restores_the_defaults_and_follows_the_environment_again(client: TestClient) -> None:
    profile = _create_profile(client)
    model = _create_model(client, provider_profile_id=profile["id"])
    client.put(
        "/api/v1/settings",
        json=body(new_project_auto_advance={**ALL_OFF, "doing": True}, structured_output_model_id=model["id"]),
    )
    response = client.post("/api/v1/settings/reset")
    assert response.status_code == 200
    assert response.json() == expected_settings()
    get_settings().app_name = "Agentic Dev"
    assert client.get("/api/v1/settings").json()["instance_name"] == "Agentic Dev"


def test_reset_without_permission_is_forbidden(client: TestClient, login_as: Login) -> None:
    client.put("/api/v1/settings", json=body())
    member, _ = login_as(role="member")
    response = member.post("/api/v1/settings/reset")
    assert response.status_code == 403
    assert response.json()["permission"] == "settings.manage"
    assert client.get("/api/v1/settings").json() == expected_settings(instance_name="Minha Instância")


def test_concurrent_first_reads_create_the_row_once(client: TestClient) -> None:
    """With no settings row yet, parallel project creations must not race on inserting it."""

    def create(i: int) -> int:
        response = client.post("/api/v1/projects", json={"name": f"P{i}", "repositories": [{"repo_url": f"https://github.com/acme/p{i}"}]})
        status: int = response.status_code
        return status

    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses = list(pool.map(create, range(8)))
    assert statuses == [201] * 8
    assert client.get("/api/v1/settings").status_code == 200


def test_put_and_get_structured_output_model_and_validation(client: TestClient, login_as: Login) -> None:
    """FR-012: GET/PUT /settings saves and resolves structured_output_model_id; rejects unknown or profile-less models."""
    profile = _create_profile(client)
    litellm_model = _create_model(client, provider_profile_id=profile["id"])
    cli_only_model = _create_model(
        client,
        title="Claude Sonnet CLI",
        identifier="claude-sonnet-4-5",
        harness="claude",
        provider_profile_id=None,
    )

    # 1. Unknown model UUID -> 422 on structured_output_model_id.
    unknown_resp = client.put("/api/v1/settings", json=body(structured_output_model_id=str(uuid.uuid4())))
    assert unknown_resp.status_code == 422
    assert unknown_resp.json()["errors"][0]["loc"] == ["body", "structured_output_model_id"]

    # 2. Model without provider_profile_id -> 422 on structured_output_model_id.
    no_profile_resp = client.put("/api/v1/settings", json=body(structured_output_model_id=cli_only_model["id"]))
    assert no_profile_resp.status_code == 422
    assert no_profile_resp.json()["errors"][0]["loc"] == ["body", "structured_output_model_id"]

    # 3. Valid model with profile -> saved and returned with ModelRef on PUT and GET (for both admin and member).
    put_resp = client.put("/api/v1/settings", json=body(structured_output_model_id=litellm_model["id"]))
    assert put_resp.status_code == 200
    expected = expected_settings(
        instance_name="Minha Instância",
        structured_output_model_id=litellm_model["id"],
        structured_output_model={
            "id": litellm_model["id"],
            "title": litellm_model["title"],
            "identifier": litellm_model["identifier"],
            "harness": litellm_model["harness"],
            "available_efforts": [],
        },
    )
    assert put_resp.json() == expected
    assert client.get("/api/v1/settings").json() == expected

    member, _ = login_as(role="member")
    assert member.get("/api/v1/settings").json() == expected

    # 4. Explicit null clears structured_output_model_id while preserving instance_name.
    clear_resp = client.put("/api/v1/settings", json=body(structured_output_model_id=None))
    assert clear_resp.status_code == 200
    assert clear_resp.json() == expected_settings(instance_name="Minha Instância")


async def _count_usage_records() -> int:
    async with db.session() as session:
        count = await session.scalar(select(func.count(UsageRecord.id)))
        return int(count or 0)


def test_structured_output_test_endpoint_permissions_validation_and_redaction(
    client: TestClient,
    login_as: Login,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FR-013 & FR-017: POST /settings/structured-output/test enforces settings.manage, probes model, redacts secrets, and writes 0 UsageRecords."""
    secret_token = "AIzaSySuperSecretEndpointProbe12345"
    profile = _create_profile(client, token=secret_token)
    model = _create_model(client, provider_profile_id=profile["id"])
    cli_only = _create_model(
        client,
        title="CLI Sem Perfil",
        identifier="claude-sonnet-4-5-cli",
        harness="claude",
        provider_profile_id=None,
    )

    # 1. Member without settings.manage gets 403.
    member, _ = login_as(role="member")
    forbidden = member.post("/api/v1/settings/structured-output/test", json={"model_id": model["id"]})
    assert forbidden.status_code == 403
    assert forbidden.json()["permission"] == "settings.manage"

    # 2. Non-existent model gets 404.
    missing = client.post("/api/v1/settings/structured-output/test", json={"model_id": str(uuid.uuid4())})
    assert missing.status_code == 404

    # 3. Model without provider_profile_id gets 422.
    no_profile = client.post("/api/v1/settings/structured-output/test", json={"model_id": cli_only["id"]})
    assert no_profile.status_code == 422
    assert no_profile.json()["errors"][0]["loc"] == ["body", "model_id"]

    # 4. Successful diagnostic probe returns 200 with ok=True, effective_mode, tokens, latency_ms, and 0 UsageRecords.
    async def ok_probe(**_kwargs: Any) -> ModelResponse:
        return _probe_json_response({"status": "ok", "echo": "ready"}, prompt_tokens=94, completion_tokens=18)

    monkeypatch.setattr(structured_output, "acompletion", ok_probe)
    ok_resp = client.post("/api/v1/settings/structured-output/test", json={"model_id": model["id"]})
    assert ok_resp.status_code == 200
    ok_body = ok_resp.json()
    assert ok_body["ok"] is True
    assert ok_body["provider"] == "gemini"
    assert ok_body["model_identifier"] == "gemini-2.5-flash"
    assert ok_body["effective_mode"] == "json"
    assert ok_body["input_tokens"] == 94
    assert ok_body["output_tokens"] == 18
    assert isinstance(ok_body["latency_ms"], int) and ok_body["latency_ms"] >= 0
    assert ok_body["error"] is None

    # 5. Provider failure returns 200 with ok=False, redacts secret token from error, and writes 0 UsageRecords.
    async def failing_probe(**kwargs: Any) -> ModelResponse:
        raise RuntimeError(f"Authentication failed for key={kwargs['api_key']}")

    monkeypatch.setattr(structured_output, "acompletion", failing_probe)
    fail_resp = client.post("/api/v1/settings/structured-output/test", json={"model_id": model["id"]})
    assert fail_resp.status_code == 200
    fail_body = fail_resp.json()
    assert fail_body["ok"] is False
    assert fail_body["provider"] == "gemini"
    assert fail_body["model_identifier"] == "gemini-2.5-flash"
    assert fail_body["effective_mode"] == "json"
    assert isinstance(fail_body["latency_ms"], int) and fail_body["latency_ms"] >= 0
    assert fail_body["error"] is not None
    assert secret_token not in fail_body["error"]
    assert "***" in fail_body["error"]

    import asyncio

    assert asyncio.run(_count_usage_records()) == 0
