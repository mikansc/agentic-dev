"""Clone by the project settings (epic 3a00a718, D9, D11, D12): POST "Clonar", GET per machine, CLONE_STATE."""

from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import issue, issue_token, machine_online, make_project, register_runner, sync_runner


def _clones(client: TestClient, project: dict[str, Any]) -> list[dict[str, Any]]:
    response = client.get(f"/api/v1/projects/{project['id']}/clones")
    assert response.status_code == 200, response.text
    machines: list[dict[str, Any]] = response.json()["machines"]
    return machines


def _clone(client: TestClient, project: dict[str, Any], runner_id: str) -> Any:
    return client.post(f"/api/v1/projects/{project['id']}/clones/{runner_id}")


def _next_of(ws: Any, kind: str) -> dict[str, Any]:
    while (message := ws.receive_json())["type"] != kind:
        pass
    return dict(message)


def test_machine_without_the_clone_can_clone(client: TestClient) -> None:
    project = make_project(client)
    assert _clones(client, project) == []
    with machine_online(client, issue_token(client)["token"], "laptop", sync=False):
        [machine] = _clones(client, project)
        assert machine["runner_name"] == "laptop" and machine["online"] is True
        assert machine["path"] == "/home/dev/code/demo"
        assert (machine["cloned"], machine["clone"], machine["can_clone"]) == (False, None, True)
        assert (machine["size_bytes"], machine["worktrees_size_bytes"], machine["measured_at"]) == (None, None, None)
        assert (machine["removed_externally_at"], machine["removal_reason"]) == (None, None)
        assert (machine["dirty"], machine["branch"], machine["off_default_branch"]) == (None, None, False)


def test_clonar_sends_one_request_without_credentials_and_no_card(client: TestClient) -> None:
    project = make_project(client)
    token = issue_token(client)["token"]
    with client.websocket_connect("/ws/runners") as runner:
        runner_id = register_runner(runner, token, "laptop", sync=False)["runner_id"]
        with client.websocket_connect("/ws/clients") as browser:
            assert browser.receive_json()["type"] == "RUNNER_STATUS"
            response = _clone(client, project, runner_id)
            assert response.status_code == 202, response.text
            row = response.json()
            assert row["clone"]["status"] == "pending" and row["can_clone"] is False
            event = _next_of(browser, "CLONE_STATE")
            assert (event["project_id"], event["runner_id"]) == (project["id"], runner_id)
            assert event["machine"]["clone"]["id"] == row["clone"]["id"]

            # A second click while it runs: same request, no second CLONE_REQUEST (RF-21).
            again = _clone(client, project, runner_id)
            assert again.status_code == 202 and again.json()["clone"]["id"] == row["clone"]["id"]

        [request] = sync_runner(runner)
    assert request == {
        "type": "CLONE_REQUEST",
        "request_id": row["clone"]["id"],
        "project_id": project["id"],
        "repository_id": project["repositories"][0]["id"],
        "repo_url": project["repo_url"],
        "attempt": 1,
    }
    assert not any("token" in key for key in request)


def test_progress_result_and_size_reach_the_row(client: TestClient) -> None:
    project = make_project(client)
    token = issue_token(client)["token"]
    with client.websocket_connect("/ws/runners") as runner:
        runner_id = register_runner(runner, token, "laptop", sync=False)["runner_id"]
        with client.websocket_connect("/ws/clients") as browser:
            browser.receive_json()
            request_id = _clone(client, project, runner_id).json()["clone"]["id"]
            _next_of(browser, "CLONE_STATE")
            [_] = sync_runner(runner)
            base = {"request_id": request_id, "repository_id": project["repositories"][0]["id"]}

            runner.send_json({"type": "CLONE_PROGRESS", **base, "phase": "Receiving objects", "percent": 40})
            cloning = _next_of(browser, "CLONE_STATE")["machine"]
            assert cloning["clone"]["status"] == "cloning"
            assert (cloning["clone"]["phase"], cloning["clone"]["percent"]) == ("Receiving objects", 40)

            runner.send_json({"type": "RUNNER_REPOS", "repos": ["acme/demo"]})
            runner.send_json({"type": "CLONE_RESULT", **base, "status": "success", "cloned": True})
            done = _next_of(browser, "CLONE_STATE")["machine"]
            assert (done["cloned"], done["clone"]["status"], done["can_clone"]) == (True, "succeeded", False)

            runner.send_json(
                {
                    "type": "REPO_STATS",
                    "repository_id": project["repositories"][0]["id"],
                    "size_bytes": 5000,
                    "worktrees_size_bytes": 700,
                    "measured_at": "2026-11-17T12:00:00Z",
                }
            )
            sized = _next_of(browser, "CLONE_STATE")["machine"]
            assert sized["size_bytes"] == 5000 and sized["measured_at"].startswith("2026-11-17T12:00:00")
            assert sized["worktrees_size_bytes"] == 700
        [machine] = _clones(client, project)
        assert (machine["cloned"], machine["size_bytes"], machine["worktrees_size_bytes"]) == (True, 5000, 700)


def test_another_users_machine_is_forbidden_and_not_listed(client: TestClient, login_as: Any) -> None:
    project = make_project(client)
    _, other = login_as()
    _, other_token = issue(other.id, scope="runner")
    with client.websocket_connect("/ws/runners") as runner:
        runner_id = register_runner(runner, other_token, "theirs", sync=False)["runner_id"]
        assert _clones(client, project) == []
        response = _clone(client, project, runner_id)
        assert response.status_code == 403 and response.json()["code"] == "forbidden"
        assert sync_runner(runner) == []


def test_unknown_offline_and_cloned_machines_are_refused(client: TestClient) -> None:
    project = make_project(client)
    assert _clone(client, project, "00000000-0000-0000-0000-000000000000").status_code == 404

    token = issue_token(client)["token"]
    with client.websocket_connect("/ws/runners") as runner:
        runner_id = register_runner(runner, token, "laptop", sync=False)["runner_id"]
    offline = _clone(client, project, runner_id)
    assert offline.status_code == 409 and offline.json()["code"] == "runner_offline"
    [machine] = _clones(client, project)
    assert (machine["online"], machine["can_clone"]) == (False, False)

    with client.websocket_connect("/ws/runners") as serving:
        register_runner(serving, project["runner_token"], "desktop")
        desktop = next(m for m in _clones(client, project) if m["runner_name"] == "desktop")
        assert (desktop["cloned"], desktop["can_clone"]) == (True, False)
        cloned = _clone(client, project, desktop["runner_id"])
        assert cloned.status_code == 409 and cloned.json()["code"] == "already_cloned"


def _stats(runner: Any, project: dict[str, Any], **checkout: Any) -> None:
    runner.send_json(
        {
            "type": "REPO_STATS",
            "repository_id": project["repositories"][0]["id"],
            "size_bytes": 5000,
            "measured_at": "2026-11-17T12:00:00Z",
            **checkout,
        }
    )
    sync_runner(runner)


def test_the_measured_clone_path_is_exposed(client: TestClient) -> None:
    """#256: REPO_STATS carries the clone's real folder, which may differ from `<root>/<repo>`."""
    project = make_project(client)
    with client.websocket_connect("/ws/runners") as runner:
        register_runner(runner, project["runner_token"], "desktop")
        _stats(runner, project, path="/home/dev/code/design-system")
        [machine] = _clones(client, project)
        assert machine["path"] == "/home/dev/code/design-system"
        # A measurement without `path` (older runner) keeps the last real folder instead of the computed one.
        _stats(runner, project)
        [machine] = _clones(client, project)
        assert machine["path"] == "/home/dev/code/design-system"


def test_clone_with_local_changes_or_off_the_default_branch_is_flagged(client: TestClient) -> None:
    """RF-29, CA-15: informative only, from the checkout reported with the size."""
    project = make_project(client)
    with client.websocket_connect("/ws/runners") as runner:
        register_runner(runner, project["runner_token"], "desktop")
        _stats(runner, project, dirty=False, branch="main")
        [clean] = _clones(client, project)
        assert (clean["dirty"], clean["branch"], clean["off_default_branch"]) == (False, "main", False)

        _stats(runner, project, dirty=True, branch="main")
        [dirty] = _clones(client, project)
        assert (dirty["dirty"], dirty["off_default_branch"]) == (True, False)

        _stats(runner, project, dirty=False, branch="feature/x")
        [elsewhere] = _clones(client, project)
        assert (elsewhere["branch"], elsewhere["off_default_branch"]) == ("feature/x", True)

        # Detached HEAD: no branch, still off the default one.
        _stats(runner, project, dirty=False, branch=None)
        [detached] = _clones(client, project)
        assert (detached["branch"], detached["off_default_branch"]) == (None, True)

        # An older runner reports no checkout: nothing to warn about.
        _stats(runner, project)
        [unknown] = _clones(client, project)
        assert (unknown["dirty"], unknown["off_default_branch"]) == (None, False)


def test_worktrees_size_is_exposed_and_optional(client: TestClient) -> None:
    """v11 (epic 2866c246, D5): the worktrees share comes with the total; older runners leave it unknown."""
    project = make_project(client)
    with client.websocket_connect("/ws/runners") as runner:
        register_runner(runner, project["runner_token"], "desktop")
        _stats(runner, project, worktrees_size_bytes=300)
        [machine] = _clones(client, project)
        assert (machine["size_bytes"], machine["worktrees_size_bytes"]) == (5000, 300)

        _stats(runner, project)
        [older] = _clones(client, project)
        assert older["worktrees_size_bytes"] is None


def test_repository_scoped_clone_routes_and_unlinked_guard(client: TestClient) -> None:
    project = make_project(
        client,
        repositories=[
            {"alias": "backend", "repo_url": "https://github.com/acme/backend.git"},
            {"alias": "frontend", "repo_url": "https://github.com/acme/frontend.git"},
        ],
    )
    backend_repo = next(r for r in project["repositories"] if r["alias"] == "backend")
    frontend_repo = next(r for r in project["repositories"] if r["alias"] == "frontend")

    with client.websocket_connect("/ws/runners") as runner:
        runner_id = register_runner(runner, project["runner_token"], "laptop", sync=False)["runner_id"]
        runner.send_json({"type": "RUNNER_REPOS", "repos": ["acme/backend"]})
        sync_runner(runner)

        listing = client.get(f"/api/v1/projects/{project['id']}/clones")
        assert listing.status_code == 200, listing.text
        groups = listing.json()["repositories"]
        assert [g["label"] for g in groups] == ["backend", "frontend"]
        assert groups[0]["machines"][0]["cloned"] is True
        assert groups[1]["machines"][0]["cloned"] is False

        # Clone specific missing repository
        resp = client.post(f"/api/v1/projects/{project['id']}/repositories/{frontend_repo['id']}/clones/{runner_id}")
        assert resp.status_code == 202, resp.text
        assert resp.json()["clone"]["status"] == "pending"
        [req] = sync_runner(runner)
        assert req["type"] == "CLONE_REQUEST" and req["repository_id"] == frontend_repo["id"]

        # Rescan specific repository
        rescan = client.post(
            f"/api/v1/projects/{project['id']}/repositories/{backend_repo['id']}/clones/{runner_id}/rescan"
        )
        assert rescan.status_code == 202, rescan.text
        [scan_msg] = sync_runner(runner)
        assert scan_msg == {
            "type": "RUNNER_RESCAN",
            "projects": [],
            "repositories": [
                {
                    "project_id": project["id"],
                    "repository_id": backend_repo["id"],
                    "repo_url": backend_repo["repo_url"],
                }
            ],
        }

        # Unlink frontend repo -> 409 repository_unlinked
        unlink = client.delete(f"/api/v1/projects/{project['id']}/repositories/{frontend_repo['id']}")
        assert unlink.status_code == 204, unlink.text
        for method, path in [
            ("post", f"/api/v1/projects/{project['id']}/repositories/{frontend_repo['id']}/clones/{runner_id}"),
            ("post", f"/api/v1/projects/{project['id']}/repositories/{frontend_repo['id']}/clones/{runner_id}/rescan"),
            ("delete", f"/api/v1/projects/{project['id']}/repositories/{frontend_repo['id']}/clones/{runner_id}"),
        ]:
            blocked = getattr(client, method)(path)
            assert blocked.status_code == 409 and blocked.json()["code"] == "repository_unlinked"
