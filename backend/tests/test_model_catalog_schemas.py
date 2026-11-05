import pytest
from pydantic import ValidationError

from app.schemas.model_catalog import ModelCreate, ModelUpdate


def test_identifier_is_trimmed() -> None:
    assert ModelCreate(title=" Sonnet ", identifier="  claude-sonnet-4  ").identifier == "claude-sonnet-4"
    assert ModelCreate(title=" Sonnet ", identifier="x").title == "Sonnet"


@pytest.mark.parametrize("identifier", ["", "   ", "a b", "a\tb", "a\x00b", "-model", "  -model", "x" * 201])
def test_invalid_identifiers_are_rejected(identifier: str) -> None:
    with pytest.raises(ValidationError):
        ModelCreate(title="T", identifier=identifier)
    with pytest.raises(ValidationError):
        ModelUpdate(identifier=identifier)


def test_identifier_limit_is_inclusive() -> None:
    assert len(ModelCreate(title="T", identifier="x" * 200).identifier) == 200


def test_only_the_claude_harness_is_accepted() -> None:
    assert ModelCreate(title="T", identifier="x").harness == "claude"
    with pytest.raises(ValidationError):
        ModelCreate(title="T", identifier="x", harness="codex")
    with pytest.raises(ValidationError):
        ModelUpdate(harness="codex")


def test_update_validates_only_what_is_sent() -> None:
    assert ModelUpdate(title="New").model_dump(exclude_unset=True) == {"title": "New"}
    with pytest.raises(ValidationError):
        ModelUpdate(title="  ")
