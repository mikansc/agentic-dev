"""Epic jobs on the runner (feature 029, US4): prepare, update_adrs and generate_cards on a real git repository
with a bare `origin` and the fake `gh` (tests/fixtures/fake_gh.py)."""

import asyncio
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from agentic_runner.discover_worktree import PlanningWorkspace, WorkspaceRepository, epic_workspace_path
from agentic_runner.executor import Executor, build_card_generation_prompt
from tests.test_fallback import fake_cli, fallback_of, order  # noqa: F401 - fake_cli is a fixture
from tests.conftest import PROJECT_ID, REPO_URL, FakeGh, Recorder, epic_job, git, steps

BRANCH = "epic/e-1-auth"
ADR = "docs/adr/e-1-D1-oauth.md"


@pytest.fixture
def remote(repo: Path, tmp_path: Path) -> Path:
    """A bare `origin` for `repo` (on main), plus `repo` fetched from it."""
    (repo / "README.md").write_text("demo\n")
    git(repo, "add", "README.md")
    git(repo, "commit", "-q", "-m", "readme")
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "clone", "-q", "--bare", str(repo), str(bare)], check=True)
    git(repo, "fetch", "-q", "origin")
    return bare


@pytest.fixture
def other(remote: Path, tmp_path: Path) -> Path:
    """Another clone of the remote, standing in for another machine pushing commits."""
    path = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", str(remote), str(path)], check=True)
    git(path, "config", "user.email", "o@example.com")
    git(path, "config", "user.name", "Other")
    return path


def executor(repo: Path, tmp_path: Path, rec: Recorder) -> Executor:
    return Executor(repo.parent, rec, data_dir=tmp_path / "data")


def prepare_job(**extra: Any) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "feature_branch": BRANCH,
        "adrs": [{"path": ADR, "content": "# ADR: OAuth\n"}],
        "commit_message": "docs(adr): decisões do épico Auth",
        "pr": {"title": "Épico: Auth", "body": "Corpo do PR"},
    }
    return epic_job("prepare", **{**fields, **extra})


def remote_file(remote: Path, ref: str, path: str) -> str:
    return git(remote, "show", f"{ref}:{path}")


def finished(rec: Recorder) -> dict[str, Any]:
    [message] = rec.of("EPIC_FINISHED")
    return message


async def test_prepare_creates_the_branch_adrs_and_a_draft_pr(
    repo: Path, remote: Path, tmp_path: Path, fake_gh: FakeGh
) -> None:
    rec = Recorder()
    await executor(repo, tmp_path, rec).run_epic_job(prepare_job())

    result = finished(rec)
    assert (result["status"], result["action"], result["epic_id"], result["job_id"]) == ("success", "prepare", "e-1", "e-job-1")
    assert result["pr_url"] == "https://github.com/acme/demo/pull/1" and result["pr_state"] == "open"
    # The branch starts at origin/main and carries one commit with the ADR.
    assert remote_file(remote, BRANCH, ADR) == "# ADR: OAuth\n"
    assert git(remote, "rev-parse", f"{BRANCH}~1").strip() == git(remote, "rev-parse", "main").strip()
    assert git(remote, "log", "-1", "--format=%s", BRANCH).strip() == "docs(adr): decisões do épico Auth"
    pr = fake_gh.prs[BRANCH]
    assert (pr["draft"], pr["base"], pr["title"], pr["body"]) == (True, "main", "Épico: Auth", "Corpo do PR")
    assert all(m["epic_id"] == "e-1" and m["job_id"] == "e-job-1" for m in rec.of("LOG_STREAM"))
    # The clone stays on main.
    assert git(repo, "branch", "--show-current").strip() == "main"


async def test_prepare_names_the_repository_in_the_log(
    repo: Path, remote: Path, tmp_path: Path, fake_gh: FakeGh
) -> None:
    """Epic 1e9a218d, D12: one job per affected repository; the log says which one and from which base."""
    rec = Recorder()
    await executor(repo, tmp_path, rec).run_epic_job(prepare_job(repository_label="web"))

    assert finished(rec)["status"] == "success"
    log = "".join(m["chunk"] for m in rec.of("LOG_STREAM"))
    assert f"Repositório web: branch {BRANCH} a partir de main" in log


async def test_prepare_reuses_an_existing_branch_and_pr(
    repo: Path, remote: Path, other: Path, tmp_path: Path, fake_gh: FakeGh
) -> None:
    git(other, "switch", "-q", "-c", BRANCH)
    (other / "started.txt").write_text("x\n")
    git(other, "add", "started.txt")
    git(other, "commit", "-q", "-m", "started")
    git(other, "push", "-q", "origin", BRANCH)
    url = "https://github.com/acme/demo/pull/9"
    fake_gh.update(prs={BRANCH: {"url": url, "state": "OPEN", "draft": True}})
    rec = Recorder()
    await executor(repo, tmp_path, rec).run_epic_job(prepare_job())

    result = finished(rec)
    assert result["status"] == "success" and result["pr_url"] == url
    assert not any(call[:2] == ["pr", "create"] for call in fake_gh.calls)
    # The ADR commit lands on top of the existing branch.
    assert remote_file(remote, BRANCH, "started.txt") == "x\n"
    assert remote_file(remote, BRANCH, ADR) == "# ADR: OAuth\n"


async def test_prepare_without_adrs_opens_the_pr_with_an_empty_commit(
    repo: Path, remote: Path, tmp_path: Path, fake_gh: FakeGh
) -> None:
    rec = Recorder()
    await executor(repo, tmp_path, rec).run_epic_job(prepare_job(adrs=[]))

    assert finished(rec)["status"] == "success"
    assert git(remote, "rev-list", "--count", f"main..{BRANCH}").strip() == "1"
    assert fake_gh.prs[BRANCH]["draft"] is True


async def test_update_adrs_pulls_and_commits_only_changes(
    repo: Path, remote: Path, other: Path, tmp_path: Path, fake_gh: FakeGh
) -> None:
    rec = Recorder()
    runner = executor(repo, tmp_path, rec)
    await runner.run_epic_job(prepare_job())
    # Someone else pushed to the feature branch meanwhile (e.g. a card merged into it).
    git(other, "fetch", "-q", "origin")
    git(other, "switch", "-q", BRANCH)
    (other / "card.txt").write_text("card\n")
    git(other, "add", "card.txt")
    git(other, "commit", "-q", "-m", "card merged")
    git(other, "push", "-q", "origin", BRANCH)

    update = epic_job(
        "update_adrs",
        job_id="e-job-2",
        feature_branch=BRANCH,
        adrs=[{"path": ADR, "content": "# ADR: OAuth v2\n"}],
        commit_message="docs(adr): atualiza decisões",
    )
    await runner.run_epic_job(update)
    assert rec.of("EPIC_FINISHED")[-1]["status"] == "success"
    assert remote_file(remote, BRANCH, ADR) == "# ADR: OAuth v2\n"
    assert remote_file(remote, BRANCH, "card.txt") == "card\n"
    head = git(remote, "rev-parse", BRANCH).strip()

    # The same ADRs again: nothing to commit, nothing pushed.
    await runner.run_epic_job({**update, "job_id": "e-job-3"})
    assert rec.of("EPIC_FINISHED")[-1]["status"] == "success"
    assert git(remote, "rev-parse", BRANCH).strip() == head


# ---------- ADR writing off: the single ADR comment on the feature PR (epic 3d2480e6, D3, D4) ----------

MARKER = "<!-- agentic-dev:epic-adrs epic_id=e-1 -->"
START_MESSAGE = "chore(epic): inicia branch de Auth"


def comment_body(text: str = "OAuth") -> str:
    return f"{MARKER}\n> aviso automático\n\n## D1 — {text}\n\n# ADR: {text}\n"


def off_job(action: str = "prepare", **extra: Any) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "write_adrs": False,
        "adrs": [],
        "adr_dir": None,
        "commit_message": START_MESSAGE,
        "adr_comment": comment_body(),
        "adr_comment_id": None,
    }
    return prepare_job(**{**fields, **extra}) if action == "prepare" else epic_job(
        action, job_id="e-job-2", feature_branch=BRANCH, **{**fields, **extra}
    )


async def test_prepare_with_adrs_off_writes_no_file_and_publishes_one_comment(
    repo: Path, remote: Path, tmp_path: Path, fake_gh: FakeGh
) -> None:
    rec = Recorder()
    await executor(repo, tmp_path, rec).run_epic_job(off_job())

    done = finished(rec)
    assert done["status"] == "success"
    assert fake_gh.prs[BRANCH]["draft"] is True
    assert git(remote, "rev-list", "--count", f"main..{BRANCH}").strip() == "1"
    assert git(remote, "log", "-1", "--format=%s", BRANCH).strip() == START_MESSAGE
    assert git(remote, "ls-tree", "-r", "--name-only", BRANCH).split() == ["README.md"]
    [comment] = fake_gh.comments.values()
    assert comment["body"] == comment_body()
    assert (done["adr_comment_status"], done["adr_comment_id"]) == ("published", comment["id"])
    assert done["adr_comment_url"].endswith(f"#issuecomment-{comment['id']}")


async def test_prepare_with_adrs_off_and_no_applicable_adr_creates_no_comment(
    repo: Path, remote: Path, tmp_path: Path, fake_gh: FakeGh
) -> None:
    rec = Recorder()
    await executor(repo, tmp_path, rec).run_epic_job(off_job(adr_comment=None))

    assert finished(rec)["status"] == "success"
    assert finished(rec)["adr_comment_status"] == "skipped"
    assert fake_gh.api_calls == []


async def test_prepare_with_adrs_on_never_touches_comments(
    repo: Path, remote: Path, tmp_path: Path, fake_gh: FakeGh
) -> None:
    rec = Recorder()
    await executor(repo, tmp_path, rec).run_epic_job(prepare_job(write_adrs=True, adr_comment=comment_body()))

    assert remote_file(remote, BRANCH, ADR) == "# ADR: OAuth\n"
    assert "adr_comment_status" not in finished(rec)
    assert fake_gh.api_calls == []


async def test_update_adrs_with_adrs_off_patches_the_same_comment_without_a_commit(
    repo: Path, remote: Path, tmp_path: Path, fake_gh: FakeGh
) -> None:
    rec = Recorder()
    runner = executor(repo, tmp_path, rec)
    await runner.run_epic_job(off_job())
    [first] = fake_gh.comments.values()
    head = git(remote, "rev-parse", BRANCH).strip()

    await runner.run_epic_job(off_job("update_adrs", adr_comment=comment_body("OAuth v2"), adr_comment_id=first["id"]))

    done = rec.of("EPIC_FINISHED")[-1]
    assert done["status"] == "success"
    assert done["adr_comment_id"] == first["id"]
    [only] = fake_gh.comments.values()
    assert only["body"] == comment_body("OAuth v2")
    # The first publication lists, then posts; the update goes straight to the stored id: no search, no second POST.
    assert [call[call.index("--method") + 1] if "--method" in call else "GET" for call in fake_gh.api_calls] == [
        "GET",
        "POST",
        "PATCH",
    ]
    assert git(remote, "rev-parse", BRANCH).strip() == head


async def test_a_deleted_comment_is_republished_and_a_known_marker_is_reused(
    repo: Path, remote: Path, tmp_path: Path, fake_gh: FakeGh
) -> None:
    rec = Recorder()
    runner = executor(repo, tmp_path, rec)
    await runner.run_epic_job(off_job())
    [first] = fake_gh.comments.values()

    # The stored id is stale and no comment carries the marker anymore: a new one is posted.
    stale = {**first, "id": 7}
    fake_gh.update(comments={})
    await runner.run_epic_job(off_job("update_adrs", adr_comment_id=stale["id"]))
    [second] = fake_gh.comments.values()
    assert second["id"] != first["id"]
    assert rec.of("EPIC_FINISHED")[-1]["adr_comment_id"] == second["id"]

    # No id stored, but the comment exists: the marker finds it, nothing is duplicated.
    await runner.run_epic_job(off_job("update_adrs", adr_comment=comment_body("OAuth v3"), adr_comment_id=None))
    [third] = fake_gh.comments.values()
    assert third["id"] == second["id"]
    assert third["body"] == comment_body("OAuth v3")


async def test_comment_is_deleted_when_no_adr_applies_anymore_and_a_missing_one_counts_as_deleted(
    repo: Path, remote: Path, tmp_path: Path, fake_gh: FakeGh
) -> None:
    rec = Recorder()
    runner = executor(repo, tmp_path, rec)
    await runner.run_epic_job(off_job())
    [first] = fake_gh.comments.values()

    await runner.run_epic_job(off_job("update_adrs", adr_comment=None, adr_comment_id=first["id"]))
    assert rec.of("EPIC_FINISHED")[-1]["adr_comment_status"] == "deleted"
    assert fake_gh.comments == {}

    await runner.run_epic_job(off_job("update_adrs", adr_comment=None, adr_comment_id=first["id"]))
    assert rec.of("EPIC_FINISHED")[-1]["status"] == "success"
    assert rec.of("EPIC_FINISHED")[-1]["adr_comment_status"] == "deleted"


async def test_comment_above_the_github_limit_is_refused_whole_without_blocking_the_job(
    repo: Path, remote: Path, tmp_path: Path, fake_gh: FakeGh
) -> None:
    rec = Recorder()
    exact = comment_body() + "x" * (65_536 - len(comment_body()))
    await executor(repo, tmp_path, rec).run_epic_job(off_job(adr_comment=exact + "y"))

    done = finished(rec)
    assert done["status"] == "success"
    assert done["adr_comment_status"] == "failed"
    assert "65.536" in done["adr_comment_error"]
    assert fake_gh.api_calls == [] and fake_gh.comments == {}
    assert fake_gh.prs[BRANCH]["draft"] is True

    # Exactly at the limit it is published as is.
    await executor(repo, tmp_path, Recorder()).run_epic_job(off_job("update_adrs", adr_comment=exact))
    [comment] = fake_gh.comments.values()
    assert len(comment["body"]) == 65_536


@pytest.mark.parametrize("method, message", [("POST", "HTTP 500"), ("POST", "Validation Failed (HTTP 422)")])
async def test_github_errors_on_the_comment_report_failed_and_keep_the_job_successful(
    repo: Path, remote: Path, tmp_path: Path, fake_gh: FakeGh, method: str, message: str
) -> None:
    fake_gh.update(fail={f"api {method}": message})
    rec = Recorder()
    await executor(repo, tmp_path, rec).run_epic_job(off_job())

    done = finished(rec)
    assert done["status"] == "success"
    assert done["pr_url"] == fake_gh.prs[BRANCH]["url"]
    assert done["adr_comment_status"] == "failed"
    assert message in done["adr_comment_error"] and "comentário de ADRs" in done["adr_comment_error"]
    assert fake_gh.comments == {}


def comment_job(pr_url: str | None, **extra: Any) -> dict[str, Any]:
    """The `comment_adrs` dispatch ("Publicar de novo", epic 3d2480e6, D5)."""
    fields: dict[str, Any] = {
        "write_adrs": False,
        "adr_comment": comment_body(),
        "adr_comment_id": None,
        "pr_url": pr_url,
        "setup_command": "touch setup-ran",
    }
    return epic_job("comment_adrs", job_id="e-job-3", feature_branch=BRANCH, **{**fields, **extra})


async def test_comment_adrs_republishes_the_same_comment_without_worktree_or_setup(
    repo: Path, remote: Path, tmp_path: Path, fake_gh: FakeGh
) -> None:
    rec = Recorder()
    runner = executor(repo, tmp_path, rec)
    await runner.run_epic_job(off_job())
    [first] = fake_gh.comments.values()
    worktrees = git(repo, "worktree", "list")
    head = git(remote, "rev-parse", BRANCH).strip()
    url = fake_gh.prs[BRANCH]["url"]

    # The stored id is lost: the marker finds the comment, nothing is duplicated.
    await runner.run_epic_job(comment_job(url, adr_comment=comment_body("OAuth v2")))

    done = rec.of("EPIC_FINISHED")[-1]
    assert (done["action"], done["status"], done["adr_comment_status"]) == ("comment_adrs", "success", "published")
    assert done["adr_comment_id"] == first["id"]
    [only] = fake_gh.comments.values()
    assert only["body"] == comment_body("OAuth v2")
    assert git(repo, "worktree", "list") == worktrees
    assert git(remote, "rev-parse", BRANCH).strip() == head
    assert not list(tmp_path.rglob("setup-ran"))


async def test_comment_adrs_reports_a_github_failure_without_failing_the_job(
    repo: Path, remote: Path, tmp_path: Path, fake_gh: FakeGh
) -> None:
    runner = executor(repo, tmp_path, Recorder())
    await runner.run_epic_job(off_job())
    url = fake_gh.prs[BRANCH]["url"]
    fake_gh.update(comments={}, fail={"api POST": "HTTP 500"})
    rec = Recorder()

    await executor(repo, tmp_path, rec).run_epic_job(comment_job(url))

    done = finished(rec)
    assert (done["status"], done["adr_comment_status"]) == ("success", "failed")
    assert "HTTP 500" in done["adr_comment_error"]


async def test_comment_adrs_without_the_pr_url_reports_failed(
    repo: Path, remote: Path, tmp_path: Path, fake_gh: FakeGh
) -> None:
    rec = Recorder()
    await executor(repo, tmp_path, rec).run_epic_job(comment_job(None))

    done = finished(rec)
    assert (done["status"], done["adr_comment_status"]) == ("success", "failed")
    assert "PR da branch" in done["adr_comment_error"]
    assert fake_gh.comments == {}


EPIC_ID = "6a5b4c3d-2e1f-4a0b-9c8d-7e6f5a4b3c2d"


def push_feature_branch(other: Path, branch: str = BRANCH) -> None:
    git(other, "checkout", "-q", "-B", branch)
    (other / "feature.txt").write_text("feature\n")
    git(other, "add", "feature.txt")
    git(other, "commit", "-q", "-m", "feature")
    git(other, "push", "-q", "origin", branch)


async def test_generate_cards_runs_in_the_epic_workspace_without_setup_command(
    repo: Path, remote: Path, other: Path, tmp_path: Path, fake_gh: FakeGh
) -> None:
    push_feature_branch(other)
    envelope = json.dumps(
        {"type": "cards", "cards": [{"title": "Login", "repository": "repo", "requirement_refs": ["RF-01"]}]}
    )
    # What `claude -p --output-format stream-json` ends with: the final answer in a `result` event.
    result_event = json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": envelope})
    rec = Recorder()
    runner = executor(repo, tmp_path, rec)
    repositories = [
        {"repository_id": PROJECT_ID, "repo_url": REPO_URL, "base_branch": BRANCH, "label": "acme/repo", "folder": "repo"}
    ]
    job = epic_job(
        "generate_cards",
        epic_id=EPIC_ID,
        feature_branch=BRANCH,
        setup_command="touch should_not_run.txt",
        repositories=repositories,
        steps=steps({"name": "Gerador", "command": f"pwd > /dev/stderr; echo '{result_event}'"}),
        context={"prd": "# PRD", "decisions": [], "scope": "all", "existing_cards": []},
    )
    await runner.run_epic_job(job)

    result = finished(rec)
    assert result["status"] == "success" and result["output"] == envelope
    [started] = rec.of("AGENT_RUN_STARTED")
    [run] = rec.of("AGENT_RUN_FINISHED")
    assert (started["job_id"], started["step_index"]) == ("e-job-1", 0)
    assert (run["status"], run["output"]) == ("success", envelope)
    ws_path = epic_workspace_path(tmp_path / "data", PROJECT_ID, EPIC_ID)
    assert str(ws_path.resolve()) in rec.output() or str(ws_path) in rec.output()
    assert git(ws_path / "repo", "branch", "--show-current").strip() == ""
    assert (ws_path / "repo" / "feature.txt").read_text() == "feature\n"
    assert not (ws_path / "repo" / "should_not_run.txt").exists()


async def test_generate_cards_usage_has_no_prompt_parts(
    repo: Path, remote: Path, other: Path, tmp_path: Path, fake_gh: FakeGh
) -> None:
    """Only card executions measure their prompt (epic f8e061c6, D8): card generation reports usage without sizes."""
    push_feature_branch(other)
    result_event = json.dumps({
        "type": "result", "subtype": "success", "is_error": False, "result": "{}",
        "usage": {"input_tokens": 5, "output_tokens": 2}, "total_cost_usd": 0.01,
        "modelUsage": {"claude-sonnet-4-6": {"inputTokens": 5, "outputTokens": 2, "costUSD": 0.01}},
    })
    rec = Recorder()
    job = epic_job(
        "generate_cards",
        epic_id=EPIC_ID,
        feature_branch=BRANCH,
        repositories=[
            {"repository_id": PROJECT_ID, "repo_url": REPO_URL, "base_branch": BRANCH, "label": "acme/repo", "folder": "repo"}
        ],
        steps=steps({"name": "Gerador", "command": f"echo '{result_event}'"}),
        context={"prd": "# PRD", "decisions": [], "scope": "all", "existing_cards": []},
    )
    await executor(repo, tmp_path, rec).run_epic_job(job)

    [run] = rec.of("AGENT_RUN_FINISHED")
    assert run["usage"]["input_tokens"] == 5
    assert "prompt_parts" not in run["usage"]


async def test_the_workspace_builder_mounts_the_epic_generation_layout(
    repo: Path, remote: Path, other: Path, tmp_path: Path
) -> None:
    """D4/D14: the generation's layout is the same builder at `workspaces/<project>/epics/<epic>/`, with each
    repository detached at `origin/<feature_branch>`; the generation itself is not wired to it yet."""
    git(other, "checkout", "-q", "-b", BRANCH)
    (other / "feature.txt").write_text("feature\n")
    git(other, "add", "feature.txt")
    git(other, "commit", "-q", "-m", "feature")
    git(other, "push", "-q", "origin", BRANCH)
    epic_id = "6a5b4c3d-2e1f-4a0b-9c8d-7e6f5a4b3c2d"
    path = epic_workspace_path(tmp_path / "data", PROJECT_ID, epic_id)
    assert path == tmp_path / "data" / "workspaces" / PROJECT_ID / "epics" / epic_id
    workspace = PlanningWorkspace(path)
    repository = WorkspaceRepository(
        repository_id=PROJECT_ID, repo_url=REPO_URL, ref=BRANCH, label="acme/repo", folder="repo", origin=repo
    )

    async def log(_stream: str, _chunk: str) -> None:
        pass

    async with workspace.turn([repository]):
        await workspace.prepare([repository], log)

    assert (path / "repo" / "feature.txt").read_text() == "feature\n"
    assert git(path / "repo", "branch", "--show-current").strip() == ""
    assert git(path / "repo", "rev-parse", "HEAD").strip() == git(remote, "rev-parse", BRANCH).strip()


async def test_generate_cards_reverts_writes_in_common_folder_and_worktrees(
    repo: Path, remote: Path, other: Path, tmp_path: Path, fake_gh: FakeGh
) -> None:
    """The workspace guard reverts files created in the common folder and edits inside child worktrees."""
    push_feature_branch(other)
    rec = Recorder()
    runner = executor(repo, tmp_path, rec)
    repositories = [
        {"repository_id": PROJECT_ID, "repo_url": REPO_URL, "base_branch": BRANCH, "label": "acme/repo", "folder": "repo"}
    ]
    job = epic_job(
        "generate_cards",
        epic_id=EPIC_ID,
        feature_branch=BRANCH,
        repositories=repositories,
        steps=steps(
            {
                "name": "Gerador",
                "can_write": False,
                "command": "echo stray > stray.txt; echo dirty >> repo/README.md; echo ok",
            }
        ),
    )
    await runner.run_epic_job(job)

    assert finished(rec)["status"] == "success"
    ws_path = epic_workspace_path(tmp_path / "data", PROJECT_ID, EPIC_ID)
    assert not (ws_path / "stray.txt").exists()
    assert (ws_path / "repo" / "README.md").read_text() == "demo\n"
    [run] = rec.of("AGENT_RUN_FINISHED")
    assert any(w["code"] == "write_attempt" for w in run["warnings"])


async def test_failed_step_fails_the_generation(
    repo: Path, remote: Path, other: Path, tmp_path: Path, fake_gh: FakeGh
) -> None:
    push_feature_branch(other)
    rec = Recorder()
    job = epic_job(
        "generate_cards",
        epic_id=EPIC_ID,
        feature_branch=BRANCH,
        steps=steps({"name": "Gerador", "command": "exit 3"}),
    )
    await executor(repo, tmp_path, rec).run_epic_job(job)
    result = finished(rec)
    assert result["status"] == "failed" and "code 3" in result["error"]


async def test_push_failure_fails_the_job(repo: Path, tmp_path: Path, fake_gh: FakeGh) -> None:
    """`remote.git` does not exist: the branch is created locally but cannot be pushed."""
    rec = Recorder()
    await executor(repo, tmp_path, rec).run_epic_job(prepare_job())
    result = finished(rec)
    assert result["status"] == "failed" and "push" in result["error"]
    assert any(m["stream"] == "stderr" and m["chunk"].startswith("✖") for m in rec.of("LOG_STREAM"))
    assert fake_gh.prs == {}


async def test_gh_failure_fails_the_job(repo: Path, remote: Path, tmp_path: Path, fake_gh: FakeGh) -> None:
    fake_gh.update(fail={"pr create": "GraphQL: Resource not accessible by integration"})
    rec = Recorder()
    await executor(repo, tmp_path, rec).run_epic_job(prepare_job())
    result = finished(rec)
    assert result["status"] == "failed" and "Resource not accessible" in result["error"]


@pytest.mark.parametrize("action", ["finalize_pr", "check_pr"])
async def test_removed_pr_actions_are_rejected(repo: Path, tmp_path: Path, action: str) -> None:
    rec = Recorder()
    await executor(repo, tmp_path, rec).run_epic_job(epic_job(action))
    result = finished(rec)
    assert result["status"] == "failed"
    assert action in str(result["error"])


def test_card_generation_prompt() -> None:
    job = epic_job(
        "generate_cards",
        feature_branch=BRANCH,
        context={
            "prd": "# PRD\n- RF-01 Login",
            "scope": "changed",
            "repositories": [
                {"label": "api", "slug": "acme/api", "folder": "api", "feature_branch": BRANCH},
                {"label": "web", "slug": "acme/web", "folder": "web", "feature_branch": BRANCH},
            ],
            "decisions": [
                {"key": "D2", "title": "OAuth", "description": "Usa OAuth", "requirement_refs": ["RF-01"],
                 "cross_cutting": False, "tradeoffs": "t", "impacts": "i", "repositories": ["api"]},
            ],
            "existing_cards": [
                {"title": "Tela de login", "decision_keys": ["D1"], "requirement_refs": ["RF-01"], "repository": "web"}
            ],
        },
    )
    step = steps({"name": "Gerador", "prompt": "Você gera cards.", "skills": ["speckit"]})[0]
    prompt = build_card_generation_prompt(job, step)
    assert prompt.startswith("Você gera cards.") and "Allowed skills: speckit" in prompt
    assert "## Repositórios afetados" in prompt
    assert f"- `api/`: api (acme/api) (branch: `{BRANCH}`)" in prompt
    assert f"- `web/`: web (acme/web) (branch: `{BRANCH}`)" in prompt
    assert "## PRD do épico\n# PRD\n- RF-01 Login" in prompt
    assert "## Decisões alteradas desde a última geração" in prompt and "### D2 — OAuth (RF-01)" in prompt
    assert "Repositórios: api" in prompt
    assert "- Tela de login [web] (RF-01, D1)" in prompt
    assert '"type": "cards"' in prompt and '"repository"' in prompt and "300 caracteres" in prompt
    assert "obrigatório quando há mais de um repositório afetado" in prompt
    full = build_card_generation_prompt({**job, "context": {"prd": "p", "scope": "all", "decisions": []}})
    assert "Cards que já existem" not in full


def test_card_generation_prompt_asks_for_the_card_structure_and_order() -> None:
    prompt = build_card_generation_prompt({"feature_branch": BRANCH, "context": {"prd": "p", "scope": "all"}})
    assert "## Objetivo, ## Escopo, ## Critérios de aceite e ## Dependências" in prompt
    assert "devolva os cards na ordem de execução" in prompt
    # The envelope keys stay as in feature 029, plus `repository` (epic 1e9a218d, D14).
    for key in (
        '"type": "cards"',
        '"cards"',
        '"title"',
        '"description"',
        '"repository"',
        '"requirement_refs"',
        '"decision_keys"',
    ):
        assert key in prompt


async def test_cancelled_generation_is_reported(
    repo: Path, remote: Path, other: Path, tmp_path: Path, fake_gh: FakeGh
) -> None:
    push_feature_branch(other)
    rec = Recorder()
    runner = executor(repo, tmp_path, rec)
    runner.submit(
        epic_job(
            "generate_cards",
            epic_id=EPIC_ID,
            feature_branch=BRANCH,
            steps=steps({"name": "Gerador", "command": "sleep 30"}),
        )
    )
    for _ in range(200):
        if rec.of("AGENT_RUN_STARTED"):
            break
        await asyncio.sleep(0.02)
    assert runner.cancel("e-job-1")
    for _ in range(200):
        if rec.of("EPIC_FINISHED"):
            break
        await asyncio.sleep(0.02)
    assert finished(rec)["status"] == "cancelled"
    # The slot is free again.
    assert runner.slots.active == 0


async def test_epic_actions_ask_for_the_size_after_epic_finished(
    repo: Path, remote: Path, tmp_path: Path, fake_gh: FakeGh
) -> None:
    """D13: epic actions report clone size after EPIC_FINISHED."""
    rec = Recorder()
    runner = executor(repo, tmp_path, rec)
    calls: list[tuple[str, Path]] = []
    runner.on_clone_used = lambda project_id, clone: calls.append((project_id, clone))
    await runner.run_epic_job(prepare_job())
    assert finished(rec)["status"] == "success" and calls == [(PROJECT_ID, repo)]


async def test_partial_clone_is_noted_in_the_epic_job_log(
    repo: Path, remote: Path, tmp_path: Path, fake_gh: FakeGh
) -> None:
    """D14: informative line, the action runs as usual."""
    git(repo, "config", "remote.origin.partialclonefilter", "blob:none")
    rec = Recorder()
    await executor(repo, tmp_path, rec).run_epic_job(prepare_job())
    assert finished(rec)["status"] == "success"
    assert "Clone parcial (blob:none)" in rec.output()


async def test_prepare_reuses_existing_pr_and_syncs_body(
    repo: Path, remote: Path, other: Path, tmp_path: Path, fake_gh: FakeGh
) -> None:
    git(other, "switch", "-q", "-c", BRANCH)
    (other / "started.txt").write_text("x\n")
    git(other, "add", "started.txt")
    git(other, "commit", "-q", "-m", "started")
    git(other, "push", "-q", "origin", BRANCH)
    fake_gh.update(prs={BRANCH: {"url": "https://github.com/acme/demo/pull/9", "state": "OPEN", "draft": True, "body": "Antigo"}})
    rec = Recorder()
    await executor(repo, tmp_path, rec).run_epic_job(prepare_job(pr={"title": "Épico: Auth", "body": "Novo\n\nCloses #5"}))

    assert finished(rec)["status"] == "success"
    assert fake_gh.prs[BRANCH]["body"] == "Novo\n\nCloses #5"
    assert ["pr", "edit", BRANCH, "--body", "Novo\n\nCloses #5"] in fake_gh.calls


async def test_update_adrs_syncs_feature_pr_body(
    repo: Path, remote: Path, tmp_path: Path, fake_gh: FakeGh
) -> None:
    rec = Recorder()
    runner = executor(repo, tmp_path, rec)
    await runner.run_epic_job(prepare_job())

    update = epic_job(
        "update_adrs",
        job_id="e-job-2",
        feature_branch=BRANCH,
        adrs=[{"path": ADR, "content": "# ADR: OAuth\n"}],
        commit_message="docs(adr): atualiza decisões",
        pr={"title": "Épico: Auth", "body": "Atualizado\n\nCloses #7"},
    )
    await runner.run_epic_job(update)
    assert rec.of("EPIC_FINISHED")[-1]["status"] == "success"
    assert fake_gh.prs[BRANCH]["body"] == "Atualizado\n\nCloses #7"


async def test_epic_pr_body_sync_failure_is_best_effort(
    repo: Path, remote: Path, tmp_path: Path, fake_gh: FakeGh
) -> None:
    rec = Recorder()
    runner = executor(repo, tmp_path, rec)
    fake_gh.update(fail={"pr edit": "HTTP 502"})

    await runner.run_epic_job(prepare_job())
    assert finished(rec)["status"] == "success"
    assert "Aviso: não foi possível atualizar o corpo do PR" in rec.output()

    rec2 = Recorder()
    runner2 = executor(repo, tmp_path, rec2)
    await runner2.run_epic_job(
        epic_job(
            "update_adrs",
            job_id="e-job-2",
            feature_branch=BRANCH,
            adrs=[{"path": ADR, "content": "# ADR: OAuth\n"}],
            pr={"title": "Épico: Auth", "body": "Novo"},
        )
    )
    assert finished(rec2)["status"] == "success"
    assert "Aviso: não foi possível atualizar o corpo do PR" in rec2.output()


async def test_generate_cards_submit_claims_all_repositories_before_slot(repo: Path, tmp_path: Path) -> None:
    """R1: while queued for a slot, generate_cards blocks deletion of every affected repository and clone."""
    second_id = "9b8a7c6d-5e4f-3a2b-1c0d-9e8f7a6b5c4d"
    second_url = "https://github.com/acme/web.git"
    second_clone = repo.parent / "web"
    rec = Recorder()
    runner = executor(repo, tmp_path, rec)
    await runner.slots.acquire()
    job = epic_job(
        "generate_cards",
        epic_id=EPIC_ID,
        feature_branch=BRANCH,
        repositories=[
            {"repository_id": PROJECT_ID, "repo_url": REPO_URL, "base_branch": BRANCH, "label": "api", "folder": "api"},
            {"repository_id": second_id, "repo_url": second_url, "base_branch": BRANCH, "label": "web", "folder": "web"},
        ],
        steps=steps({"name": "Gerador", "command": "echo ok"}),
    )
    runner.submit(job)
    try:
        assert [j["job_id"] for j in runner.active_jobs_of(PROJECT_ID)] == ["e-job-1"]
        assert [j["job_id"] for j in runner.active_jobs_of(second_id)] == ["e-job-1"]
        assert [j["job_id"] for j in runner.active_jobs_at(repo)] == ["e-job-1"]
        assert [j["job_id"] for j in runner.active_jobs_at(second_clone)] == ["e-job-1"]
    finally:
        runner.cancel("e-job-1")
        await runner.shutdown()
        await runner.slots.release()
    assert runner.active_jobs_of(PROJECT_ID) == []
    assert runner.active_jobs_of(second_id) == []
    assert runner.active_jobs_at(repo) == []
    assert runner.active_jobs_at(second_clone) == []


async def test_generate_cards_forces_read_only_and_guard_even_with_can_write(
    repo: Path, remote: Path, other: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R2: generate_cards always activates workspace_guard and force_read_only even if can_write is True."""
    push_feature_branch(other)
    rec = Recorder()
    runner = executor(repo, tmp_path, rec)
    repositories = [
        {"repository_id": PROJECT_ID, "repo_url": REPO_URL, "base_branch": BRANCH, "label": "acme/repo", "folder": "repo"}
    ]
    job = epic_job(
        "generate_cards",
        epic_id=EPIC_ID,
        feature_branch=BRANCH,
        repositories=repositories,
        steps=steps(
            {
                "name": "Gerador",
                "can_write": True,
                "command": "printf 'can_write=%s\\n' \"$AGENTIC_CAN_WRITE\"; echo stray > stray.txt; echo dirty >> repo/README.md",
            }
        ),
    )
    await runner.run_epic_job(job)

    assert finished(rec)["status"] == "success"
    assert "can_write=0" in rec.output()
    ws_path = epic_workspace_path(tmp_path / "data", PROJECT_ID, EPIC_ID)
    assert not (ws_path / "stray.txt").exists()
    assert (ws_path / "repo" / "README.md").read_text() == "demo\n"
    [run] = rec.of("AGENT_RUN_FINISHED")
    assert any(w["code"] == "write_attempt" for w in run["warnings"])

    # Also verify harness adapters receive force_read_only=True when generate_cards runs with can_write=True.
    captured: list[bool] = []
    from agentic_runner.harnesses.claude import ClaudeAdapter

    orig_build = ClaudeAdapter.build_command
    monkeypatch.setattr(ClaudeAdapter, "is_available", lambda self: True)

    def spy_build(self: ClaudeAdapter, *args: Any, **kwargs: Any) -> str:
        captured.append(bool(kwargs.get("force_read_only")))
        orig_build(self, *args, **kwargs)
        return "echo ok"

    monkeypatch.setattr(ClaudeAdapter, "build_command", spy_build)
    rec2 = Recorder()
    runner2 = executor(repo, tmp_path, rec2)
    adapter_job = epic_job(
        "generate_cards",
        job_id="e-job-2",
        epic_id=EPIC_ID,
        feature_branch=BRANCH,
        repositories=repositories,
        steps=steps({"name": "Gerador", "harness": "claude", "can_write": True, "command": None}),
    )
    await runner2.run_epic_job(adapter_job)
    assert finished(rec2)["status"] == "success"
    assert captured == [True]


async def test_release_and_sync_clean_epic_workspaces_and_cache(
    repo: Path, remote: Path, other: Path, tmp_path: Path
) -> None:
    """R3: release_worktree and sync_worktrees remove idle epic workspaces, child worktrees and _workspaces entries."""
    push_feature_branch(other)
    rec = Recorder()
    runner = executor(repo, tmp_path, rec)
    repo_id = "11111111-1111-1111-1111-111111111111"
    second_epic = "7b6c5d4e-3f2a-4b1c-9d8e-7f6a5b4c3d2e"
    repositories = [
        {"repository_id": repo_id, "repo_url": REPO_URL, "base_branch": BRANCH, "label": "acme/repo", "folder": "repo"}
    ]
    await runner.run_epic_job(
        epic_job(
            "generate_cards",
            epic_id=EPIC_ID,
            feature_branch=BRANCH,
            repositories=repositories,
            steps=steps({"name": "Gerador", "command": "echo ok"}),
        )
    )
    assert finished(rec)["status"] == "success"
    ws_path = epic_workspace_path(tmp_path / "data", PROJECT_ID, EPIC_ID)
    key = f"epic:{PROJECT_ID}:{EPIC_ID}"
    assert ws_path.exists() and key in runner._workspaces

    # Active turn: release keeps both directory and cache entry.
    async with runner._workspaces[key].turn():
        task = runner.release_worktree(repo_id, "epic", EPIC_ID, workspace_project_id=PROJECT_ID)
        assert task is not None
        await asyncio.wait_for(task, 10)
        assert ws_path.exists() and key in runner._workspaces

    # Once idle: release removes directory, unregisters worktree and pops cache entry (even with repo_id != project_id).
    task = runner.release_worktree(repo_id, "epic", EPIC_ID, workspace_project_id=PROJECT_ID)
    assert task is not None
    await asyncio.wait_for(task, 10)
    assert not ws_path.exists() and key not in runner._workspaces
    assert str(ws_path / "repo") not in git(repo, "worktree", "list", "--porcelain")

    # sync_worktrees keeps active epic workspace and removes stale one.
    await runner.run_epic_job(
        epic_job(
            "generate_cards",
            job_id="e-job-2",
            epic_id=EPIC_ID,
            feature_branch=BRANCH,
            repositories=repositories,
            steps=steps({"name": "Gerador", "command": "echo ok"}),
        )
    )
    await runner.run_epic_job(
        epic_job(
            "generate_cards",
            job_id="e-job-3",
            epic_id=second_epic,
            feature_branch=BRANCH,
            repositories=repositories,
            steps=steps({"name": "Gerador", "command": "echo ok"}),
        )
    )
    second_path = epic_workspace_path(tmp_path / "data", PROJECT_ID, second_epic)
    second_key = f"epic:{PROJECT_ID}:{second_epic}"
    # Simulate restart on the second epic: only its directory remains on disk.
    runner._workspaces.pop(second_key)
    await asyncio.wait_for(
        runner.sync_worktrees(repo_id, [], [EPIC_ID], workspace_project_id=PROJECT_ID),
        10,
    )
    assert ws_path.exists() and key in runner._workspaces
    assert not second_path.exists() and second_key not in runner._workspaces
    assert str(second_path / "repo") not in git(repo, "worktree", "list", "--porcelain")


async def test_generate_cards_mounts_and_guards_multiple_repositories(
    repo: Path, remote: Path, other: Path, tmp_path: Path
) -> None:
    """R5: multi-repo generate_cards detaches every repository at origin/<feature_branch> and guards all folders."""
    push_feature_branch(other)
    # Build a second independent remote + clone ("web") under the same root directory as `repo`.
    web_seed = tmp_path / "web-seed"
    web_remote = tmp_path / "web-remote.git"
    web_clone = repo.parent / "web"
    web_seed.mkdir()
    git(web_seed, "init", "-q", "-b", "main")
    git(web_seed, "config", "user.email", "w@example.com")
    git(web_seed, "config", "user.name", "Web")
    (web_seed / "README.md").write_text("web\n")
    git(web_seed, "add", "README.md")
    git(web_seed, "commit", "-q", "-m", "web init")
    subprocess.run(["git", "clone", "-q", "--bare", str(web_seed), str(web_remote)], check=True)
    web_url = "https://github.com/acme/web.git"
    subprocess.run(["git", "clone", "-q", str(web_remote), str(web_clone)], check=True)
    git(web_clone, "config", "user.email", "w@example.com")
    git(web_clone, "config", "user.name", "Web")
    git(web_clone, "remote", "set-url", "origin", web_url)
    git(web_clone, "config", f"url.{web_remote}.insteadOf", web_url)
    # Push a distinct commit to BRANCH on web_remote.
    web_other = tmp_path / "web-other"
    subprocess.run(["git", "clone", "-q", str(web_remote), str(web_other)], check=True)
    git(web_other, "config", "user.email", "w@example.com")
    git(web_other, "config", "user.name", "Web")
    git(web_other, "checkout", "-q", "-B", BRANCH)
    (web_other / "web-feature.txt").write_text("web feature\n")
    git(web_other, "add", "web-feature.txt")
    git(web_other, "commit", "-q", "-m", "web feature")
    git(web_other, "push", "-q", "origin", BRANCH)

    web_repo_id = "22222222-2222-2222-2222-222222222222"
    rec = Recorder()
    runner = executor(repo, tmp_path, rec)
    job = epic_job(
        "generate_cards",
        epic_id=EPIC_ID,
        feature_branch=BRANCH,
        repositories=[
            {"repository_id": PROJECT_ID, "repo_url": REPO_URL, "base_branch": BRANCH, "label": "api", "folder": "api"},
            {"repository_id": web_repo_id, "repo_url": web_url, "base_branch": BRANCH, "label": "web", "folder": "web"},
        ],
        steps=steps(
            {
                "name": "Gerador",
                "can_write": False,
                "command": "echo stray > stray.txt; echo dirty >> api/README.md; echo dirty >> web/README.md; echo ok",
            }
        ),
    )
    await runner.run_epic_job(job)

    assert finished(rec)["status"] == "success"
    ws_path = epic_workspace_path(tmp_path / "data", PROJECT_ID, EPIC_ID)
    for folder, expected_remote, marker, expected_text in (
        ("api", remote, "feature.txt", "feature\n"),
        ("web", web_remote, "web-feature.txt", "web feature\n"),
    ):
        assert git(ws_path / folder, "branch", "--show-current").strip() == ""
        assert git(ws_path / folder, "rev-parse", "HEAD").strip() == git(expected_remote, "rev-parse", BRANCH).strip()
        assert (ws_path / folder / marker).read_text() == expected_text
    assert not (ws_path / "stray.txt").exists()
    assert (ws_path / "api" / "README.md").read_text() == "demo\n"
    assert (ws_path / "web" / "README.md").read_text() == "web\n"
    [run] = rec.of("AGENT_RUN_FINISHED")
    assert any(w["code"] == "write_attempt" for w in run["warnings"])


async def test_generate_cards_falls_back_once_in_the_same_read_only_workspace_and_slot(
    repo: Path,
    remote: Path,
    other: Path,
    tmp_path: Path,
    fake_gh: FakeGh,
    fake_cli: tuple[str, Path],
) -> None:
    """Epic 3d2a411e, D4: the epic job reuses `_run_step`: the fallback answers after the primary hit its rate
    limit, the live log carries the separator line, and neither attempt's token leaks."""
    push_feature_branch(other)
    command, calls = fake_cli
    rec = Recorder()
    runner = Executor(repo.parent, rec, data_dir=tmp_path / "data", agent_command=command)
    repositories = [
        {"repository_id": PROJECT_ID, "repo_url": REPO_URL, "base_branch": BRANCH, "label": "acme/repo", "folder": "repo"}
    ]
    job = epic_job(
        "generate_cards",
        epic_id=EPIC_ID,
        feature_branch=BRANCH,
        repositories=repositories,
        steps=steps(
            {
                "name": "Gerador",
                "model": "rate-limited",
                "agent_env": {"ANTHROPIC_AUTH_TOKEN": "primary-secret-token"},
                "fallback": fallback_of(agent_env={"ANTHROPIC_AUTH_TOKEN": "fallback-secret-token"}),
            }
        ),
        context={"prd": "# PRD", "decisions": [], "scope": "all", "existing_cards": []},
    )
    await runner.run_epic_job(job)

    assert order(calls) == ["rate-limited", "ok-fallback"]
    result = finished(rec)
    assert result["status"] == "success" and result["output"] == "done by ok-fallback"
    [run] = rec.of("AGENT_RUN_FINISHED")
    assert run["fallback"]["status"] == "success" and run["primary_attempt"]["model"] == "rate-limited"
    assert "trying fallback model Fallback Model once" in rec.output()
    wire = json.dumps(rec.messages)
    assert "primary-secret-token" not in wire and "fallback-secret-token" not in wire
