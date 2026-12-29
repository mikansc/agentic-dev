import uuid
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas.model_catalog import ModelCreate, ModelUpdate, ModelUsage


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


def test_only_registered_harnesses_are_accepted() -> None:
    assert ModelCreate(title="T", identifier="x").harness == "claude"
    assert ModelCreate(title="T", identifier="x", harness="codex").harness == "codex"
    with pytest.raises(ValidationError):
        ModelCreate(title="T", identifier="x", harness="unknown-cli")
    with pytest.raises(ValidationError):
        ModelUpdate(harness="codex")  # type: ignore[call-arg]


def test_litellm_harness_requires_profile_and_harness_is_immutable_on_update() -> None:
    profile_id = uuid.uuid4()
    litellm_model = ModelCreate(title="Gemini", identifier="gemini-2.5-flash", harness="litellm", provider_profile_id=profile_id)
    assert litellm_model.harness == "litellm"
    assert litellm_model.provider_profile_id == profile_id

    with pytest.raises(ValidationError):
        ModelCreate(title="Gemini", identifier="gemini-2.5-flash", harness="litellm")

    for h in ("claude", "litellm", "codex"):
        with pytest.raises(ValidationError):
            ModelUpdate(harness=h)  # type: ignore[call-arg]


def test_instructor_mode_defaults_to_auto_and_validates_choices() -> None:
    assert ModelCreate(title="T", identifier="x").instructor_mode == "auto"
    for mode in ("auto", "tools", "json", "md_json"):
        assert ModelCreate(title="T", identifier="x", instructor_mode=mode).instructor_mode == mode
        assert ModelUpdate(instructor_mode=mode).instructor_mode == mode
    with pytest.raises(ValidationError):
        ModelCreate(title="T", identifier="x", instructor_mode="xml")
    with pytest.raises(ValidationError):
        ModelUpdate(instructor_mode="xml")


def test_update_validates_only_what_is_sent() -> None:
    assert ModelUpdate(title="New").model_dump(exclude_unset=True) == {"title": "New"}
    with pytest.raises(ValidationError):
        ModelUpdate(title="  ")


def test_non_anthropic_identifier_with_claude_harness_is_accepted() -> None:
    assert ModelCreate(title="GPT-5", identifier="openai/gpt-5").identifier == "openai/gpt-5"
    assert ModelUpdate(identifier="openai/gpt-5").identifier == "openai/gpt-5"


def test_prices_come_in_pairs() -> None:
    assert ModelCreate(title="T", identifier="x", input_price_per_mtok="3", output_price_per_mtok="15.5").output_price_per_mtok == Decimal("15.5")
    assert ModelCreate(title="T", identifier="x").input_price_per_mtok is None
    with pytest.raises(ValidationError):
        ModelCreate(title="T", identifier="x", input_price_per_mtok="3")
    with pytest.raises(ValidationError):
        ModelUpdate(output_price_per_mtok="3")
    with pytest.raises(ValidationError):
        ModelUpdate(input_price_per_mtok="3", output_price_per_mtok=None)
    cleared = ModelUpdate(input_price_per_mtok=None, output_price_per_mtok=None)
    assert cleared.model_dump(exclude_unset=True) == {"input_price_per_mtok": None, "output_price_per_mtok": None}


@pytest.mark.parametrize("price", ["-1", "-0.000001", "NaN", "Infinity", "1.1234567", "100000000"])
def test_invalid_prices_are_rejected(price: str) -> None:
    with pytest.raises(ValidationError):
        ModelCreate(title="T", identifier="x", input_price_per_mtok=price, output_price_per_mtok="1")


def test_price_limits_are_inclusive() -> None:
    model = ModelCreate(title="T", identifier="x", input_price_per_mtok="0", output_price_per_mtok="99999999.999999")
    assert model.output_price_per_mtok == Decimal("99999999.999999")


def test_available_efforts_are_a_list_and_default_to_empty() -> None:
    assert ModelCreate(title="T", identifier="x").available_efforts == []
    assert ModelCreate(title="T", identifier="x", available_efforts=["max", "low"]).available_efforts == ["max", "low"]
    # PATCH distinguishes "not sent" (None) from an explicit empty list, which clears the field.
    assert ModelUpdate().available_efforts is None
    assert ModelUpdate(available_efforts=[]).available_efforts == []
    assert ModelUpdate(title="New").model_dump(exclude_unset=True) == {"title": "New"}
    with pytest.raises(ValidationError):
        ModelCreate(title="T", identifier="x", available_efforts="low")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        ModelUpdate(available_efforts="low")  # type: ignore[arg-type]


def test_model_usage_accepts_nullable_project_for_global_agents() -> None:
    agent_id = uuid.uuid4()
    global_usage = ModelUsage(project_id=None, project_name=None, agent_id=agent_id, agent_name="GlobalDev")
    assert global_usage.project_id is None
    assert global_usage.project_name is None

    project_id = uuid.uuid4()
    local_usage = ModelUsage(project_id=project_id, project_name="Alpha", agent_id=agent_id, agent_name="LocalDev")
    assert local_usage.project_id == project_id
    assert local_usage.project_name == "Alpha"
