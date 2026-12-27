"""Workspace folder rule shared with the runner (`contracts/workspace-folder-cases.json`, issue #447).

The runner's `tests/test_workspace_folder_contract.py` runs the same fixture against `FOLDER_PATTERN`,
`valid_folder` and `safe_folder`, so a change to the rule on one side breaks the other side's suite.
"""

import json
import re
import uuid
from pathlib import Path
from typing import Any

import pytest

from app.models import ProjectRepository
from app.services import project_repositories as repository_service

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = ROOT / "contracts" / "workspace-folder-cases.json"
FIXTURE: dict[str, Any] = json.loads(CONTRACT.read_text(encoding="utf-8"))
FOLDER_PATTERN = re.compile(FIXTURE["pattern"])


def _valid(folder: str) -> bool:
    return bool(FOLDER_PATTERN.match(folder)) and folder not in FIXTURE["reserved"]


def test_backend_max_length_matches_the_contract() -> None:
    assert repository_service._FOLDER_MAX_LENGTH == FIXTURE["max_length"]


@pytest.mark.parametrize("case", FIXTURE["sanitize_cases"], ids=lambda c: c["id"])
def test_safe_folder_sanitizes_like_the_contract(case: dict[str, Any]) -> None:
    folder = repository_service._safe_folder(case["name"])
    assert folder == case["expected"]
    assert _valid(folder)


@pytest.mark.parametrize("case", FIXTURE["validity_cases"], ids=lambda c: c["id"])
def test_pattern_validity_follows_the_contract(case: dict[str, Any]) -> None:
    assert _valid(case["folder"]) is case["valid"]


@pytest.mark.parametrize("case", FIXTURE["workspace_folders_cases"], ids=lambda c: c["id"])
def test_workspace_folders_follow_the_contract(case: dict[str, Any]) -> None:
    links = [ProjectRepository(id=uuid.uuid4(), repo_slug=slug) for slug in case["repo_slugs"]]
    folders = repository_service.workspace_folders(links)
    assert [folders[link.id] for link in links] == case["expected"]
    assert len(set(folders.values())) == len(links)
    assert all(_valid(folder) for folder in folders.values())


def test_backend_tests_do_not_copy_the_folder_pattern() -> None:
    """The pattern lives in the fixture only; a literal copy in another test drifts silently."""
    copies = [
        path.name
        for path in (ROOT / "backend" / "tests").glob("test_*.py")
        if path.name != Path(__file__).name and FIXTURE["pattern"] in path.read_text(encoding="utf-8")
    ]
    assert copies == []
