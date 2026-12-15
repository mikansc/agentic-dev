"""REST API tests for personal notes (/api/v1/notes, epic bc12fa44, CA-01, CA-02, CA-06)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import NOTE_TEXT_MAX, Note
from tests.conftest import bearer, get_user, issue, make_project, run_db, user_with_login


def _set_updated_at(note_id: str, value: datetime) -> None:
    async def work(session: AsyncSession) -> None:
        note = await session.get(Note, uuid.UUID(note_id))
        assert note is not None
        note.updated_at = value

    run_db(work)


def test_create_and_get_note_with_and_without_project(client: TestClient) -> None:
    project = make_project(client)

    global_resp = client.post("/api/v1/notes", json={"text": "  Global idea  "})
    assert global_resp.status_code == 201
    global_note = global_resp.json()
    assert global_note["text"] == "Global idea"
    assert global_note["project_id"] is None
    assert global_note["status"] == "active"
    assert global_note["archived_at"] is None
    assert global_note["user_id"] == str(get_user().id)

    proj_resp = client.post(
        "/api/v1/notes",
        json={"text": "Project note", "project_id": project["id"]},
    )
    assert proj_resp.status_code == 201
    proj_note = proj_resp.json()
    assert proj_note["project_id"] == project["id"]

    detail = client.get(f"/api/v1/notes/{proj_note['id']}")
    assert detail.status_code == 200
    assert detail.json()["text"] == "Project note"


def test_create_and_patch_text_validation_and_max_length(client: TestClient) -> None:
    # Exact 20,000 characters succeeds.
    max_text = "a" * NOTE_TEXT_MAX
    created = client.post("/api/v1/notes", json={"text": f"  {max_text}  "})
    assert created.status_code == 201
    assert len(created.json()["text"]) == NOTE_TEXT_MAX
    note_id = created.json()["id"]

    for bad_text in ("", "   \n\t  ", "x" * (NOTE_TEXT_MAX + 1)):
        assert client.post("/api/v1/notes", json={"text": bad_text}).status_code == 422
        assert client.patch(f"/api/v1/notes/{note_id}", json={"text": bad_text}).status_code == 422

    # Unknown project returns 404.
    missing_pid = str(uuid.uuid4())
    assert client.post("/api/v1/notes", json={"text": "ok", "project_id": missing_pid}).status_code == 404
    assert client.patch(f"/api/v1/notes/{note_id}", json={"project_id": missing_pid}).status_code == 404


def test_patch_semantics_null_and_omitted_fields(client: TestClient) -> None:
    project = make_project(client)
    note = client.post(
        "/api/v1/notes",
        json={"text": "Initial", "project_id": project["id"]},
    ).json()
    note_id = note["id"]

    # Empty {} payload and text: null and extra fields are rejected with 422.
    assert client.patch(f"/api/v1/notes/{note_id}", json={}).status_code == 422
    assert client.patch(f"/api/v1/notes/{note_id}", json={"text": None}).status_code == 422
    assert client.patch(f"/api/v1/notes/{note_id}", json={"text": "ok", "extra": 1}).status_code == 422

    # Omitting project_id keeps the existing project_id.
    patched_text = client.patch(f"/api/v1/notes/{note_id}", json={"text": "  Updated  "})
    assert patched_text.status_code == 200
    assert patched_text.json()["text"] == "Updated"
    assert patched_text.json()["project_id"] == project["id"]

    # Explicit project_id: null unlinks the project while keeping text.
    unlinked = client.patch(f"/api/v1/notes/{note_id}", json={"project_id": None})
    assert unlinked.status_code == 200
    assert unlinked.json()["text"] == "Updated"
    assert unlinked.json()["project_id"] is None


def test_archive_and_reopen_are_idempotent_and_preserve_or_clear_archived_at(client: TestClient) -> None:
    note = client.post("/api/v1/notes", json={"text": "Lifecycle"}).json()
    note_id = note["id"]

    # Reopen on already active note is idempotent and preserves updated_at.
    reopen_noop = client.post(f"/api/v1/notes/{note_id}/reopen")
    assert reopen_noop.status_code == 200
    assert reopen_noop.json()["status"] == "active"
    assert reopen_noop.json()["updated_at"] == note["updated_at"]

    # Archive sets status=archived and archived_at, and removes from active list.
    archived_1 = client.post(f"/api/v1/notes/{note_id}/archive")
    assert archived_1.status_code == 200
    archived_data_1 = archived_1.json()
    assert archived_data_1["status"] == "archived"
    assert archived_data_1["archived_at"] is not None

    active_ids = [item["id"] for item in client.get("/api/v1/notes", params={"status": "active"}).json()["items"]]
    assert note_id not in active_ids
    archived_ids = [item["id"] for item in client.get("/api/v1/notes", params={"status": "archived"}).json()["items"]]
    assert note_id in archived_ids

    # Repeating archive preserves original archived_at and updated_at.
    archived_2 = client.post(f"/api/v1/notes/{note_id}/archive")
    assert archived_2.status_code == 200
    assert archived_2.json()["archived_at"] == archived_data_1["archived_at"]
    assert archived_2.json()["updated_at"] == archived_data_1["updated_at"]

    # Reopen restores status=active and clears archived_at.
    reopened = client.post(f"/api/v1/notes/{note_id}/reopen")
    assert reopened.status_code == 200
    assert reopened.json()["status"] == "active"
    assert reopened.json()["archived_at"] is None


def test_no_delete_endpoint_in_router_or_openapi(client: TestClient) -> None:
    note = client.post("/api/v1/notes", json={"text": "Permanent"}).json()
    assert client.delete(f"/api/v1/notes/{note['id']}").status_code == 405
    assert client.delete("/api/v1/notes").status_code == 405

    schema = client.get("/openapi.json").json()
    for path in ("/api/v1/notes", "/api/v1/notes/{note_id}"):
        methods = set(schema["paths"][path].keys())
        assert "delete" not in methods


def test_list_filters_pagination_and_ordering(client: TestClient) -> None:
    proj_a = make_project(client, name="ProjA", repo_url="https://github.com/acme/a")
    proj_b = make_project(client, name="ProjB", repo_url="https://github.com/acme/b")

    n_global = client.post("/api/v1/notes", json={"text": "Global"}).json()
    n_a = client.post("/api/v1/notes", json={"text": "In A", "project_id": proj_a["id"]}).json()
    n_b = client.post("/api/v1/notes", json={"text": "In B", "project_id": proj_b["id"]}).json()
    n_arch = client.post("/api/v1/notes", json={"text": "Archived A", "project_id": proj_a["id"]}).json()
    client.post(f"/api/v1/notes/{n_arch['id']}/archive")

    # Enforce deterministic timestamps to test updated_at DESC ordering.
    base = datetime(2026, 12, 1, 12, 0, 0, tzinfo=UTC)
    _set_updated_at(n_global["id"], base + timedelta(minutes=1))
    _set_updated_at(n_a["id"], base + timedelta(minutes=2))
    _set_updated_at(n_b["id"], base + timedelta(minutes=3))
    _set_updated_at(n_arch["id"], base + timedelta(minutes=4))

    # Default ordering: updated_at DESC.
    page1 = client.get("/api/v1/notes", params={"limit": 2, "offset": 0}).json()
    assert [i["id"] for i in page1["items"]] == [n_arch["id"], n_b["id"]]
    assert page1["next_offset"] == 2

    page2 = client.get("/api/v1/notes", params={"limit": 2, "offset": 2}).json()
    assert [i["id"] for i in page2["items"]] == [n_a["id"], n_global["id"]]
    assert page2["next_offset"] is None

    # Filter by project_id only.
    only_a = client.get("/api/v1/notes", params={"project_id": proj_a["id"]}).json()
    assert {i["id"] for i in only_a["items"]} == {n_a["id"], n_arch["id"]}

    # Filter by project_id + include_unassigned + status=active.
    a_plus_global = client.get(
        "/api/v1/notes",
        params={"project_id": proj_a["id"], "include_unassigned": True, "status": "active"},
    ).json()
    assert [i["id"] for i in a_plus_global["items"]] == [n_a["id"], n_global["id"]]

    # Filter unassigned_only=true.
    unassigned = client.get("/api/v1/notes", params={"unassigned_only": True}).json()
    assert [i["id"] for i in unassigned["items"]] == [n_global["id"]]

    # Invalid filter combinations return 422.
    assert (
        client.get("/api/v1/notes", params={"project_id": proj_a["id"], "unassigned_only": True}).status_code == 422
    )
    assert client.get("/api/v1/notes", params={"include_unassigned": True}).status_code == 422


@pytest.mark.parametrize("other_role", ["member", "admin"])
def test_strict_user_isolation_even_for_admin(client: TestClient, other_role: str) -> None:
    alice = user_with_login("alice", role="member")
    other = user_with_login(f"other_{other_role}", role=other_role)
    _, alice_token = issue(owner=alice.id, scope="write")
    _, other_token = issue(owner=other.id, scope="write")

    alice_note = client.post(
        "/api/v1/notes",
        json={"text": "Alice secret"},
        headers=bearer(alice_token),
    ).json()
    note_id = alice_note["id"]

    # Other user (including ADMIN) sees empty list and gets 404 on every endpoint.
    assert client.get("/api/v1/notes", headers=bearer(other_token)).json()["items"] == []
    assert client.get(f"/api/v1/notes/{note_id}", headers=bearer(other_token)).status_code == 404
    assert (
        client.patch(f"/api/v1/notes/{note_id}", json={"text": "Hacked"}, headers=bearer(other_token)).status_code
        == 404
    )
    assert client.post(f"/api/v1/notes/{note_id}/archive", headers=bearer(other_token)).status_code == 404
    assert client.post(f"/api/v1/notes/{note_id}/reopen", headers=bearer(other_token)).status_code == 404
