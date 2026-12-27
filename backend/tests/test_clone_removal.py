"""External removal of a clone (epic 2866c246, D6): RUNNER_REPOS / CLONE_MISSING leave a persistent warning."""

import uuid
from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import machine_online, make_project, register_runner, repo_slug, sync_runner

SLUG = "acme/demo"


def _machines(client: TestClient, project: dict[str, Any]) -> list[dict[str, Any]]:
    response = client.get(f"/api/v1/projects/{project['id']}/clones")
    assert response.status_code == 200, response.text
    machines: list[dict[str, Any]] = response.json()["machines"]
    return machines


def _machine(client: TestClient, project: dict[str, Any]) -> dict[str, Any]:
    [machine] = _machines(client, project)
    return machine


def _next_of(ws: Any, kind: str) -> dict[str, Any]:
    while (message := ws.receive_json())["type"] != kind:
        pass
    return dict(message)


def _stats(runner: Any, project: dict[str, Any]) -> None:
    runner.send_json(
        {
            "type": "REPO_STATS",
            "repository_id": project["repositories"][0]["id"],
            "size_bytes": 5000,
            "worktrees_size_bytes": 700,
            "measured_at": "2026-11-17T12:00:00Z",
            "dirty": True,
            "branch": "feature/x",
            "path": "/home/dev/code/design-system",
        }
    )
    sync_runner(runner)


def test_a_clone_removed_from_the_root_folder_leaves_a_warning(client: TestClient) -> None:
    project = make_project(client)
    with machine_online(client, project["runner_token"], "desktop") as runner:
        _stats(runner, project)
        with client.websocket_connect("/ws/clients") as browser:
            browser.receive_json()  # RUNNER_STATUS on connect
            runner.send_json({"type": "RUNNER_REPOS", "repos": []})
            sync_runner(runner)

            machine = _next_of(browser, "CLONE_STATE")["machine"]
            assert machine["cloned"] is False and machine["removal_reason"] == "missing"
            assert machine["removed_externally_at"] is not None
            # Nothing is there anymore: the last measurement is invalidated, not zeroed (#256).
            assert (machine["size_bytes"], machine["worktrees_size_bytes"]) == (None, None)
            assert (machine["dirty"], machine["branch"], machine["off_default_branch"]) == (None, None, False)
            # The time and the real folder of the last measurement still describe what was there.
            assert machine["measured_at"] is not None
            assert machine["path"] == "/home/dev/code/design-system"
        [row] = _machines(client, project)
        assert (row["cloned"], row["removal_reason"]) == (False, "missing")
    # The warning survives a reload with the machine offline (and its stored served set updated).
    [offline] = _machines(client, project)
    assert (offline["cloned"], offline["removal_reason"], offline["removed_externally_at"]) == (
        False,
        "missing",
        row["removed_externally_at"],
    )


def test_clone_missing_refines_the_reason_runner_repos_could_not_carry(client: TestClient) -> None:
    project = make_project(client)
    with machine_online(client, project["runner_token"], "desktop") as runner:
        runner.send_json({"type": "RUNNER_REPOS", "repos": []})
        sync_runner(runner)
        assert _machine(client, project)["removal_reason"] == "missing"

        repo_id = project["repositories"][0]["id"]
        runner.send_json({"type": "CLONE_MISSING", "repository_id": repo_id, "reason": "invalid_git"})
        sync_runner(runner)
        assert _machine(client, project)["removal_reason"] == "invalid_git"

        runner.send_json({"type": "CLONE_MISSING", "repository_id": repo_id, "reason": "origin_mismatch"})
        sync_runner(runner)
        assert _machine(client, project)["removal_reason"] == "origin_mismatch"
        assert _machine(client, project)["cloned"] is False


def test_a_rescan_without_the_clone_keeps_the_first_warning(client: TestClient) -> None:
    project = make_project(client)
    with machine_online(client, project["runner_token"], "desktop") as runner:
        runner.send_json({"type": "RUNNER_REPOS", "repos": []})
        sync_runner(runner)
        first = _machine(client, project)
        # RUNNER_REPOS only says it is gone; a later report does not reset when it was first seen (D6).
        runner.send_json({"type": "RUNNER_REPOS", "repos": []})
        sync_runner(runner)
        again = _machine(client, project)
        assert again["removal_reason"] == "missing"
        assert again["removed_externally_at"] == first["removed_externally_at"]


def test_the_warning_clears_when_the_clone_reappears(client: TestClient) -> None:
    project = make_project(client)
    with machine_online(client, project["runner_token"], "desktop", sync=False) as runner:
        runner.send_json({"type": "RUNNER_REPOS", "repos": []})
        sync_runner(runner)
        assert _machine(client, project)["removal_reason"] == "missing"

        # A new clone (or one made by hand) reaches the backend by RUNNER_REPOS, same path as RUNNER_RESCAN.
        runner.send_json({"type": "RUNNER_REPOS", "repos": [repo_slug(project["repo_url"])]})
        sync_runner(runner)
        cleared = _machine(client, project)
        assert (cleared["cloned"], cleared["removed_externally_at"], cleared["removal_reason"]) == (True, None, None)


def test_a_reconnect_with_the_clone_in_place_clears_the_warning(client: TestClient) -> None:
    project = make_project(client)
    with machine_online(client, project["runner_token"], "desktop") as runner:
        runner.send_json({"type": "RUNNER_REPOS", "repos": []})
        sync_runner(runner)
    assert _machine(client, project)["removal_reason"] == "missing"
    # The token still reports the project's repository on RUNNER_REGISTER: the clone is back.
    with machine_online(client, project["runner_token"], "desktop"):
        pass
    assert _machine(client, project)["removed_externally_at"] is None


def test_a_manual_deletion_is_not_an_external_removal(client: TestClient) -> None:
    project = make_project(client)
    runner_id: str
    with client.websocket_connect("/ws/runners") as runner:
        runner_id = register_runner(runner, project["runner_token"], "desktop")["runner_id"]
        deletion = (uuid.UUID(runner_id), uuid.UUID(project["repositories"][0]["id"]))
        from app.services.connection_manager import manager

        assert manager.begin_clone_deletion(*deletion) is True
        try:
            runner.send_json({"type": "RUNNER_REPOS", "repos": []})
            sync_runner(runner)
            row = _machine(client, project)
            assert (row["cloned"], row["removed_externally_at"], row["removal_reason"]) == (False, None, None)
        finally:
            manager.end_clone_deletion(*deletion)


def test_clone_missing_for_an_unknown_project_is_ignored(client: TestClient) -> None:
    project = make_project(client)
    with machine_online(client, project["runner_token"], "desktop") as runner:
        unknown = str(uuid.uuid4())
        runner.send_json({"type": "CLONE_MISSING", "project_id": unknown, "reason": "missing"})
        sync_runner(runner)
        assert _machine(client, project)["removed_externally_at"] is None
