"""POST /ideas/{id}/files: Markdown files attached to an awaiting idea (epic a3d8de89, D2/D3/D4/D5)."""

import json
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from app.core.database import db
from app.models import DiscoverIdea, DiscoverIdeaFile, IdeaKind, IdeaStatus
from tests.conftest import ADMIN_LOGIN, make_idea, make_project, run_db
from tests.test_discover_api import edit, error_code, register
from tests.test_websocket_protocol import receive_until

LIMITS_EMPTY = {
    "files": {"used": 0, "max": 5},
    "chars": {"used": 0, "max": 200_000},
    "links": {"used": 0, "max": 10},
}


def attach(client: TestClient, idea: dict[str, Any] | str, *files: tuple[str, str]) -> Any:
    idea_id = idea if isinstance(idea, str) else idea["id"]
    return client.post(
        f"/api/v1/ideas/{idea_id}/files", json={"files": [{"name": name, "content": content} for name, content in files]}
    )


def read(client: TestClient, idea: dict[str, Any]) -> dict[str, Any]:
    body: dict[str, Any] = client.get(f"/api/v1/ideas/{idea['id']}").json()
    return body


def stored_files(idea_id: str) -> list[DiscoverIdeaFile]:
    async def work(session: AsyncSession) -> list[DiscoverIdeaFile]:
        rows = await session.scalars(
            select(DiscoverIdeaFile)
            .options(undefer(DiscoverIdeaFile.content))
            .where(DiscoverIdeaFile.idea_id == uuid.UUID(idea_id))
            .order_by(DiscoverIdeaFile.created_at)
        )
        return list(rows)

    return run_db(work)


def test_three_valid_files_enter_with_name_size_author_and_the_limits(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project)

    response = attach(client, idea, ("a.md", "# A"), ("b.markdown", "Olá, mundo"), ("c.MD", "😀"))

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["rejected"] == []
    context = body["idea"]["context"]
    assert [(f["name"], f["char_count"], f["byte_size"]) for f in context["files"]] == [
        ("a.md", 3, 3),
        ("b.markdown", 10, 11),
        ("c.MD", 1, 4),
    ]
    assert {f["created_by"]["github_login"] for f in context["files"]} == {ADMIN_LOGIN}
    assert all("content" not in f for f in context["files"])
    assert context["limits"] == {**LIMITS_EMPTY, "files": {"used": 3, "max": 5}, "chars": {"used": 14, "max": 200_000}}
    assert body["idea"]["context_revision"] == idea["context_revision"] + 1
    assert read(client, idea)["context"] == context
    assert [f.content for f in stored_files(idea["id"])] == ["# A", "Olá, mundo", "😀"]


def test_a_valid_md_enters_next_to_a_pdf_that_is_refused_with_its_reason(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project)

    response = attach(client, idea, ("ok.md", "Texto"), ("manual.pdf", "%PDF-1.7"))

    assert response.status_code == 200, response.text
    body = response.json()
    assert [f["name"] for f in body["idea"]["context"]["files"]] == ["ok.md"]
    assert body["rejected"] == [
        {
            "name": "manual.pdf",
            "code": "file_format",
            "message": "Só arquivos Markdown (.md ou .markdown) com nome de até 255 caracteres, sem caracteres de controle, são aceitos",
        }
    ]
    assert body["idea"]["context_revision"] == idea["context_revision"] + 1


def test_the_bom_is_removed_from_what_is_stored(client: TestClient) -> None:
    idea = register(client, make_project(client))

    body = attach(client, idea, ("bom.md", "﻿# Título")).json()

    assert body["idea"]["context"]["files"][0]["char_count"] == 8
    assert [f.content for f in stored_files(idea["id"])] == ["# Título"]


@pytest.mark.parametrize(
    ("file", "code"),
    [
        (("notas.txt", "Texto"), "file_format"),
        (("vazio.md", " \n\t "), "file_empty"),
        (("binario.md", "abc\u0000def"), "file_unreadable"),
        (("Existente.MD", "Outro texto"), "file_duplicate"),
    ],
    ids=["format", "empty", "unreadable", "duplicate_ignoring_case"],
)
def test_a_refused_file_leaves_the_idea_unchanged(client: TestClient, file: tuple[str, str], code: str) -> None:
    idea = register(client, make_project(client))
    assert attach(client, idea, ("existente.md", "Texto")).status_code == 200
    before = read(client, idea)

    response = attach(client, idea, file)

    assert response.status_code == 200, response.text
    assert [(r["name"], r["code"]) for r in response.json()["rejected"]] == [(file[0], code)]
    assert read(client, idea) == before
    assert response.json()["idea"] == before


def post_raw(client: TestClient, idea: dict[str, Any], *files: tuple[str, str]) -> Any:
    """The JSON escaped by hand: the test client would encode it as UTF-8, which an isolated surrogate is not."""
    body = json.dumps({"files": [{"name": name, "content": content} for name, content in files]})
    return client.post(f"/api/v1/ideas/{idea['id']}/files", content=body, headers={"Content-Type": "application/json"})


@pytest.mark.parametrize("name", ["a\u0000.md", "a\u001f.md", "a\u0085.md"], ids=["nul", "c0", "c1"])
def test_a_name_with_control_characters_is_refused_and_the_valid_file_still_enters(
    client: TestClient, name: str
) -> None:
    idea = register(client, make_project(client))

    response = post_raw(client, idea, (name, "Texto"), ("ok.md", "Texto"))

    assert response.status_code == 200, response.text
    assert [(r["name"], r["code"]) for r in response.json()["rejected"]] == [(name, "file_format")]
    assert [f["name"] for f in response.json()["idea"]["context"]["files"]] == ["ok.md"]
    assert [f.name for f in stored_files(idea["id"])] == ["ok.md"]


def test_a_name_with_an_isolated_surrogate_is_a_422_of_the_payload_never_a_500(client: TestClient) -> None:
    idea = register(client, make_project(client))
    before = read(client, idea)

    response = post_raw(client, idea, ("\ud800.md", "Texto"), ("ok.md", "Texto"))

    assert response.status_code == 422, response.text
    assert read(client, idea) == before
    assert stored_files(idea["id"]) == []


def test_the_sixth_file_is_refused_telling_how_many_files_fit(client: TestClient) -> None:
    idea = register(client, make_project(client))
    for i in range(5):
        assert attach(client, idea, (f"f{i}.md", "x")).status_code == 200

    response = attach(client, idea, ("sexto.md", "x"))

    assert response.json()["rejected"] == [
        {
            "name": "sexto.md",
            "code": "idea_context_limit",
            "message": "O contexto já tem 5 arquivos, o máximo: não cabe mais nenhum",
        }
    ]
    assert response.json()["idea"]["context"]["limits"]["files"] == {"used": 5, "max": 5}


def test_a_file_that_exceeds_the_characters_left_is_refused_telling_how_many_fit(client: TestClient) -> None:
    idea = register(client, make_project(client))
    assert attach(client, idea, ("a.md", "a" * 150_000)).status_code == 200

    response = attach(client, idea, ("b.md", "b" * 50_001), ("c.md", "c" * 50_000))

    body = response.json()
    assert body["rejected"] == [
        {
            "name": "b.md",
            "code": "idea_context_limit",
            "message": "O arquivo tem 50.001 caracteres e o contexto só comporta mais 50.000 (máximo de 200.000)",
        }
    ]
    assert [f["name"] for f in body["idea"]["context"]["files"]] == ["a.md", "c.md"]
    assert body["idea"]["context"]["limits"]["chars"] == {"used": 200_000, "max": 200_000}


def test_the_batch_keeps_the_order_and_counts_what_it_accepted(client: TestClient) -> None:
    idea = register(client, make_project(client))

    body = attach(client, idea, ("a.md", "um"), ("A.md", "dois"), ("b.md", "três"), ("c.md", "")).json()

    assert [f["name"] for f in body["idea"]["context"]["files"]] == ["a.md", "b.md"]
    assert [(r["name"], r["code"]) for r in body["rejected"]] == [("A.md", "file_duplicate"), ("c.md", "file_empty")]
    assert body["idea"]["context_revision"] == idea["context_revision"] + 1  # one bump for the request


def test_nothing_accepted_changes_nothing_and_broadcasts_nothing(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project)
    before = read(client, idea)

    with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
        assert browser.receive_json()["type"] == "RUNNER_STATUS"
        response = attach(client, idea, ("a.pdf", "x"))
        probe = edit(client, idea, "Texto novo", before["context_revision"])  # next event on the socket
        update = receive_until(browser, lambda m: m["type"] == "DISCOVER_UPDATED")

    assert response.status_code == 200 and response.json()["idea"] == before
    assert probe.status_code == 200  # the revision was not bumped by the refused batch
    assert update["idea_id"] == idea["id"]
    assert read(client, idea)["initial_text"] == "Texto novo"


def test_another_participant_sees_the_same_context_and_is_told_live(client: TestClient, login_as: Any) -> None:
    project = make_project(client)
    idea = register(client, project)
    other, _ = login_as()

    with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
        assert browser.receive_json()["type"] == "RUNNER_STATUS"
        response = attach(other, idea, ("notas.md", "Texto"))
        update = receive_until(browser, lambda m: m["type"] == "DISCOVER_UPDATED")

    assert response.status_code == 200, response.text
    assert update["idea_id"] == idea["id"]
    seen = read(client, idea)["context"]["files"]
    assert [f["name"] for f in seen] == ["notas.md"]
    assert seen[0]["created_by"]["id"] == response.json()["idea"]["context"]["files"][0]["created_by"]["id"]
    assert seen[0]["created_by"]["github_login"] != ADMIN_LOGIN


def test_the_attached_context_makes_a_stale_text_edit_fail(client: TestClient) -> None:
    idea = register(client, make_project(client))
    assert attach(client, idea, ("a.md", "x")).status_code == 200

    stale = edit(client, idea, "Minha versão")

    assert stale.status_code == 409 and error_code(stale) == "idea_changed"


def test_an_idea_already_started_refuses_files_and_stays_unchanged(client: TestClient) -> None:
    project = make_project(client)
    started = make_idea(client, project["id"], "Em refinamento", dispatch=False)

    response = attach(client, started, ("a.md", "x"))

    assert response.status_code == 409 and error_code(response) == "idea_already_started"
    assert stored_files(started["id"]) == []
    assert read(client, started)["context_revision"] == started["context_revision"]


def test_a_closed_idea_refuses_files_as_already_started(client: TestClient) -> None:
    project = make_project(client)
    idea = register(client, project)

    async def work(session: AsyncSession) -> None:
        stored = await session.get(DiscoverIdea, uuid.UUID(idea["id"]))
        assert stored is not None
        stored.status = IdeaStatus.CLOSED

    run_db(work)

    response = attach(client, idea, ("a.md", "x"))

    assert response.status_code == 409 and error_code(response) == "idea_already_started"


def test_a_discarded_idea_refuses_files(client: TestClient) -> None:
    idea = register(client, make_project(client))
    assert client.post(f"/api/v1/ideas/{idea['id']}/discard").status_code == 200

    response = attach(client, idea, ("a.md", "x"))

    assert response.status_code == 409 and error_code(response) == "idea_not_refining"


def test_a_technical_conversation_refuses_files(client: TestClient) -> None:
    idea = register(client, make_project(client))

    async def work(session: AsyncSession) -> None:
        stored = await session.get(DiscoverIdea, uuid.UUID(idea["id"]))
        assert stored is not None
        stored.kind = IdeaKind.TECHNICAL

    run_db(work)

    response = attach(client, idea, ("a.md", "x"))

    assert response.status_code == 409 and error_code(response) == "technical_conversation"


def test_files_of_an_unknown_idea_are_404(client: TestClient) -> None:
    assert attach(client, str(uuid.uuid4()), ("a.md", "x")).status_code == 404


def test_an_anonymous_request_is_refused(anonymous_client: TestClient) -> None:
    assert attach(anonymous_client, str(uuid.uuid4()), ("a.md", "x")).status_code == 401


@pytest.mark.parametrize(
    "payload",
    [
        {"files": []},
        {"files": [{"name": "a.md", "content": "x"}] * 21},
        {"files": [{"name": "a.md", "content": "x" * 1_000_001}]},
        {"files": [{"name": "a" * 1_001, "content": "x"}]},
        {"files": [{"name": "a.md"}]},
        {"files": [{"name": "a.md", "content": "x", "extra": 1}]},
        {},
    ],
    ids=["empty", "21_files", "content_over_1M", "name_over_1000", "missing_content", "extra_field", "no_files"],
)
def test_the_payload_guards_answer_422_without_echoing_the_content(client: TestClient, payload: dict[str, Any]) -> None:
    idea = register(client, make_project(client))

    response = client.post(f"/api/v1/ideas/{idea['id']}/files", json=payload)

    assert response.status_code == 422
    assert "xxxxxxxxxx" not in response.text and '"input"' not in response.text
    assert read(client, idea)["context_revision"] == idea["context_revision"]


def test_twenty_files_in_a_request_are_judged_one_by_one(client: TestClient) -> None:
    idea = register(client, make_project(client))

    response = attach(client, idea, *[(f"f{i}.md", "x") for i in range(20)])

    assert response.status_code == 200
    body = response.json()
    assert len(body["idea"]["context"]["files"]) == 5
    assert [r["code"] for r in body["rejected"]] == ["idea_context_limit"] * 15


def test_the_refusal_is_logged_without_the_name_or_the_content(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    idea = register(client, make_project(client))

    with caplog.at_level("INFO", logger="app.services.discover"):
        attach(client, idea, ("segredo-confidencial.pdf", "conteudo-secreto"), ("vazio.md", ""))

    lines = [r.getMessage() for r in caplog.records if "discover.context_rejected" in r.getMessage()]
    assert lines == [
        f"discover.context_rejected idea={idea['id']} kind=file code=file_format",
        f"discover.context_rejected idea={idea['id']} kind=file code=file_empty",
    ]
    assert "segredo-confidencial" not in caplog.text and "conteudo-secreto" not in caplog.text


def test_old_ideas_have_an_empty_context(client: TestClient) -> None:
    project = make_project(client)
    started = make_idea(client, project["id"], "Ideia anterior", dispatch=False)
    awaiting = register(client, project)

    for idea in (started, awaiting, read(client, awaiting)):
        assert read(client, idea)["context"] == {"files": [], "links": [], "limits": LIMITS_EMPTY}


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


def test_reading_the_idea_never_selects_the_content_of_the_files(client: TestClient, sql_log: list[str]) -> None:
    idea = register(client, make_project(client))
    assert attach(client, idea, ("a.md", "texto-do-arquivo")).status_code == 200
    sql_log.clear()

    response = client.get(f"/api/v1/ideas/{idea['id']}")

    assert response.status_code == 200
    assert "texto-do-arquivo" not in response.text and "content" not in response.json()["context"]["files"][0]
    file_queries = [s for s in sql_log if "discover_idea_files" in s]
    assert file_queries, "the files are read"
    assert not any("discover_idea_files.content" in s for s in file_queries)


def test_the_response_of_the_upload_does_not_carry_the_content_either(client: TestClient) -> None:
    idea = register(client, make_project(client))

    response = attach(client, idea, ("a.md", "texto-do-arquivo"))

    assert response.status_code == 200 and "texto-do-arquivo" not in response.text


def test_the_content_is_not_loaded_by_accident(client: TestClient) -> None:
    idea = register(client, make_project(client))
    assert attach(client, idea, ("a.md", "x")).status_code == 200

    async def work(session: AsyncSession) -> None:
        file = (await session.scalars(select(DiscoverIdeaFile))).one()
        with pytest.raises(Exception, match="content"):
            _ = file.content

    run_db(work)
