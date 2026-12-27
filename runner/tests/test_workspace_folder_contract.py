"""Workspace folder rule shared with the backend (`contracts/workspace-folder-cases.json`, issue #447).

The backend's `tests/test_workspace_folder_contract.py` runs the same fixture against `_safe_folder` and
`workspace_folders`, so a change to the rule on one side breaks the other side's suite.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from agentic_runner.discover_worktree import FOLDER_MAX_LENGTH, FOLDER_PATTERN, safe_folder, valid_folder
from agentic_runner.executor import discover_repositories
from tests.test_executor import discover_job

FIXTURE_PATH = Path(__file__).resolve().parents[2] / "contracts" / "workspace-folder-cases.json"
FIXTURE: dict[str, Any] = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def test_runner_constants_match_the_contract() -> None:
    assert FOLDER_PATTERN.pattern == FIXTURE["pattern"]
    assert FOLDER_MAX_LENGTH == FIXTURE["max_length"]


@pytest.mark.parametrize("case", FIXTURE["sanitize_cases"], ids=lambda c: c["id"])
def test_safe_folder_sanitizes_like_the_contract(case: dict[str, Any]) -> None:
    folder = safe_folder(case["name"])
    assert folder == case["expected"]
    assert valid_folder(folder)


@pytest.mark.parametrize("case", FIXTURE["validity_cases"], ids=lambda c: c["id"])
def test_valid_folder_follows_the_contract(case: dict[str, Any]) -> None:
    assert valid_folder(case["folder"]) is case["valid"]


@pytest.mark.parametrize("case", FIXTURE["workspace_folders_cases"], ids=lambda c: c["id"])
def test_backend_folders_are_valid_for_the_runner(case: dict[str, Any]) -> None:
    """What the backend sends in `repositories[].folder` must be accepted as is by the runner."""
    assert all(valid_folder(folder) for folder in case["expected"])


@pytest.mark.parametrize("case", FIXTURE["legacy_fallback_cases"], ids=lambda c: c["id"])
def test_legacy_fallback_folder_follows_the_contract(case: dict[str, Any]) -> None:
    [entry] = discover_repositories(discover_job(repo_url=case["repo_url"]))
    assert entry["folder"] == case["expected"]
    assert valid_folder(entry["folder"])
