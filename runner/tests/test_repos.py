"""Clones under the root folder and `owner/repo` normalization (D10, D17)."""

import subprocess
from pathlib import Path

import pytest

from agentic_runner.repos import is_clone, normalize_remote, repo_name, scan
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
