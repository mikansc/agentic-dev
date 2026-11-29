import pytest
from pydantic import ValidationError

from app.schemas.provider_profiles import ProviderProfileCreate, ProviderProfileRead, ProviderProfileUpdate


def create(**fields: str) -> ProviderProfileCreate:
    return ProviderProfileCreate(**{"name": "GLM", "base_url": "https://api.example.com/anthropic", "token": "secret", **fields})


def test_values_are_trimmed() -> None:
    profile = create(name="  GLM ", base_url=" https://api.example.com/x ", token=" secret ")
    assert (profile.name, profile.base_url, profile.token) == ("GLM", "https://api.example.com/x", "secret")


@pytest.mark.parametrize(
    "url",
    [
        "api.example.com",
        "ftp://api.example.com",
        "file:///etc/passwd",
        "https://",
        "https://user@api.example.com",
        "https://user:pass@api.example.com",
        "https://:pass@api.example.com",
        "https://api.example.com:notaport",
        "https://api example.com",
        "https://" + "a" * 500 + ".com",
    ],
)
def test_invalid_urls_are_rejected(url: str) -> None:
    with pytest.raises(ValidationError):
        create(base_url=url)
    with pytest.raises(ValidationError):
        ProviderProfileUpdate(base_url=url)


@pytest.mark.parametrize("url", ["", "   "])
def test_blank_urls_normalize_to_none_for_cloud_and_fail_for_required_url_providers(url: str) -> None:
    assert create(base_url=url).base_url is None
    assert ProviderProfileUpdate(base_url=url).base_url is None
    for provider in ("ollama", "openai_compatible"):
        with pytest.raises(ValidationError):
            create(provider=provider, base_url=url)


@pytest.mark.parametrize("url", ["http://localhost:8080", "https://api.example.com/anthropic", "http://10.0.0.1/v1"])
def test_http_and_https_urls_are_accepted(url: str) -> None:
    assert create(base_url=url).base_url == url


@pytest.mark.parametrize("token", ["", "   ", "x" * 501])
def test_create_rejects_blank_or_huge_token(token: str) -> None:
    with pytest.raises(ValidationError):
        create(token=token)


def test_create_requires_a_token() -> None:
    with pytest.raises(ValidationError):
        ProviderProfileCreate(name="GLM", base_url="https://api.example.com")  # type: ignore[call-arg]


@pytest.mark.parametrize("fields", [{}, {"token": None}, {"token": ""}, {"token": "   "}])
def test_update_without_a_usable_token_keeps_the_stored_one(fields: dict[str, str | None]) -> None:
    assert ProviderProfileUpdate(name="New", **fields).token is None


def test_update_with_a_token_replaces_it() -> None:
    assert ProviderProfileUpdate(token=" new ").token == "new"


def test_update_rejects_a_blank_name_and_an_oversized_token() -> None:
    with pytest.raises(ValidationError):
        ProviderProfileUpdate(name="  ")
    with pytest.raises(ValidationError):
        ProviderProfileUpdate(token="x" * 501)


def test_the_token_is_not_shown_in_repr_nor_in_validation_messages() -> None:
    assert "secret" not in repr(create())
    with pytest.raises(ValidationError) as error:
        create(token="s" * 501)
    assert "ssss" not in str([{"loc": e["loc"], "msg": e["msg"]} for e in error.value.errors()])


def test_read_has_no_token_field() -> None:
    assert "token" not in ProviderProfileRead.model_fields
    assert "token_encrypted" not in ProviderProfileRead.model_fields
    assert "token_configured" in ProviderProfileRead.model_fields
