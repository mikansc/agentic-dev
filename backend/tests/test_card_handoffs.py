"""REST API of card handoffs (feature 027, US3, contracts/rest-api.md)."""

from typing import Any

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CardHandoff, HandoffOrigin, TaskCard
from app.schemas.handoff import HandoffContent, HandoffRefs, parse_refs
from app.services import handoffs as handoff_service
from tests.conftest import get_user, run_db, set_card
from tests.test_handoff_dispatch import CONTENT, _setup

FLAGS = {"doing": {"handoff_produces": True}, "review": {"handoff_consumes": True}}


def _post(client: TestClient, card: dict[str, Any], column: str = "doing", **content: Any) -> Any:
    return client.post(
        f"/api/v1/cards/{card['id']}/handoffs", json={"column_key": column, "content": {**CONTENT, **content}}
    )


def test_empty_card_lists_producers_only(client: TestClient) -> None:
    _, card = _setup(client, FLAGS)
    data = client.get(f"/api/v1/cards/{card['id']}/handoffs").json()
    assert data == {"producers": [{"key": "doing", "name": "Doing"}], "columns": []}


def test_create_versions_and_list_them_newest_first(client: TestClient) -> None:
    _, card = _setup(client, FLAGS)
    first = _post(client, card)
    assert first.status_code == 201, first.text
    created = first.json()
    assert (created["version"], created["origin"], created["column_name"]) == (1, "human", "Doing")
    assert created["edited_by"]["id"] == str(get_user().id)
    assert created["agent_run_id"] is None
    second = _post(client, card, pending=[]).json()
    assert second["version"] == 2

    data = client.get(f"/api/v1/cards/{card['id']}/handoffs").json()
    [column] = data["columns"]
    assert column["column_key"] == "doing" and column["latest"]["version"] == 2
    assert column["latest"]["content"]["pending"] == []
    assert [v["version"] for v in column["versions"]] == [2, 1]
    assert {v["origin"] for v in column["versions"]} == {"human"}


def test_read_one_version(client: TestClient) -> None:
    _, card = _setup(client, FLAGS)
    _post(client, card)
    _post(client, card, summary="Second")
    old = client.get(f"/api/v1/cards/{card['id']}/handoffs/doing/1")
    assert old.status_code == 200 and old.json()["content"]["summary"] == CONTENT["summary"]
    missing = client.get(f"/api/v1/cards/{card['id']}/handoffs/doing/9")
    assert (missing.status_code, missing.json()["code"]) == (404, "handoff_not_found")


def test_running_card_refuses_edits(client: TestClient) -> None:
    _, card = _setup(client, FLAGS)
    set_card(card["id"], column="doing", status="running")
    response = _post(client, card)
    assert (response.status_code, response.json()["code"]) == (409, "card_running")


def test_only_active_producing_columns_take_versions(client: TestClient) -> None:
    _, card = _setup(client, FLAGS)
    for column in ("review", "nope"):
        response = _post(client, card, column)
        assert (response.status_code, response.json()["code"]) == (422, "handoff_column_not_producer")


def test_invalid_content_is_refused(client: TestClient) -> None:
    _, card = _setup(client, FLAGS)
    assert _post(client, card, summary="  ").status_code == 422
    assert _post(client, card, risks=[""]).status_code == 422
    response = client.post(
        f"/api/v1/cards/{card['id']}/handoffs", json={"column_key": "doing", "content": {"summary": "S"}}
    )
    assert response.status_code == 422


def test_human_version_unblocks_a_consumer_and_is_broadcast(client: TestClient) -> None:
    project, card = _setup(client, FLAGS)
    with client.websocket_connect(f"/ws/clients?project_id={project['id']}") as browser:
        assert _post(client, card).status_code == 201
        for _ in range(10):
            event = browser.receive_json()
            if event["type"] == "CARD_HANDOFF":
                break
    assert event == {"type": "CARD_HANDOFF", "card_id": card["id"], "column_key": "doing", "version": 1}


def test_unknown_card_is_not_found(client: TestClient) -> None:
    response = client.get("/api/v1/cards/00000000-0000-0000-0000-000000000000/handoffs")
    assert response.status_code == 404


REFS = {
    "files": [{"path": "src/a.py", "access": "changed", "change": "modified"}],
    "commits": [{"sha": "abcdef1"}],
    "pr_url": "https://github.com/a/b/pull/1",
    "checks": [{"name": "pytest", "result": "passed"}],
}


def _save(card_id: str, refs: HandoffRefs | None, status: str | None) -> uuid.UUID:
    async def work(session: AsyncSession) -> uuid.UUID:
        card = await session.get(TaskCard, uuid.UUID(card_id))
        assert card is not None
        saved = await handoff_service.create_version(
            session,
            card,
            "doing",
            HandoffContent.model_validate(CONTENT),
            origin=HandoffOrigin.AGENT,
            refs=refs,
            agent_refs_status=status,
        )
        return saved.id

    return run_db(work)


def _stored(handoff_id: uuid.UUID) -> tuple[object, str | None]:
    async def work(session: AsyncSession) -> tuple[object, str | None]:
        row = await session.get(CardHandoff, handoff_id)
        assert row is not None
        return row.refs, row.agent_refs_status

    return run_db(work)


def test_handoff_without_refs_reads_null(client: TestClient) -> None:
    _, card = _setup(client, FLAGS)
    assert _post(client, card).json()["refs"] is None
    latest = client.get(f"/api/v1/cards/{card['id']}/handoffs").json()["columns"][0]["latest"]
    assert latest["refs"] is None
    assert client.get(f"/api/v1/cards/{card['id']}/handoffs/doing/1").json()["refs"] is None


def test_refs_are_saved_and_read(client: TestClient) -> None:
    _, card = _setup(client, FLAGS)
    saved = _save(card["id"], parse_refs(REFS), "accepted")
    stored, status = _stored(saved)
    parsed = parse_refs(REFS)
    assert parsed is not None and stored == parsed.model_dump(mode="json")
    assert status == "accepted"
    read = client.get(f"/api/v1/cards/{card['id']}/handoffs/doing/1").json()
    assert read["refs"]["pr_url"] == REFS["pr_url"]
    assert read["refs"]["files"][0]["path"] == "src/a.py"
    assert "agent_refs_status" not in read


def test_empty_refs_are_stored_as_null(client: TestClient) -> None:
    _, card = _setup(client, FLAGS)
    saved = _save(card["id"], HandoffRefs(), "absent")
    assert _stored(saved) == (None, "absent")
    assert client.get(f"/api/v1/cards/{card['id']}/handoffs/doing/1").json()["refs"] is None


def test_dispatch_carries_refs(client: TestClient) -> None:
    _, card = _setup(client, FLAGS)
    with_refs = _save(card["id"], parse_refs(REFS), None)
    without = _save(card["id"], None, None)

    async def work(session: AsyncSession) -> tuple[HandoffRefs | None, HandoffRefs | None]:
        row = await session.get(TaskCard, uuid.UUID(card["id"]))
        assert row is not None
        a = await session.get(CardHandoff, with_refs)
        b = await session.get(CardHandoff, without)
        assert a is not None and b is not None
        return (await handoff_service.to_dispatch(session, row, a)).refs, (
            await handoff_service.to_dispatch(session, row, b)
        ).refs

    first, second = run_db(work)
    assert first is not None and first.pr_url == REFS["pr_url"]
    assert second is None


def test_valid_agent_refs_status_is_stored(client: TestClient) -> None:
    _, card = _setup(client, FLAGS)
    for status in ("accepted", "discarded", "absent", "recovered", None):
        assert _stored(_save(card["id"], None, status))[1] == status


def test_invalid_agent_refs_status_is_rejected(client: TestClient) -> None:
    _, card = _setup(client, FLAGS)
    for status in ("bogus", "", "ACCEPTED"):
        with pytest.raises(ValueError, match="agent_refs_status"):
            _save(card["id"], None, status)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("repo_url", "expected"),
    [
        ("https://github.com/a/b", "https://github.com/a/b/commit/abcdef1"),
        ("https://github.com/a/b.git/", "https://github.com/a/b/commit/abcdef1"),
        ("git@github.com:a/b.git", "https://github.com/a/b/commit/abcdef1"),
        ("ssh://git@github.com/a/b.git", "https://github.com/a/b/commit/abcdef1"),
        ("http://localhost:3000/a/b.git", "http://localhost:3000/a/b/commit/abcdef1"),
        ("/tmp/local/repo", None),
        ("", None),
        (None, None),
    ],
)
def test_commit_url_normalizes_repo_url(repo_url: str | None, expected: str | None) -> None:
    assert handoff_service.commit_url(repo_url, "abcdef1") == expected


def test_commit_read_carries_url_of_card_repository(client: TestClient) -> None:
    _, card = _setup(client, FLAGS)
    _save(card["id"], parse_refs(REFS), "accepted")
    read = client.get(f"/api/v1/cards/{card['id']}/handoffs/doing/1").json()
    [commit] = read["refs"]["commits"]
    assert commit["sha"] == "abcdef1"
    assert commit["url"].startswith("https://github.com/") and commit["url"].endswith("/commit/abcdef1")


def test_human_edit_inherits_refs_and_keeps_the_previous_version(client: TestClient) -> None:
    _, card = _setup(client, FLAGS)
    _save(card["id"], parse_refs(REFS), "accepted")
    created = _post(client, card, summary="Edited").json()
    assert (created["version"], created["origin"]) == (2, "human")
    assert created["refs"]["pr_url"] == REFS["pr_url"]
    assert created["refs"]["files"][0]["path"] == "src/a.py"
    assert [c["sha"] for c in created["refs"]["commits"]] == ["abcdef1"]
    previous = client.get(f"/api/v1/cards/{card['id']}/handoffs/doing/1").json()
    assert previous["content"]["summary"] == CONTENT["summary"] and previous["refs"]["pr_url"] == REFS["pr_url"]
    # The status of the agent's references does not travel to the human version.
    [(_, first_status), (_, second_status)] = [_stored_by_version(card["id"], v) for v in (1, 2)]
    assert (first_status, second_status) == ("accepted", None)
    third = _post(client, card, summary="Again").json()
    assert third["refs"]["pr_url"] == REFS["pr_url"]


def test_human_edit_without_refs_stays_without_refs(client: TestClient) -> None:
    _, card = _setup(client, FLAGS)
    assert _post(client, card).json()["refs"] is None
    assert _post(client, card, summary="Edited").json()["refs"] is None


def test_human_edit_inherits_only_from_the_same_column(client: TestClient) -> None:
    _, card = _setup(client, {"doing": {"handoff_produces": True}, "review": {"handoff_produces": True}})
    _save(card["id"], parse_refs(REFS), "accepted")
    assert _post(client, card, column="review").json()["refs"] is None


def _stored_by_version(card_id: str, version: int) -> tuple[object, str | None]:
    async def work(session: AsyncSession) -> tuple[object, str | None]:
        row = await session.scalar(
            select(CardHandoff).where(CardHandoff.card_id == uuid.UUID(card_id), CardHandoff.version == version)
        )
        assert row is not None
        return row.refs, row.agent_refs_status

    return run_db(work)


def test_refs_in_the_body_are_refused(client: TestClient) -> None:
    _, card = _setup(client, FLAGS)
    url = f"/api/v1/cards/{card['id']}/handoffs"
    bodies = [
        {"column_key": "doing", "content": CONTENT, "refs": REFS},
        {"column_key": "doing", "content": CONTENT, "refs": None},
        {"column_key": "doing", "content": {**CONTENT, "refs": REFS}},
    ]
    for body in bodies:
        response = client.post(url, json=body)
        assert response.status_code == 422, body
        data = response.json()
        assert data["code"] == "handoff_refs_read_only"
        assert data["detail"] == "As referências do handoff não são editáveis; a nova versão mantém as da versão anterior."
    assert client.get(url).json()["columns"] == []


def test_other_extra_content_fields_stay_ignored(client: TestClient) -> None:
    _, card = _setup(client, FLAGS)
    assert _post(client, card, extra="x").status_code == 201


def test_openapi_documents_the_refs_refusal(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    responses = schema["paths"]["/api/v1/cards/{card_id}/handoffs"]["post"]["responses"]
    assert "handoff_refs_read_only" in responses["422"]["description"]
