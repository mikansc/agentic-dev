"""Clones under the root folder and `owner/repo` normalization (D10, D17)."""

import logging
import subprocess
from pathlib import Path

import pytest

from agentic_runner.repos import is_clone, locate_clone, normalize_remote, repo_name, same_path, scan
from tests.conftest import git


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/Acme/Demo",
        "https://github.com/acme/demo.git",
        "https://github.com/acme/demo/",
        "http://github.com/ACME/DEMO.git",
        "git@github.com:acme/demo.git",
        "git@github.com:Acme/Demo",
        "ssh://git@github.com/acme/demo.git",
        "ssh://git@github.com:22/acme/demo",
        "  https://github.com/acme/demo.git\n",
    ],
)
def test_https_and_ssh_forms_of_the_same_repository_match(url: str) -> None:
    assert normalize_remote(url) == "acme/demo"


@pytest.mark.parametrize(
    "url",
    ["", "/home/dev/code/demo", "../demo.git", "https://github.com/acme", "https://github.com/a/b/c", "git@github.com:..", "demo"],
)
def test_urls_without_owner_and_repo_are_not_recognized(url: str) -> None:
    assert normalize_remote(url) is None


def test_repo_name_keeps_the_case_git_clone_uses() -> None:
    assert repo_name("https://github.com/acme/Demo.git") == "Demo"
    assert repo_name("git@github.com:acme/api") == "api"
    assert repo_name("https://github.com/acme/../x") is None


def test_same_path_matches_case_variants_of_a_folder_that_does_not_exist_yet(tmp_path: Path) -> None:
    """A clone destination may not exist yet: a case variant must still match, or a deletion could race it."""
    assert same_path(tmp_path / "Repo", tmp_path / "repo")
    assert not same_path(tmp_path / "Repo", tmp_path / "other")
    assert not same_path(None, tmp_path / "repo")


def test_same_path_compares_existing_folders_by_their_inode(tmp_path: Path) -> None:
    folder = tmp_path / "Repo"
    folder.mkdir()
    if not (tmp_path / "repo").exists():
        pytest.skip("a case-insensitive filesystem is required")
    assert same_path(folder, tmp_path / "repo")


def make_clone(root: Path, name: str, origin: str | None) -> Path:
    path = root / name
    path.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=path, check=True)
    if origin is not None:
        git(path, "remote", "add", "origin", origin)
    return path


async def test_scan_lists_first_level_clones_with_a_recognizable_origin(tmp_path: Path) -> None:
    root = tmp_path / "code"
    make_clone(root, "demo", "git@github.com:Acme/Demo.git")
    make_clone(root, "api", "https://github.com/acme/api")
    make_clone(root, "api-copy", "https://github.com/acme/api.git")  # same repository twice: listed once
    make_clone(root, "local", None)  # no origin
    make_clone(root, "mirror", "/srv/git/mirror.git")  # origin is not owner/repo
    (root / "notes").mkdir()  # not a repository
    (root / "file.txt").write_text("x")
    make_clone(root / "nested", "deep", "https://github.com/acme/deep")  # not first level
    assert await scan(root) == ["acme/api", "acme/demo"]


async def test_scan_of_a_missing_root_is_empty(tmp_path: Path) -> None:
    assert await scan(tmp_path / "missing") == []


def test_a_folder_inside_a_repository_is_not_a_clone(repo: Path) -> None:
    (repo / "sub").mkdir()
    assert is_clone(repo)
    assert not is_clone(repo / "sub")


async def test_scan_skips_hidden_folders_and_clones_in_progress(tmp_path: Path) -> None:
    root = tmp_path / "code"
    make_clone(root, "demo", "https://github.com/acme/demo")
    make_clone(root, ".agentic-clone-api-req-1", "https://github.com/acme/api")
    make_clone(root, ".hidden", "https://github.com/acme/hidden")
    assert await scan(root) == ["acme/demo"]


async def test_locate_clone_finds_the_clone_with_the_expected_origin(repo: Path) -> None:
    """RUNNER_RESCAN (v11): the project's clone at `<root>/<repo>`, matched by `owner/repo`."""
    location = await locate_clone(repo.parent, "https://github.com/acme/repo.git")
    assert (location.path, location.reason, location.usable) == (repo, None, True)


async def test_locate_clone_finds_a_folder_renamed_outside_the_platform(tmp_path: Path) -> None:
    """D17: a folder under another name is the project's clone when its `origin` matches (#256)."""
    root = tmp_path / "code"
    clone = make_clone(root, "design-system", "git@github.com:mikansc/mika-ui.git")
    location = await locate_clone(root, "https://github.com/MIKANSC/mika-ui")
    assert (location.path, location.reason, location.usable) == (clone, None, True)


async def test_locate_clone_prefers_the_default_folder_over_a_renamed_copy(tmp_path: Path) -> None:
    root = tmp_path / "code"
    default = make_clone(root, "repo", "https://github.com/acme/repo")
    make_clone(root, "repo-old", "https://github.com/acme/repo")
    location = await locate_clone(root, "https://github.com/acme/repo")
    assert location.path == default


async def test_locate_clone_does_not_skip_an_unusable_default_folder(tmp_path: Path) -> None:
    """A folder at `<root>/<repo>` that is not a clone is reported, not replaced by a renamed copy."""
    root = tmp_path / "code"
    (root / "repo").mkdir(parents=True)
    make_clone(root, "repo-old", "https://github.com/acme/repo")
    location = await locate_clone(root, "https://github.com/acme/repo")
    assert (location.path, location.reason) == (root / "repo", "invalid_git")


async def test_locate_clone_chooses_deterministically_between_renamed_copies(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    root = tmp_path / "code"
    make_clone(root, "B-Repo", "https://github.com/acme/repo")
    first = make_clone(root, "a-repo", "https://github.com/acme/repo")
    with caplog.at_level(logging.WARNING, logger="agentic_runner.repos"):
        location = await locate_clone(root, "https://github.com/acme/repo")
    # Case-insensitive name, then lexical order, with a warning because only the user knows the right copy.
    assert location.path == first
    assert "More than one clone of acme/repo" in caplog.text


async def test_locate_clone_fallback_skips_hidden_folders(tmp_path: Path) -> None:
    root = tmp_path / "code"
    make_clone(root, ".agentic-clone-repo-req-1", "https://github.com/acme/repo")
    location = await locate_clone(root, "https://github.com/acme/repo")
    assert (location.path, location.reason) == (root / "repo", "missing")


async def test_locate_clone_reports_a_missing_folder(tmp_path: Path) -> None:
    location = await locate_clone(tmp_path, "https://github.com/acme/absent")
    assert (location.path, location.reason) == (tmp_path / "absent", "missing")
    assert not location.usable


async def test_locate_clone_reports_a_folder_that_is_not_a_clone(tmp_path: Path) -> None:
    (tmp_path / "plain").mkdir()
    location = await locate_clone(tmp_path, "https://github.com/acme/plain")
    assert (location.path, location.reason) == (tmp_path / "plain", "invalid_git")


async def test_locate_clone_reports_an_origin_of_another_repository(tmp_path: Path) -> None:
    root = tmp_path / "code"
    clone = make_clone(root, "repo", "https://github.com/acme/another")
    location = await locate_clone(root, "https://github.com/acme/repo")
    assert (location.path, location.reason) == (clone, "origin_mismatch")


async def test_locate_clone_of_an_unrecognizable_url_has_no_path(tmp_path: Path) -> None:
    location = await locate_clone(tmp_path, "/srv/git/local.git")
    assert (location.path, location.reason) == (None, "missing")
