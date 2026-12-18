"""Contract cases shared with the frontend JSON editor (contracts/repo-template-cases.json)."""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.repo_template import RepoTemplateCreate

CASES: list[dict[str, Any]] = json.loads(
    (Path(__file__).resolve().parents[2] / "contracts" / "repo-template-cases.json").read_text(encoding="utf-8")
)


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["id"])
def test_repo_template_contract(case: dict[str, Any]) -> None:
    try:
        RepoTemplateCreate.model_validate(case["payload"])
        valid = True
    except ValidationError:
        valid = False
    assert valid is case["valid"]
