"""GET and DELETE /ideas/{id}/files/{file_id}: reading and removing a file of the context (epic a3d8de89, D3)."""

import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db
from app.models import DiscoverIdea, IdeaKind, IdeaStatus
from tests.conftest import ADMIN_LOGIN, make_project, run_db
from tests.test_discover_api import edit, error_code, register
from tests.test_discover_context_api import attach, read, stored_files
from tests.test_websocket_protocol import receive_until


def file_url(idea: dict[str, Any] | str, file_id: str) -> str:
    idea_id = idea if isinstance(idea, str) else idea["id"]
    return f"/api/v1/ideas/{idea_id}/files/{file_id}"


def idea_with_files(client: TestClient, *files: tuple[str, str]) -> tuple[dict[str, Any], list[str]]:
    idea = register(client, make_project(client))
    response = attach(client, idea, *files)
    assert response.status_code == 200, response.text
    return idea, [f["id"] for f in response.json()["idea"]["context"]["files"]]


def set_status(idea_id: str, status: IdeaStatus) -> None:
    async def work(session: AsyncSession) -> None:
        stored = await session.get(DiscoverIdea, uuid.UUID(idea_id))
        assert stored is not None
        stored.status = status

    run_db(work)


# ---------- GET ----------


def test_get_returns_the_content_with_the_metadata_of_the_listing(client: TestClient) -> None:
    idea, (file_id,) = idea_with_files(client, ("notas.md", "# Título\n\nOlá"))

    response = client.get(file_url(idea, file_id))

    assert response.status_code == 200, response.text
    listed = read(client, idea)["context"]["files"][0]
    assert response.json() == {**listed, "content": "# Título\n\nOlá"}
    assert response.json()["created_by"]["github_login"] == ADMIN_LOGIN


@pytest.mark.parametrize(
    "status", [IdeaStatus.REFINING, IdeaStatus.CLOSED, IdeaStatus.DISCARDED], ids=["refining", "closed", "discarded"]
)
def test_get_works_at_every_stage_of_the_idea(client: TestClient, status: IdeaStatus) -> None:
    idea, (file_id,) = idea_with_files(client, ("a.md", "texto"))
    set_status(idea["id"], status)

    response = client.get(file_url(idea, file_id))

    assert response.status_code == 200 and response.json()["content"] == "texto"


def test_get_is_open_to_another_participant(client: TestClient, login_as: Any) -> None:
    idea, (file_id,) = idea_with_files(client, ("a.md", "texto"))
    other, _ = login_as()

    assert other.get(file_url(idea, file_id)).json()["content"] == "texto"


def test_get_of_a_file_of_another_idea_is_404(client: TestClient) -> None:
    project = make_project(client)
    first = register(client, project)
    second = register(client, project)
    file_id = attach(client, first, ("a.md", "x")).json()["idea"]["context"]["files"][0]["id"]

    assert client.get(file_url(second, file_id)).status_code == 404


@pytest.mark.parametrize("known_idea", [True, False], ids=["unknown_file", "unknown_idea"])
def test_get_of_something_unknown_is_404(client: TestClient, known_idea: bool) -> None:
    idea = register(client, make_project(client))
    target = idea["id"] if known_idea else str(uuid.uuid4())

    assert client.get(file_url(target, str(uuid.uuid4()))).status_code == 404


def test_get_with_a_malformed_id_is_422(client: TestClient) -> None:
    idea = register(client, make_project(client))

    assert client.get(file_url(idea, "nao-e-uuid")).status_code == 422


def test_get_by_an_anonymous_request_is_refused(anonymous_client: TestClient) -> None:
    assert anonymous_client.get(file_url(str(uuid.uuid4()), str(uuid.uuid4()))).status_code == 401


def test_get_does_not_log_the_name_or_the_content(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    idea, (file_id,) = idea_with_files(client, ("segredo-confidencial.md", "conteudo-secreto"))

    with caplog.at_level("DEBUG"):
        assert client.get(file_url(idea, file_id)).status_code == 200

    assert "segredo-confidencial" not in caplog.text and "conteudo-secreto" not in caplog.text


# ---------- DELETE ----------


def test_delete_removes_the_file_frees_the_limits_and_bumps_the_revision(client: TestClient) -> None:
    idea, (keep_id, drop_id) = idea_with_files(client, ("a.md", "um"), ("b.md", "dois"))
    before = read(client, idea)

    response = client.delete(file_url(idea, drop_id))

    assert response.status_code == 200, response.text
    body = response.json()
    assert [f["id"] for f in body["context"]["files"]] == [keep_id]
    assert body["context"]["limits"] == {
        "files": {"used": 1, "max": 5},
        "chars": {"used": 2, "max": 200_000},
        "links": {"used": 0, "max": 10},
    }
    assert body["context_revision"] == before["context_revision"] + 1
    reread = read(client, idea)
    assert (reread["context"], reread["context_revision"]) == (body["context"], body["context_revision"])
    assert [f.name for f in stored_files(idea["id"])] == ["a.md"]
    assert client.get(file_url(idea, drop_id)).status_code == 404


def test_the_room_freed_takes_a_file_that_did_not_fit(client: TestClient) -> None:
    idea, ids = idea_with_files(client, *[(f"f{i}.md", "x") for i in range(5)])
    assert attach(client, idea, ("sexto.md", "x")).json()["rejected"][0]["code"] == "idea_context_limit"

    assert client.delete(file_url(idea, ids[0])).status_code == 200

    assert attach(client, idea, ("sexto.md", "x")).json()["rejected"] == []


def test_the_name_of_a_deleted_file_can_be_attached_again(client: TestClient) -> None:
    idea, (file_id,) = idea_with_files(client, ("a.md", "x"))
    assert client.delete(file_url(idea, file_id)).status_code == 200

    assert attach(client, idea, ("a.md", "y")).json()["rejected"] == []


def test_deleting_twice_is_404_and_leaves_the_revision_alone(client: TestClient) -> None:
    idea, (file_id,) = idea_with_files(client, ("a.md", "x"))
    assert client.delete(file_url(idea, file_id)).status_code == 200
    revision = read(client, idea)["context_revision"]

    response = client.delete(file_url(idea, file_id))

    assert response.status_code == 404
    assert read(client, idea)["context_revision"] == revision


def test_delete_of_a_file_of_another_idea_is_404_and_keeps_the_file(client: TestClient) -> None:
    project = make_project(client)
    first = register(client, project)
    second = register(client, project)
    file_id = attach(client, first, ("a.md", "x")).json()["idea"]["context"]["files"][0]["id"]

    assert client.delete(file_url(second, file_id)).status_code == 404
    assert [f.name for f in stored_files(first["id"])] == ["a.md"]


def test_delete_makes_a_stale_text_edit_fail(client: TestClient) -> None:
    idea, (file_id,) = idea_with_files(client, ("a.md", "x"))
    stale_revision = read(client, idea)["context_revision"]
    assert client.delete(file_url(idea, file_id)).status_code == 200

    stale = edit(client, idea, "Minha versão", stale_revision)

    assert stale.status_code == 409 and error_code(stale) == "idea_changed"


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (IdeaStatus.REFINING, "idea_already_started"),
        (IdeaStatus.CLOSED, "idea_already_started"),
        (IdeaStatus.DISCARDED, "idea_not_refining"),
    ],
    ids=["refining", "closed", "discarded"],
)
def test_delete_after_the_start_is_409_and_keeps_the_file(client: TestClient, status: IdeaStatus, code: str) -> None:
    idea, (file_id,) = idea_with_files(client, ("a.md", "x"))
    revision = read(client, idea)["context_revision"]
    set_status(idea["id"], status)

    response = client.delete(file_url(idea, file_id))

    assert response.status_code == 409 and error_code(response) == code
    assert [f.name for f in stored_files(idea["id"])] == ["a.md"]
    assert read(client, idea)["context_revision"] == revision


def test_delete_on_a_technical_conversation_is_409(client: TestClient) -> None:
    idea, (file_id,) = idea_with_files(client, ("a.md", "x"))

    async def work(session: AsyncSession) -> None:
        stored = await session.get(DiscoverIdea, uuid.UUID(idea["id"]))
        assert stored is not None
        stored.kind = IdeaKind.TECHNICAL

    run_db(work)

    response = client.delete(file_url(idea, file_id))

    assert response.status_code == 409 and error_code(response) == "technical_conversation"


def test_a_started_idea_is_checked_before_the_file_is_looked_up(client: TestClient) -> None:
    idea = register(client, make_project(client))
    set_status(idea["id"], IdeaStatus.REFINING)

    response = client.delete(file_url(idea, str(uuid.uuid4())))

    assert response.status_code == 409 and error_code(response) == "idea_already_started"


def test_delete_of_an_unknown_idea_is_404(client: TestClient) -> None:
    assert client.delete(file_url(str(uuid.uuid4()), str(uuid.uuid4()))).status_code == 404


def test_delete_by_an_anonymous_request_is_refused(anonymous_client: TestClient) -> None:
    assert anonymous_client.delete(file_url(str(uuid.uuid4()), str(uuid.uuid4()))).status_code == 401


def test_another_participant_may_delete_and_the_browser_is_told(client: TestClient, login_as: Any) -> None:
    idea, (file_id,) = idea_with_files(client, ("a.md", "x"))
    other, _ = login_as()
    project_id = client.get(f"/api/v1/ideas/{idea['id']}").json()["project_id"]

    with client.websocket_connect(f"/ws/clients?project_id={project_id}") as browser:
        assert browser.receive_json()["type"] == "RUNNER_STATUS"
        response = other.delete(file_url(idea, file_id))
        update = receive_until(browser, lambda m: m["type"] == "DISCOVER_UPDATED")

    assert response.status_code == 200, response.text
    assert update["idea_id"] == idea["id"]
    assert read(client, idea)["context"]["files"] == []


def test_a_refused_delete_broadcasts_nothing(client: TestClient) -> None:
    idea, (file_id,) = idea_with_files(client, ("a.md", "x"))
    project_id = read(client, idea)["project_id"]
    set_status(idea["id"], IdeaStatus.REFINING)

    with client.websocket_connect(f"/ws/clients?project_id={project_id}") as browser:
        assert browser.receive_json()["type"] == "RUNNER_STATUS"
        assert client.delete(file_url(idea, file_id)).status_code == 409
        # Sentinel: another idea of the same project broadcasts with its own id, so a broadcast of the refused
        # delete (carrying the first idea's id) would be received before it.
        sentinel = register(client, {"id": project_id})
        first = receive_until(browser, lambda m: m["type"] == "DISCOVER_UPDATED")

    assert first["idea_id"] == sentinel["id"] != idea["id"]
    assert [f["id"] for f in read(client, idea)["context"]["files"]] == [file_id]


def test_the_delete_is_logged_with_the_ids_only(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    idea, (file_id,) = idea_with_files(client, ("segredo-confidencial.md", "conteudo-secreto"))

    with caplog.at_level("INFO", logger="app.services.discover"):
        assert client.delete(file_url(idea, file_id)).status_code == 200

    lines = [r.getMessage() for r in caplog.records if "discover.context_file_deleted" in r.getMessage()]
    assert lines == [f"discover.context_file_deleted idea={idea['id']} file={file_id}"]
    assert "segredo-confidencial" not in caplog.text and "conteudo-secreto" not in caplog.text


@pytest.fixture
def sql_log() -> Iterator[list[str]]:
    statements: list[str] = []
    assert db.engine is not None
    engine = db.engine.sync_engine

    def record(_conn: Any, _cursor: Any, statement: str, *_rest: Any) -> None:
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        yield statements
    finally:
        event.remove(engine, "before_cursor_execute", record)


def test_delete_never_reads_the_content_of_the_file(client: TestClient, sql_log: list[str]) -> None:
    idea, (file_id,) = idea_with_files(client, ("a.md", "texto-do-arquivo"))
    sql_log.clear()

    response = client.delete(file_url(idea, file_id))

    assert response.status_code == 200 and "texto-do-arquivo" not in response.text
    assert not any(s.lstrip().upper().startswith("SELECT") and "discover_idea_files.content" in s for s in sql_log)
