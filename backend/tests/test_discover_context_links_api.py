"""POST /ideas/{id}/links and DELETE /ideas/{id}/links/{link_id}: reference links of an awaiting idea
(epic a3d8de89, D2/D3/D5)."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import DiscoverIdea, DiscoverIdeaLink, IdeaKind, IdeaStatus
from tests.conftest import ADMIN_LOGIN, make_idea, make_project, run_db
from tests.test_discover_api import edit, error_code, register
from tests.test_websocket_protocol import receive_until


def add(client: TestClient, idea: dict[str, Any] | str, url: str, **extra: Any) -> Any:
    idea_id = idea if isinstance(idea, str) else idea["id"]
    return client.post(f"/api/v1/ideas/{idea_id}/links", json={"url": url, **extra})


def remove(client: TestClient, idea: dict[str, Any] | str, link_id: str) -> Any:
    idea_id = idea if isinstance(idea, str) else idea["id"]
    return client.delete(f"/api/v1/ideas/{idea_id}/links/{link_id}")


def read(client: TestClient, idea: dict[str, Any]) -> dict[str, Any]:
    body: dict[str, Any] = client.get(f"/api/v1/ideas/{idea['id']}").json()
    return body


def stored_links(idea_id: str) -> list[DiscoverIdeaLink]:
    async def work(session: AsyncSession) -> list[DiscoverIdeaLink]:
        rows = await session.scalars(
            select(DiscoverIdeaLink)
            .where(DiscoverIdeaLink.idea_id == uuid.UUID(idea_id))
            .order_by(DiscoverIdeaLink.created_at, DiscoverIdeaLink.id)
        )
        return list(rows)

    return run_db(work)


def test_a_link_with_title_and_description_enters_with_author_and_the_limit(client: TestClient) -> None:
    idea = register(client, make_project(client))

    response = add(
        client, idea, "https://exemplo.com/docs", title="Documentação", description="Guia de integração da API."
    )

    assert response.status_code == 201, response.text
    body = response.json()
    (link,) = body["context"]["links"]
    assert (link["url"], link["title"], link["description"]) == (
        "https://exemplo.com/docs",
        "Documentação",
        "Guia de integração da API.",
    )
    assert link["created_by"]["github_login"] == ADMIN_LOGIN
    assert body["context"]["limits"]["links"] == {"used": 1, "max": 10}
    assert body["context_revision"] == idea["context_revision"] + 1
    assert read(client, idea)["context"] == body["context"]
    assert [(s.url, s.url_key) for s in stored_links(idea["id"])] == [("https://exemplo.com/docs",) * 2]


def test_a_link_without_title_and_description_and_to_an_internal_system_is_accepted(client: TestClient) -> None:
    idea = register(client, make_project(client))

    for url in ("http://wiki.interno/produto", "http://localhost:3000/x", "http://10.0.0.7:8080"):
        response = add(client, idea, url)
        assert response.status_code == 201, response.text

    links = read(client, idea)["context"]["links"]
    assert [(link["url"], link["title"], link["description"]) for link in links] == [
        ("http://wiki.interno/produto", None, None),
        ("http://localhost:3000/x", None, None),
        ("http://10.0.0.7:8080", None, None),
    ]


def test_the_address_is_stripped_and_blank_title_and_description_are_stored_as_null(client: TestClient) -> None:
    idea = register(client, make_project(client))

    body = add(client, idea, "  HTTPS://Exemplo.COM/Ab  ", title="  ", description="").json()

    (link,) = body["context"]["links"]
    assert (link["url"], link["title"], link["description"]) == ("HTTPS://Exemplo.COM/Ab", None, None)
    (stored,) = stored_links(idea["id"])
    assert (stored.url, stored.url_key, stored.title, stored.description) == (
        "HTTPS://Exemplo.COM/Ab",
        "https://exemplo.com/Ab",
        None,
        None,
    )


@pytest.mark.parametrize(
    "payload",
    [
        {"url": ""},
        {"url": "   "},
        {"url": "ftp://exemplo.com/a"},
        {"url": "javascript:alert(1)"},
        {"url": "exemplo.com"},
        {"url": "https://"},
        {"url": "https://exemplo.com/a b"},
        {"url": "https://exemplo.com/" + "a" * 2048},
        {"url": "https://exemplo.com", "title": "t" * 121},
        {"url": "https://exemplo.com", "description": "d" * 301},
        {"url": "https://exemplo.com", "title": "a\u0000b"},
        {"url": "https://usuario:senha@wiki.interno/a"},
    ],
    ids=[
        "empty", "blank", "ftp", "javascript", "no_scheme", "no_host", "space", "too_long", "title", "description",
        "title_control", "credentials",
    ],
)
def test_an_invalid_link_is_a_422_with_its_reason_and_leaves_the_idea_unchanged(
    client: TestClient, payload: dict[str, Any]
) -> None:
    idea = register(client, make_project(client))
    before = read(client, idea)

    response = client.post(f"/api/v1/ideas/{idea['id']}/links", json=payload)

    assert response.status_code == 422, response.text
    assert error_code(response) == "link_invalid"
    assert response.json()["detail"]
    assert read(client, idea) == before
    assert stored_links(idea["id"]) == []


def test_a_repeated_address_is_a_422_ignoring_the_case_of_scheme_and_host_only(client: TestClient) -> None:
    idea = register(client, make_project(client))
    assert add(client, idea, "https://exemplo.com/Caminho").status_code == 201
    revision = read(client, idea)["context_revision"]

    same = add(client, idea, " HTTPS://EXEMPLO.com/Caminho ")
    other_path = add(client, idea, "https://exemplo.com/caminho")
    other_scheme = add(client, idea, "http://exemplo.com/Caminho")

    assert same.status_code == 422 and error_code(same) == "link_duplicate"
    assert other_path.status_code == 201 and other_scheme.status_code == 201
    assert len(stored_links(idea["id"])) == 3
    assert read(client, idea)["context_revision"] == revision + 2


def test_the_eleventh_link_is_a_409_telling_the_limit(client: TestClient) -> None:
    idea = register(client, make_project(client))
    for number in range(10):
        assert add(client, idea, f"https://exemplo.com/{number}").status_code == 201
    before = read(client, idea)

    response = add(client, idea, "https://exemplo.com/10")

    assert response.status_code == 409 and error_code(response) == "idea_context_limit"
    assert "10 links" in response.json()["detail"]
    assert before["context"]["limits"]["links"] == {"used": 10, "max": 10}
    assert read(client, idea) == before


def test_a_duplicate_with_the_context_full_is_reported_as_a_duplicate(client: TestClient) -> None:
    idea = register(client, make_project(client))
    for number in range(10):
        assert add(client, idea, f"https://exemplo.com/{number}").status_code == 201

    response = add(client, idea, "https://exemplo.com/3")

    assert response.status_code == 422 and error_code(response) == "link_duplicate"


def test_removing_a_link_frees_its_place_and_its_address(client: TestClient) -> None:
    idea = register(client, make_project(client))
    first = add(client, idea, "https://exemplo.com/a").json()
    add(client, idea, "https://exemplo.com/b")
    link_id = first["context"]["links"][0]["id"]
    revision = read(client, idea)["context_revision"]

    response = remove(client, idea, link_id)

    assert response.status_code == 200, response.text
    body = response.json()
    assert [link["url"] for link in body["context"]["links"]] == ["https://exemplo.com/b"]
    assert body["context"]["limits"]["links"] == {"used": 1, "max": 10}
    assert body["context_revision"] == revision + 1
    assert read(client, idea)["context"] == body["context"]
    assert add(client, idea, "https://exemplo.com/a").status_code == 201


def test_an_unknown_link_or_one_of_another_idea_is_404_and_changes_nothing(client: TestClient) -> None:
    project = make_project(client)
    idea, other = register(client, project), register(client, project)
    kept = add(client, other, "https://exemplo.com/a").json()["context"]["links"][0]["id"]
    before = read(client, idea)

    unknown = remove(client, idea, str(uuid.uuid4()))
    foreign = remove(client, idea, kept)

    assert unknown.status_code == 404 and foreign.status_code == 404
    assert read(client, idea) == before
    assert len(stored_links(other["id"])) == 1


def test_any_participant_can_remove_a_link_of_another_and_is_told_live(client: TestClient, login_as: Any) -> None:
    project = make_project(client)
    idea = register(client, project)
    link_id = add(client, idea, "https://exemplo.com/a").json()["context"]["links"][0]["id"]
    other, _ = login_as()

    with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
        assert browser.receive_json()["type"] == "RUNNER_STATUS"
        response = remove(other, idea, link_id)
        update = receive_until(browser, lambda m: m["type"] == "DISCOVER_UPDATED")

    assert response.status_code == 200, response.text
    assert update["idea_id"] == idea["id"]
    assert read(client, idea)["context"]["links"] == []


def test_adding_a_link_tells_the_other_participants_live(client: TestClient, login_as: Any) -> None:
    project = make_project(client)
    idea = register(client, project)
    other, _ = login_as()

    with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
        assert browser.receive_json()["type"] == "RUNNER_STATUS"
        response = add(other, idea, "https://exemplo.com/a")
        update = receive_until(browser, lambda m: m["type"] == "DISCOVER_UPDATED")

    assert response.status_code == 201, response.text
    assert update["idea_id"] == idea["id"]
    (seen,) = read(client, idea)["context"]["links"]
    assert seen["created_by"]["github_login"] != ADMIN_LOGIN


def test_the_attached_link_makes_a_stale_text_edit_fail(client: TestClient) -> None:
    idea = register(client, make_project(client))
    assert add(client, idea, "https://exemplo.com/a").status_code == 201

    stale = edit(client, idea, "Minha versão")

    assert stale.status_code == 409 and error_code(stale) == "idea_changed"


def test_an_idea_already_started_refuses_add_and_remove_and_keeps_its_links(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project)
    link_id = add(client, idea, "https://exemplo.com/a").json()["context"]["links"][0]["id"]

    async def start(session: AsyncSession) -> None:
        stored = await session.get(DiscoverIdea, uuid.UUID(idea["id"]))
        assert stored is not None
        stored.status = IdeaStatus.REFINING

    run_db(start)
    before = read(client, idea)

    added = add(client, idea, "https://exemplo.com/b")
    removed = remove(client, idea, link_id)

    assert added.status_code == 409 and error_code(added) == "idea_already_started"
    assert removed.status_code == 409 and error_code(removed) == "idea_already_started"
    assert [s.url for s in stored_links(idea["id"])] == ["https://exemplo.com/a"]
    assert read(client, idea) == before


def test_a_started_idea_without_links_refuses_a_link(client: TestClient) -> None:
    started = make_idea(client, make_project(client)["id"], "Em refinamento", dispatch=False)

    response = add(client, started, "https://exemplo.com/a")

    assert response.status_code == 409 and error_code(response) == "idea_already_started"
    assert stored_links(started["id"]) == []


def test_a_discarded_idea_refuses_links(client: TestClient) -> None:
    idea = register(client, make_project(client))
    link_id = add(client, idea, "https://exemplo.com/a").json()["context"]["links"][0]["id"]
    assert client.post(f"/api/v1/ideas/{idea['id']}/discard").status_code == 200

    added = add(client, idea, "https://exemplo.com/b")
    removed = remove(client, idea, link_id)

    assert added.status_code == 409 and error_code(added) == "idea_not_refining"
    assert removed.status_code == 409 and error_code(removed) == "idea_not_refining"


def test_a_technical_conversation_refuses_links(client: TestClient) -> None:
    idea = register(client, make_project(client))

    async def work(session: AsyncSession) -> None:
        stored = await session.get(DiscoverIdea, uuid.UUID(idea["id"]))
        assert stored is not None
        stored.kind = IdeaKind.TECHNICAL

    run_db(work)

    response = add(client, idea, "https://exemplo.com/a")

    assert response.status_code == 409 and error_code(response) == "technical_conversation"


def test_links_of_an_unknown_idea_are_404(client: TestClient) -> None:
    unknown = str(uuid.uuid4())

    assert add(client, unknown, "https://exemplo.com/a").status_code == 404
    assert remove(client, unknown, str(uuid.uuid4())).status_code == 404


def test_an_anonymous_request_is_refused(anonymous_client: TestClient) -> None:
    unknown = str(uuid.uuid4())

    assert add(anonymous_client, unknown, "https://exemplo.com/a").status_code == 401
    assert remove(anonymous_client, unknown, str(uuid.uuid4())).status_code == 401


@pytest.mark.parametrize(
    "payload",
    [{}, {"url": 5}, {"url": "https://exemplo.com", "extra": 1}, {"url": "https://exemplo.com", "title": "t" * 5001}],
    ids=["no_url", "not_text", "extra_field", "title_payload"],
)
def test_the_payload_guards_answer_422(client: TestClient, payload: dict[str, Any]) -> None:
    idea = register(client, make_project(client))

    response = client.post(f"/api/v1/ideas/{idea['id']}/links", json=payload)

    assert response.status_code == 422
    assert stored_links(idea["id"]) == []


def test_the_refusal_is_logged_with_its_code_and_never_with_the_address(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    idea = register(client, make_project(client))
    assert add(client, idea, "https://segredo.exemplo.com/token=abc123").status_code == 201

    with caplog.at_level("INFO", logger="app.services.discover"):
        add(client, idea, "ftp://segredo.exemplo.com/token=abc123")
        add(client, idea, "https://SEGREDO.exemplo.com/token=abc123")
        add(client, idea, "")

    lines = [r.getMessage() for r in caplog.records if "discover.context_rejected" in r.getMessage()]
    assert lines == [
        f"discover.context_rejected idea={idea['id']} kind=link code=link_invalid",
        f"discover.context_rejected idea={idea['id']} kind=link code=link_duplicate",
        f"discover.context_rejected idea={idea['id']} kind=link code=link_invalid",
    ]
    assert "segredo" not in caplog.text and "abc123" not in caplog.text


def test_the_product_never_opens_the_address(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    import socket

    def refuse(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("the address must not be resolved nor opened")

    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    idea = register(client, make_project(client))

    assert add(client, idea, "http://nao-resolve.invalid/x").status_code == 201
    assert read(client, idea)["context"]["links"][0]["url"] == "http://nao-resolve.invalid/x"
