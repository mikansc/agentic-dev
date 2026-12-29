"""REST API of card handoffs (feature 027, US3, contracts/rest-api.md)."""

from typing import Any

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Agent, CardHandoff, HandoffOrigin, PipelineStep, TaskCard
from app.schemas.context_manifest import ContextManifest
from app.schemas.handoff import HandoffContent, HandoffRefs, parse_refs
from app.services import boards as board_service
from app.services import handoffs as handoff_service
from tests.conftest import get_user, run_db, set_card
from tests.test_handoff_dispatch import CONTENT, _setup

PRODUCERS = ("doing",)


def _post(client: TestClient, card: dict[str, Any], column: str = "doing", **content: Any) -> Any:
    return client.post(
        f"/api/v1/cards/{card['id']}/handoffs", json={"column_key": column, "content": {**CONTENT, **content}}
    )


def test_empty_card_lists_producers_only(client: TestClient) -> None:
    _, card = _setup(client, PRODUCERS)
    data = client.get(f"/api/v1/cards/{card['id']}/handoffs").json()
    assert data["agents"] == []
    assert [(p["key"], p["name"], p["agent_name"]) for p in data["producers"]] == [
        ("doing", "Doing", "doing-first"),
        ("doing", "Doing", "doing-second"),
    ]
    assert all(p["agent_id"] for p in data["producers"])


def test_create_versions_and_list_them_newest_first(client: TestClient) -> None:
    _, card = _setup(client, PRODUCERS)
    first = _post(client, card)
    assert first.status_code == 201, first.text
    created = first.json()
    assert (created["version"], created["origin"], created["column_name"]) == (1, "human", "Doing")
    assert created["edited_by"]["id"] == str(get_user().id)
    assert created["agent_run_id"] is None
    second = _post(client, card, pending=[]).json()
    assert second["version"] == 2

    data = client.get(f"/api/v1/cards/{card['id']}/handoffs").json()
    [column] = data["agents"]  # no attribution: grouped by column (D14)
    assert column["key"] == "column:doing" and column["column_key"] == "doing" and column["latest"]["version"] == 2
    assert column["latest"]["content"]["pending"] == []
    assert [v["version"] for v in column["versions"]] == [2, 1]
    assert {v["origin"] for v in column["versions"]} == {"human"}


def test_read_one_version(client: TestClient) -> None:
    _, card = _setup(client, PRODUCERS)
    _post(client, card)
    _post(client, card, summary="Second")
    old = client.get(f"/api/v1/cards/{card['id']}/handoffs/doing/1")
    assert old.status_code == 200 and old.json()["content"]["summary"] == CONTENT["summary"]
    missing = client.get(f"/api/v1/cards/{card['id']}/handoffs/doing/9")
    assert (missing.status_code, missing.json()["code"]) == (404, "handoff_not_found")


def test_running_card_refuses_edits(client: TestClient) -> None:
    _, card = _setup(client, PRODUCERS)
    set_card(card["id"], column="doing", status="running")
    response = _post(client, card)
    assert (response.status_code, response.json()["code"]) == (409, "card_running")


def test_only_active_producing_columns_take_versions(client: TestClient) -> None:
    _, card = _setup(client, PRODUCERS)
    for column in ("review", "nope"):
        response = _post(client, card, column)
        assert (response.status_code, response.json()["code"]) == (422, "handoff_column_not_producer")


def test_invalid_content_is_refused(client: TestClient) -> None:
    _, card = _setup(client, PRODUCERS)
    assert _post(client, card, summary="  ").status_code == 422
    assert _post(client, card, risks=[""]).status_code == 422
    response = client.post(
        f"/api/v1/cards/{card['id']}/handoffs", json={"column_key": "doing", "content": {"summary": "S"}}
    )
    assert response.status_code == 422


def test_human_version_unblocks_a_consumer_and_is_broadcast(client: TestClient) -> None:
    project, card = _setup(client, PRODUCERS)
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
    _, card = _setup(client, PRODUCERS)
    assert _post(client, card).json()["refs"] is None
    latest = client.get(f"/api/v1/cards/{card['id']}/handoffs").json()["agents"][0]["latest"]
    assert latest["refs"] is None
    assert client.get(f"/api/v1/cards/{card['id']}/handoffs/doing/1").json()["refs"] is None


def test_refs_are_saved_and_read(client: TestClient) -> None:
    _, card = _setup(client, PRODUCERS)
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
    _, card = _setup(client, PRODUCERS)
    saved = _save(card["id"], HandoffRefs(), "absent")
    assert _stored(saved) == (None, "absent")
    assert client.get(f"/api/v1/cards/{card['id']}/handoffs/doing/1").json()["refs"] is None


def test_dispatch_carries_refs(client: TestClient) -> None:
    _, card = _setup(client, PRODUCERS)
    _save(card["id"], parse_refs(REFS), None)

    async def dispatched(session: AsyncSession) -> HandoffRefs | None:
        row = await session.get(TaskCard, uuid.UUID(card["id"]))
        assert row is not None
        steps = await board_service.get_column_steps(session, row.board_id, "review")
        result = await handoff_service.compose_for_dispatch(session, row, steps)
        assert result is not None
        return result.handoff.refs

    first = run_db(dispatched)
    assert first is not None and first.pr_url == REFS["pr_url"]
    # The newest version of the producer is the one without references: the older ones do not leak into it.
    _save(card["id"], None, None)
    assert run_db(dispatched) is None


def test_valid_agent_refs_status_is_stored(client: TestClient) -> None:
    _, card = _setup(client, PRODUCERS)
    for status in ("accepted", "discarded", "absent", "recovered", None):
        assert _stored(_save(card["id"], None, status))[1] == status


def test_invalid_agent_refs_status_is_rejected(client: TestClient) -> None:
    _, card = _setup(client, PRODUCERS)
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
    _, card = _setup(client, PRODUCERS)
    _save(card["id"], parse_refs(REFS), "accepted")
    read = client.get(f"/api/v1/cards/{card['id']}/handoffs/doing/1").json()
    [commit] = read["refs"]["commits"]
    assert commit["sha"] == "abcdef1"
    assert commit["url"].startswith("https://github.com/") and commit["url"].endswith("/commit/abcdef1")


def test_human_edit_inherits_refs_and_keeps_the_previous_version(client: TestClient) -> None:
    _, card = _setup(client, PRODUCERS)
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
    _, card = _setup(client, PRODUCERS)
    assert _post(client, card).json()["refs"] is None
    assert _post(client, card, summary="Edited").json()["refs"] is None


def test_human_edit_inherits_only_from_the_same_column(client: TestClient) -> None:
    _, card = _setup(client, ("doing", "review"))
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
    _, card = _setup(client, PRODUCERS)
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
    assert client.get(url).json()["agents"] == []


def test_other_extra_content_fields_stay_ignored(client: TestClient) -> None:
    _, card = _setup(client, PRODUCERS)
    assert _post(client, card, extra="x").status_code == 201


def test_openapi_documents_the_refs_refusal(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    responses = schema["paths"]["/api/v1/cards/{card_id}/handoffs"]["post"]["responses"]
    assert "handoff_refs_read_only" in responses["422"]["description"]


# ---------- versions per agent (epic 04edd5a0, D3, D15) ----------


def _agent_version(card_id: str, column: str, agent_id: uuid.UUID, name: str, **content: Any) -> CardHandoff:
    async def work(session: AsyncSession) -> CardHandoff:
        card = await session.get(TaskCard, uuid.UUID(card_id))
        assert card is not None
        return await handoff_service.create_version(
            session,
            card,
            column,
            HandoffContent.model_validate({**CONTENT, **content}),
            origin=HandoffOrigin.AGENT,
            agent_id=agent_id,
            agent_name=name,
            agent_version=3,
            step_index=1,
            warnings=[{"code": "x", "detail": "y"}],
        )

    return run_db(work)


def test_seq_is_monotonic_per_card_across_columns_and_agents(client: TestClient) -> None:
    _, card = _setup(client, PRODUCERS)
    a, b = uuid.uuid4(), uuid.uuid4()
    rows = [
        _agent_version(card["id"], "doing", a, "A"),
        _agent_version(card["id"], "review", b, "B"),
        _agent_version(card["id"], "doing", a, "A"),
    ]
    assert [r.seq for r in rows] == [1, 2, 3]
    assert [r.version for r in rows] == [1, 1, 2]  # the legacy counter stays per column
    assert (rows[0].agent_id, rows[0].agent_name, rows[0].agent_version, rows[0].step_index) == (a, "A", 3, 1)
    assert rows[0].warnings == [{"code": "x", "detail": "y"}]


def test_latest_version_of_an_agent_is_the_highest_seq(client: TestClient) -> None:
    _, card = _setup(client, PRODUCERS)
    a, b = uuid.uuid4(), uuid.uuid4()
    _agent_version(card["id"], "doing", a, "A", summary="velha")
    _agent_version(card["id"], "doing", b, "B")
    newest = _agent_version(card["id"], "doing", a, "A", summary="nova")

    async def work(session: AsyncSession) -> CardHandoff | None:
        return await handoff_service.latest_for_agent(
            session, uuid.UUID(card["id"]), a, board_id=uuid.UUID(card["board_id"])
        )

    latest = run_db(work)
    assert latest is not None and latest.id == newest.id


def test_human_edit_takes_the_author_and_refs_of_the_agents_latest_version(client: TestClient) -> None:
    _, card = _setup(client, PRODUCERS)
    a = uuid.uuid4()
    saved = _agent_version(card["id"], "doing", a, "A")
    run_db(lambda session: _set_refs(session, saved.id))
    response = client.post(
        f"/api/v1/cards/{card['id']}/handoffs",
        json={"column_key": "doing", "content": CONTENT, "agent_id": str(a)},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert (body["origin"], body["agent_id"], body["agent_name"], body["agent_version"]) == ("human", str(a), "A", 3)
    assert body["seq"] == 2 and body["refs"]["pr_url"] == REFS["pr_url"]
    # Without `agent_id` the edit stays unattributed (column:<key>) rather than taking the agent's group (D14).
    again = _post(client, card).json()
    assert (again["agent_id"], again["seq"]) == (None, 3)


async def _set_refs(session: AsyncSession, handoff_id: uuid.UUID) -> None:
    row = await session.get(CardHandoff, handoff_id)
    assert row is not None
    row.refs = parse_refs(REFS).model_dump(mode="json")  # type: ignore[union-attr]
    await session.commit()


def _review_dispatch(card: dict[str, Any], manifest: dict[str, Any] | None = None) -> handoff_service.ComposedDispatch:
    """The context the first agent of `review` receives, optionally with `manifest` as its stored context manifest."""

    async def work(session: AsyncSession) -> handoff_service.ComposedDispatch | None:
        row = await session.get(TaskCard, uuid.UUID(card["id"]))
        assert row is not None
        steps = await board_service.get_column_steps(session, row.board_id, "review")
        if manifest is not None:
            steps[0].agent.context_manifest = manifest
        return await handoff_service.compose_for_dispatch(session, row, steps)

    result = run_db(work)
    assert result is not None
    return result


def _two_producers(card: dict[str, Any]) -> None:
    a, b = uuid.uuid4(), uuid.uuid4()
    _agent_version(card["id"], "doing", a, "A", decisions=["x"], risks=["ra"])
    _agent_version(card["id"], "doing", b, "B", decisions=["x", "y"], risks=["rb"])
    _agent_version(card["id"], "doing", a, "A", decisions=["z"], risks=["ra2"], summary="nova A")


def test_dispatch_with_the_default_manifest_reads_every_producer(client: TestClient) -> None:
    _, card = _setup(client, PRODUCERS)
    _two_producers(card)
    result = _review_dispatch(card)
    content = result.handoff.content
    # The stored default manifest reads `all_producers` (RF-02): the newest version of each producer takes part,
    # decisions add up without repeating, pending and risks come from the most recent producer.
    assert {s.agent_name for s in result.composed.sources} == {"A", "B"}
    assert "Built the login" in content.summary and "nova A" in content.summary
    assert (content.decisions, content.risks) == (["x", "y", "z"], ["ra2"])


def test_dispatch_of_a_manifest_reading_the_previous_step_takes_the_highest_seq(client: TestClient) -> None:
    _, card = _setup(client, PRODUCERS)
    _two_producers(card)
    manifest = ContextManifest.model_validate({"read": {"source": "previous_step"}}).model_dump(mode="json")
    result = _review_dispatch(card, manifest)
    content = result.handoff.content
    assert [s.agent_name for s in result.composed.sources] == ["A"]
    assert (content.summary, content.decisions, content.risks) == ("nova A", ["z"], ["ra2"])
    assert result.source_id == result.composed.sources[0].handoff_id


def test_version_saved_without_summary_can_be_read_and_composed(client: TestClient) -> None:
    _, card = _setup(client, PRODUCERS)
    partial = HandoffContent.model_validate({"decisions": ["d1"]}, context={"produce": {"decisions"}})

    async def save(session: AsyncSession) -> CardHandoff:
        row = await session.get(TaskCard, uuid.UUID(card["id"]))
        assert row is not None
        return await handoff_service.create_version(
            session, row, "doing", partial, origin=HandoffOrigin.AGENT, agent_id=uuid.uuid4(), agent_name="A"
        )

    run_db(save)

    listed = client.get(f"/api/v1/cards/{card['id']}/handoffs")
    assert listed.status_code == 200, listed.text
    latest_content = listed.json()["agents"][0]["latest"]["content"]
    assert latest_content["summary"] is None and latest_content["decisions"] == ["d1"]

    single = client.get(f"/api/v1/cards/{card['id']}/handoffs/doing/1")
    assert single.status_code == 200, single.text
    assert single.json()["content"]["summary"] is None and single.json()["content"]["decisions"] == ["d1"]

    async def compose(session: AsyncSession) -> handoff_service.ComposedDispatch | None:
        row = await session.get(TaskCard, uuid.UUID(card["id"]))
        assert row is not None
        steps = await board_service.get_column_steps(session, row.board_id, "review")
        return await handoff_service.compose_for_dispatch(session, row, steps)

    result = run_db(compose)
    assert result is not None
    assert result.handoff.content.summary == handoff_service.NO_SUMMARY
    assert result.handoff.content.decisions == ["d1"]


# ---------- tab by agent and manual edit (epic 04edd5a0, D13) ----------

MANIFEST = {
    "schema_version": 1,
    "produce": {"default_fields": ["summary", "decisions", "pending", "risks"], "extras": [{"key": "plan", "max_chars": 50}]},
}


def _agents(client: TestClient, card: dict[str, Any]) -> list[dict[str, Any]]:
    producers: list[dict[str, Any]] = client.get(f"/api/v1/cards/{card['id']}/handoffs").json()["producers"]
    return producers


def _declare_plan(agent_id: str) -> None:
    async def work(session: AsyncSession) -> None:
        agent = await session.get(Agent, uuid.UUID(agent_id))
        assert agent is not None
        agent.context_manifest = MANIFEST

    run_db(work)


def _producer_version(card_id: str, agent: dict[str, Any], **content: Any) -> uuid.UUID:
    async def work(session: AsyncSession) -> uuid.UUID:
        card = await session.get(TaskCard, uuid.UUID(card_id))
        assert card is not None
        saved = await handoff_service.create_version(
            session,
            card,
            agent["key"],
            HandoffContent.model_validate({**CONTENT, **content}),
            origin=HandoffOrigin.AGENT,
            agent_id=uuid.UUID(agent["agent_id"]),
            agent_name=agent["agent_name"],
            agent_version=3,
        )
        return saved.id

    return run_db(work)


def _edit(client: TestClient, card: dict[str, Any], agent: dict[str, Any], **content: Any) -> Any:
    return client.post(
        f"/api/v1/cards/{card['id']}/handoffs",
        json={"agent_id": agent["agent_id"], "content": {**CONTENT, **content}},
    )


def test_tab_groups_versions_by_agent_with_the_epoch_name(client: TestClient) -> None:
    _, card = _setup(client, PRODUCERS)
    first, second = _agents(client, card)
    _declare_plan(first["agent_id"])
    _producer_version(card["id"], first, extras={"plan": "Step 1"})
    _producer_version(card["id"], second)
    _producer_version(card["id"], first, summary="Again", extras={"plan": "Step 2"})

    groups = client.get(f"/api/v1/cards/{card['id']}/handoffs").json()["agents"]
    assert [g["agent_name"] for g in groups] == ["doing-first", "doing-second"]  # most recent first
    one = groups[0]
    assert one["agent_id"] == first["agent_id"] and one["column_name"] == "Doing"
    assert [v["seq"] for v in one["versions"]] == [3, 1]
    assert one["versions"][0]["agent_version"] == 3
    assert one["latest"]["content"]["extras"] == {"plan": "Step 2"}
    assert one["editable_extras"] == [{"key": "plan", "max_chars": 50, "declared": True}]
    assert groups[1]["editable_extras"] == []
    old = client.get(f"/api/v1/cards/{card['id']}/handoff-versions/1")
    assert old.status_code == 200 and old.json()["content"]["extras"] == {"plan": "Step 1"}
    assert client.get(f"/api/v1/cards/{card['id']}/handoff-versions/9").json()["code"] == "handoff_not_found"


def test_human_edit_creates_a_version_in_the_same_agent_with_extras(client: TestClient) -> None:
    _, card = _setup(client, PRODUCERS)
    first, second = _agents(client, card)
    _declare_plan(second["agent_id"])
    _producer_version(card["id"], first)
    _producer_version(card["id"], second, extras={"plan": "Step 1"})

    response = _edit(client, card, second, summary="Fixed", extras={"plan": "Step 1 fixed"})
    assert response.status_code == 201, response.text
    saved = response.json()
    assert (saved["origin"], saved["agent_id"], saved["agent_name"], saved["agent_version"]) == (
        "human",
        second["agent_id"],
        "doing-second",
        3,
    )
    assert saved["content"]["extras"] == {"plan": "Step 1 fixed"}
    groups = client.get(f"/api/v1/cards/{card['id']}/handoffs").json()["agents"]
    assert [len(g["versions"]) for g in groups] == [2, 1]
    assert groups[0]["agent_id"] == second["agent_id"] and groups[0]["latest"]["origin"] == "human"


def test_first_edit_of_an_agent_without_versions_uses_its_step_column(client: TestClient) -> None:
    _, card = _setup(client, PRODUCERS)
    first, _ = _agents(client, card)
    saved = _edit(client, card, first)
    assert saved.status_code == 201, saved.text
    body = saved.json()
    assert body["column_key"] == "doing" and body["agent_id"] == first["agent_id"]
    assert body["agent_name"] == first["agent_name"]
    assert body["agent_version"] == 1


@pytest.mark.parametrize("status", ["running", "queued", "waiting_slot", "waiting_clone"])
def test_edit_is_refused_while_the_card_is_not_stopped(client: TestClient, status: str) -> None:
    _, card = _setup(client, PRODUCERS)
    first, _ = _agents(client, card)
    set_card(card["id"], status=status)
    response = _edit(client, card, first)
    assert (response.status_code, response.json()["code"]) == (409, "card_running")


def test_edit_above_the_extra_ceiling_is_refused_not_cut(client: TestClient) -> None:
    _, card = _setup(client, PRODUCERS)
    first, _ = _agents(client, card)
    _declare_plan(first["agent_id"])
    _producer_version(card["id"], first, extras={"plan": "ok"})
    assert _edit(client, card, first, extras={"plan": "x" * 50}).status_code == 201
    over = _edit(client, card, first, extras={"plan": "x" * 51})
    assert (over.status_code, over.json()["code"]) == (422, "handoff_extra_too_long")
    versions = client.get(f"/api/v1/cards/{card['id']}/handoffs").json()["agents"][0]["versions"]
    assert len(versions) == 2  # the refused edit saved nothing


def test_edit_above_the_total_ceiling_is_refused(client: TestClient) -> None:
    _, card = _setup(client, PRODUCERS)
    first, _ = _agents(client, card)
    keys = [f"extra_{n}" for n in range(5)]
    _producer_version(card["id"], first, extras={k: "y" for k in keys})
    ok = _edit(client, card, first, extras={k: "y" * 4800 for k in keys})  # exactly the 24000 ceiling
    assert ok.status_code == 201, ok.text
    over = _edit(client, card, first, extras={**{k: "y" * 4800 for k in keys}, "extra_0": "y" * 4801})
    assert (over.status_code, over.json()["code"]) == (422, "handoff_extras_total_too_long")


def test_an_undeclared_extra_absent_from_the_latest_version_cannot_be_created(client: TestClient) -> None:
    _, card = _setup(client, PRODUCERS)
    first, _ = _agents(client, card)
    _producer_version(card["id"], first)
    response = _edit(client, card, first, extras={"new_one": "text"})
    assert (response.status_code, response.json()["code"]) == (422, "handoff_extra_not_editable")


def test_edit_keeps_the_references_read_only(client: TestClient) -> None:
    _, card = _setup(client, PRODUCERS)
    first, _ = _agents(client, card)
    response = client.post(
        f"/api/v1/cards/{card['id']}/handoffs",
        json={"agent_id": first["agent_id"], "content": CONTENT, "refs": REFS},
    )
    assert (response.status_code, response.json()["code"]) == (422, "handoff_refs_read_only")


def test_edit_needs_an_agent_or_a_column(client: TestClient) -> None:
    _, card = _setup(client, PRODUCERS)
    assert client.post(f"/api/v1/cards/{card['id']}/handoffs", json={"content": CONTENT}).status_code == 422


def test_editing_legacy_column_group_stays_unattributed_when_agent_version_exists(client: TestClient) -> None:
    _, card = _setup(client, PRODUCERS)
    first, _ = _agents(client, card)
    # 1. Legacy unattributed version in `doing` (group `column:doing`).
    legacy = _post(client, card, summary="Legacy v1")
    assert legacy.status_code == 201, legacy.text
    assert legacy.json()["agent_id"] is None
    # 2. Newer attributed version in the same column with refs.
    saved = _producer_version(card["id"], first, summary="Agent v1")
    run_db(lambda session: _set_refs(session, saved))
    # 3. Editing the legacy `column:doing` group sends agent_id=None and column_key="doing".
    edited = client.post(
        f"/api/v1/cards/{card['id']}/handoffs",
        json={"agent_id": None, "column_key": "doing", "content": {**CONTENT, "summary": "Legacy v2"}},
    )
    assert edited.status_code == 201, edited.text
    body = edited.json()
    assert body["agent_id"] is None
    assert body["agent_name"] is None
    assert body["agent_version"] is None
    assert body["refs"] is None
    groups = client.get(f"/api/v1/cards/{card['id']}/handoffs").json()["agents"]
    by_key = {g["key"]: g for g in groups}
    assert set(by_key) == {"column:doing", first["agent_id"]}
    assert [v["version"] for v in by_key["column:doing"]["versions"]] == [3, 1]
    assert [v["version"] for v in by_key[first["agent_id"]]["versions"]] == [2]


def test_handoff_versions_and_human_edits_are_isolated_by_board(client: TestClient) -> None:
    project, card = _setup(client, PRODUCERS)
    first, second = _agents(client, card)
    # Create a version with refs and an extra on the original board.
    saved = _producer_version(card["id"], first, summary="Old board", extras={"legacy_extra": "secret"})
    run_db(lambda session: _set_refs(session, saved))
    assert client.get(f"/api/v1/cards/{card['id']}/handoff-versions/1").status_code == 200

    # Create a second board in the same project and move the card to it.
    other = client.post(f"/api/v1/projects/{project['id']}/boards", json={"name": "Second", "prefix": "SEC"})
    assert other.status_code == 201, other.text
    other_board_id = other.json()["id"]

    async def enable_and_move(session: AsyncSession) -> None:
        row = await session.get(TaskCard, uuid.UUID(card["id"]))
        assert row is not None
        board_uuid = uuid.UUID(other_board_id)
        session.add(
            PipelineStep(
                project_id=row.project_id,
                board_id=board_uuid,
                scope="column",
                target="doing",
                position=0,
                agent_id=uuid.UUID(second["agent_id"]),
            )
        )
        row.board_id = board_uuid
        await session.commit()

    run_db(enable_and_move)

    # Reading the old board's version by seq must return 404.
    missing = client.get(f"/api/v1/cards/{card['id']}/handoff-versions/1")
    assert (missing.status_code, missing.json()["code"]) == (404, "handoff_not_found")

    # Editing on the new board must not inherit refs or extras from the old board.
    created = client.post(
        f"/api/v1/cards/{card['id']}/handoffs",
        json={"agent_id": first["agent_id"], "column_key": "doing", "content": {**CONTENT, "summary": "New board"}},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["refs"] is None
    assert body["content"].get("extras") in (None, {})
    assert body["seq"] == 2
    # Trying to inject the old board's undeclared extra must fail with 422.
    refused = client.post(
        f"/api/v1/cards/{card['id']}/handoffs",
        json={
            "agent_id": first["agent_id"],
            "column_key": "doing",
            "content": {**CONTENT, "extras": {"legacy_extra": "copied"}},
        },
    )
    assert (refused.status_code, refused.json()["code"]) == (422, "handoff_extra_not_editable")
