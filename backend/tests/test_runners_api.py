"""AD-140: the current user's machines on /runner, and their `max_parallel` (D6, D8, D12, D14)."""

import time
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Epic, EpicStatus, Project, RunnerRepoStat
from app.services.connection_manager import manager
from app.schemas.ws_messages import MIN_RUNNER_PROTOCOL_VERSION, RUNNER_PROTOCOL_VERSION
from tests.conftest import (
    finish_discover_turn,
    issue_token,
    machine_online,
    make_idea,
    make_project,
    register_runner,
    run_db,
    runner_online,
    sync_runner,
)
from tests.test_slot_queue import _dispatches, _project, _running, _status, _waiting


def _mine(client: TestClient) -> list[dict[str, Any]]:
    response = client.get("/api/v1/runners/me")
    assert response.status_code == 200, response.text
    runners: list[dict[str, Any]] = response.json()["runners"]
    return runners


def test_without_a_machine_the_list_is_empty(client: TestClient) -> None:
    assert _mine(client) == []


def test_an_online_machine_shows_its_name_projects_limit_and_jobs(client: TestClient) -> None:
    project = make_project(client, name="Demo")
    with runner_online(client, project, "laptop da Ana"):
        [runner] = _mine(client)
    assert runner["name"] == "laptop da Ana"
    assert runner["online"] is True
    # `id` and `name` are the original contract; the consolidated fields are additive (D7).
    assert [(p["id"], p["name"]) for p in runner["projects"]] == [(project["id"], "Demo")]
    assert runner["max_parallel"] == 2
    assert runner["active_jobs"] == 0
    assert runner["last_seen_at"] is not None


def test_the_machine_stays_listed_offline_with_its_last_contact(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project):
        pass
    [runner] = _mine(client)
    assert runner["online"] is False
    assert runner["last_seen_at"] is not None
    # The projects it reported last time are still shown.
    assert [p["id"] for p in runner["projects"]] == [project["id"]]
    assert runner["active_jobs"] == 0


def test_a_silent_session_is_offline_past_the_heartbeat_timeout(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project):
        [conn] = manager.runners_for(uuid.UUID(project["id"]))
        # Last message 31 s ago: the monitor has not dropped it yet, but it is no longer online (D14).
        conn.last_seen = time.monotonic() - 31
        [runner] = _mine(client)
        assert runner["online"] is False


def test_running_jobs_count_against_the_limit(client: TestClient) -> None:
    project = _project(client, 2)
    with runner_online(client, project) as ws:
        _running(client, ws, project["id"])
        [runner] = _mine(client)
    assert runner["active_jobs"] == 1


def test_another_users_machines_are_never_listed(client: TestClient, login_as: Any) -> None:
    project = make_project(client)
    other, _ = login_as()
    token = issue_token(other)["token"]
    with runner_online(client, project), machine_online(other, token, "pc do Bruno", sync=False):
        assert [r["name"] for r in _mine(client)] == ["dev-laptop"]
        assert [r["name"] for r in _mine(other)] == ["pc do Bruno"]


@pytest.mark.parametrize("value", [1, 8])
def test_the_limit_accepts_one_to_eight(client: TestClient, value: int) -> None:
    project = make_project(client)
    with runner_online(client, project):
        pass
    [runner] = _mine(client)
    response = client.patch(f"/api/v1/runners/{runner['id']}", json={"max_parallel": value})
    assert response.status_code == 200, response.text
    assert response.json()["max_parallel"] == value
    assert _mine(client)[0]["max_parallel"] == value


@pytest.mark.parametrize("value", [0, 9])
def test_the_limit_refuses_values_outside_one_to_eight(client: TestClient, value: int) -> None:
    project = make_project(client)
    with runner_online(client, project):
        pass
    [runner] = _mine(client)
    response = client.patch(f"/api/v1/runners/{runner['id']}", json={"max_parallel": value})
    assert response.status_code == 422
    assert _mine(client)[0]["max_parallel"] == 2


def test_another_users_machine_is_not_found(client: TestClient, login_as: Any) -> None:
    project = make_project(client)
    with runner_online(client, project):
        pass
    [runner] = _mine(client)
    other, _ = login_as()
    assert other.patch(f"/api/v1/runners/{runner['id']}", json={"max_parallel": 4}).status_code == 404
    assert client.patch(f"/api/v1/runners/{uuid.uuid4()}", json={"max_parallel": 4}).status_code == 404
    assert _mine(client)[0]["max_parallel"] == 2


def test_the_machine_follows_the_new_limit_without_reconnecting_and_the_queue_drains(client: TestClient) -> None:
    project = _project(client, 1)
    with runner_online(client, project) as ws:
        _running(client, ws, project["id"])
        waiting = _waiting(client, ws, project["id"], "Second")
        [runner] = _mine(client)

        response = client.patch(f"/api/v1/runners/{runner['id']}", json={"max_parallel": 2})
        assert response.status_code == 200, response.text

        received = sync_runner(ws)
        assert received[0] == {"type": "RUNNER_CONFIG", "max_parallel": 2}
        [dispatch] = _dispatches(received)
        assert dispatch["task_id"] == waiting["id"]
        assert _status(client, waiting) == "running"
        assert response.json()["active_jobs"] == 2


def test_the_owner_rescans_the_machine_and_it_verifies_the_served_projects(client: TestClient) -> None:
    """D5 (epic 2866c246): "Verificar agora" on the machine sends the projects it serves, to measure them."""
    project = make_project(client)
    with runner_online(client, project) as ws:
        [runner] = _mine(client)
        response = client.post(f"/api/v1/runners/{runner['id']}/rescan")
        assert response.status_code == 202, response.text
        assert (response.json()["id"], response.json()["online"]) == (runner["id"], True)
        assert sync_runner(ws) == [
            {
                "type": "RUNNER_RESCAN",
                "projects": [],
                "repositories": [
                    {
                        "project_id": project["id"],
                        "repository_id": project["repositories"][0]["id"],
                        "repo_url": project["repo_url"],
                    }
                ],
            }
        ]


def test_rescan_of_an_offline_or_unknown_machine_is_refused(client: TestClient) -> None:
    project = make_project(client)
    assert client.post(f"/api/v1/runners/{uuid.uuid4()}/rescan").status_code == 404
    with runner_online(client, project):
        [runner] = _mine(client)
    response = client.post(f"/api/v1/runners/{runner['id']}/rescan")
    assert response.status_code == 409 and response.json()["code"] == "runner_offline"


def test_another_users_machine_cannot_be_rescanned(client: TestClient, login_as: Any) -> None:
    """RNF-02: nothing reaches another user's machine."""
    make_project(client)
    other, _ = login_as()
    token = issue_token(other)["token"]
    with machine_online(other, token, "theirs", sync=False) as ws:
        [theirs] = other.get("/api/v1/runners/me").json()["runners"]
        response = client.post(f"/api/v1/runners/{theirs['id']}/rescan")
        assert response.status_code == 403 and response.json()["code"] == "forbidden"
        assert sync_runner(ws) == []


# ---------- consolidated disk and activity view (D7) ----------


def _age_project(project_id: str) -> None:
    """Moves the project's own activity far back, so a fallback is distinguishable from `last_used_at`."""

    async def work(session: AsyncSession) -> None:
        row = await session.get(Project, uuid.UUID(project_id))
        assert row is not None
        row.updated_at = datetime(2020, 1, 1, tzinfo=UTC)

    run_db(work)


def test_a_machine_shows_disk_git_and_protocol_for_each_clone(client: TestClient) -> None:
    project = make_project(client, name="Demo")
    with runner_online(client, project) as ws:
        ws.send_json(
            {
                "type": "REPO_STATS",
                "repository_id": project["repositories"][0]["id"],
                "size_bytes": 5000,
                "worktrees_size_bytes": 2000,
                "measured_at": "2026-11-17T12:00:00Z",
                "dirty": True,
                "branch": "feature/x",
                "path": "/home/dev/code/design-system",
            }
        )
        sync_runner(ws)
        [runner] = _mine(client)
        assert runner["protocol_version"] == RUNNER_PROTOCOL_VERSION
        assert runner["total_size_bytes"] == 5000
        assert runner["removed_projects"] == []
        [entry] = runner["projects"]
        assert (entry["id"], entry["name"]) == (project["id"], "Demo")
        assert entry["repo_name"] == "acme/demo"
        # The real folder measured by the runner, not `<root>/<repo>` (#256).
        assert entry["path"] == "/home/dev/code/design-system"
        assert (entry["size_bytes"], entry["worktrees_size_bytes"]) == (5000, 2000)
        assert entry["measured_at"].startswith("2026-11-17T12:00:00")
        assert (entry["dirty"], entry["branch"], entry["off_default_branch"]) == (True, "feature/x", True)
        assert entry["can_delete"] is True
        assert entry["last_activity_at"] is not None

    # Offline the last measurement stays visible, but only a live v11 session may delete (D7).
    [offline] = _mine(client)
    assert offline["protocol_version"] is None
    assert offline["projects"][0]["size_bytes"] == 5000
    assert offline["projects"][0]["can_delete"] is False


def test_can_delete_requires_protocol_eleven(client: TestClient) -> None:
    """A machine recorded below v11 cannot be asked to delete its clone (min is 19 now)."""
    project = make_project(client)
    token = issue_token(client)["token"]
    with client.websocket_connect("/ws/runners") as ws:
        ws.send_json(
            {
                "type": "RUNNER_REGISTER",
                "token": token,
                "runner_name": "v10",
                "repos": ["acme/demo"],
                "harnesses": ["claude"],
                "protocol_version": MIN_RUNNER_PROTOCOL_VERSION,
            }
        )
        reply = ws.receive_json()
        assert reply["type"] == "RUNNER_REGISTERED"
        assert ws.receive_json()["type"] == "WORKTREE_SYNC"
        conn = manager.get_runner(uuid.UUID(str(reply["runner_id"])))
        assert conn is not None
        conn.protocol_version = 10
        [runner] = _mine(client)
        assert runner["protocol_version"] == 10
        assert runner["projects"][0]["can_delete"] is False
        assert project["id"] == runner["projects"][0]["id"]


def test_a_clone_removed_externally_is_listed_apart(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project):
        [runner] = _mine(client)
        when = datetime(2026, 12, 1, 10, 30, tzinfo=UTC)

        async def work(session: AsyncSession) -> None:
            repo_id = uuid.UUID(project["repositories"][0]["id"])
            stat = await session.get(RunnerRepoStat, (uuid.UUID(runner["id"]), repo_id))
            if stat is None:
                stat = RunnerRepoStat(runner_id=uuid.UUID(runner["id"]), repository_id=repo_id)
                session.add(stat)
            stat.removed_externally_at = when
            stat.removal_reason = "missing"
            stat.size_bytes = 900
            stat.worktrees_size_bytes = 100
            stat.clone_path = "/home/dev/code/design-system"

        run_db(work)
        [after] = _mine(client)
        # The removed clone is not counted as cloned nor as disk in use (D6, D7).
        assert after["projects"] == []
        assert after["total_size_bytes"] == 0
        [removed] = after["removed_projects"]
        assert (removed["id"], removed["name"]) == (project["id"], "Demo")
        assert removed["path"] == "/home/dev/code/design-system"
        assert removed["removed_externally_at"].startswith("2026-12-01T10:30:00")
        assert removed["removal_reason"] == "missing"


def test_finishing_a_card_job_records_the_last_activity(client: TestClient) -> None:
    project = _project(client, 1)
    with runner_online(client, project) as ws:
        _age_project(project["id"])
        card, dispatch = _running(client, ws, project["id"])
        before = _mine(client)[0]["projects"][0]["last_activity_at"]
        assert before.startswith("2020-01-01")

        ws.send_json(
            {"type": "JOB_FINISHED", "task_id": card["id"], "job_id": dispatch["job_id"], "status": "success"}
        )
        sync_runner(ws)
        after = _mine(client)[0]["projects"][0]["last_activity_at"]
        assert after > before


def test_finishing_a_discover_turn_records_the_last_activity(client: TestClient) -> None:
    project = make_project(client)
    with runner_online(client, project) as runner:
        _age_project(project["id"])
        idea = make_idea(client, project["id"])
        assert runner.receive_json()["type"] == "DISCOVER_DISPATCH"
        finish_discover_turn(client, idea, {"type": "text", "text": "ok"}, runner=runner)
        activity = _mine(client)[0]["projects"][0]["last_activity_at"]
        assert not activity.startswith("2020-01-01")


def test_finishing_an_epic_job_records_the_last_activity(client: TestClient) -> None:
    project = make_project(client)
    epic_id, job_id = uuid.uuid4(), uuid.uuid4()
    with runner_online(client, project) as runner:
        _age_project(project["id"])

        async def work(session: AsyncSession) -> None:
            session.add(
                Epic(
                    id=epic_id,
                    project_id=uuid.UUID(project["id"]),
                    title="Epic",
                    status=EpicStatus.PREPARING,
                    job_id=job_id,
                    job_action="update_adrs",
                )
            )

        run_db(work)
        runner.send_json(
            {
                "type": "EPIC_FINISHED",
                "epic_id": str(epic_id),
                "job_id": str(job_id),
                "action": "update_adrs",
                "status": "success",
            }
        )
        sync_runner(runner)
        activity = _mine(client)[0]["projects"][0]["last_activity_at"]
        assert not activity.startswith("2020-01-01")


def test_consolidated_clones_do_not_double_count_shared_repo(client: TestClient) -> None:
    p1 = make_project(client, name="Alpha", repo_url="https://github.com/acme/shared.git")
    p2 = make_project(client, name="Beta", repo_url="https://github.com/acme/shared.git")
    with client.websocket_connect("/ws/runners") as ws:
        register_runner(ws, p1["runner_token"], "desktop", sync=False)
        ws.send_json({"type": "RUNNER_REPOS", "repos": ["acme/shared"]})
        ws.send_json(
            {
                "type": "REPO_STATS",
                "repository_id": p1["repositories"][0]["id"],
                "size_bytes": 4000,
                "worktrees_size_bytes": 500,
                "measured_at": "2026-11-17T12:00:00Z",
                "path": "/home/dev/code/shared",
            }
        )
        ws.send_json(
            {
                "type": "REPO_STATS",
                "repository_id": p2["repositories"][0]["id"],
                "size_bytes": 4000,
                "worktrees_size_bytes": 500,
                "measured_at": "2026-11-17T12:00:00Z",
                "path": "/home/dev/code/shared",
            }
        )
        sync_runner(ws)
        [runner] = _mine(client)
        assert runner["total_size_bytes"] == 4000
        assert len(runner["clones"]) == 1
        [clone] = runner["clones"]
        assert clone["repo_name"] == "acme/shared"
        assert clone["size_bytes"] == 4000
        assert {p["id"] for p in clone["projects"]} == {p1["id"], p2["id"]}
        assert runner["removed_clones"] == []
