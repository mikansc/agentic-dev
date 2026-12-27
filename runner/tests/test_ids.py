"""The canonical project id used by the runner's state and paths (v11)."""

from pathlib import Path
from typing import Any

import pytest

from agentic_runner.ids import (
    canonical_project_id,
    canonical_repository_id,
    project_worktrees_root,
    repository_worktrees_root,
)

PROJECT_ID = "d3f4e5a6-7b8c-4d9e-a0b1-c2d3e4f5a6b7"


def test_a_canonical_uuid_is_unchanged() -> None:
    assert canonical_project_id(PROJECT_ID) == PROJECT_ID


@pytest.mark.parametrize("alias", [PROJECT_ID.upper(), f"{{{PROJECT_ID}}}", f"urn:uuid:{PROJECT_ID}"])
def test_an_alias_of_the_same_uuid_is_canonicalized(alias: str) -> None:
    assert canonical_project_id(alias) == PROJECT_ID


@pytest.mark.parametrize("value", ["proj-1", "", "../outside", None])
def test_a_non_uuid_is_refused(value: Any) -> None:
    with pytest.raises(ValueError, match="project_id inválido"):
        canonical_project_id(value)


def test_project_worktrees_root_is_the_canonical_project_folder(tmp_path: Path) -> None:
    assert project_worktrees_root(tmp_path, PROJECT_ID) == tmp_path / "worktrees" / PROJECT_ID


@pytest.mark.parametrize("alias", [PROJECT_ID.upper(), f"{{{PROJECT_ID}}}", f"urn:uuid:{PROJECT_ID}"])
def test_project_worktrees_root_resolves_an_alias_to_the_same_folder(tmp_path: Path, alias: str) -> None:
    assert project_worktrees_root(tmp_path, alias) == project_worktrees_root(tmp_path, PROJECT_ID)


def test_project_worktrees_root_refuses_a_non_uuid(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="project_id inválido"):
        project_worktrees_root(tmp_path, "proj-1")


def test_canonical_repository_id_and_worktrees_root(tmp_path: Path) -> None:
    assert canonical_repository_id(PROJECT_ID.upper()) == PROJECT_ID
    assert repository_worktrees_root(tmp_path, f"{{{PROJECT_ID}}}") == tmp_path / "worktrees" / PROJECT_ID
    with pytest.raises(ValueError, match="repository_id inválido"):
        canonical_repository_id("repo-1")
