import uuid
from datetime import datetime
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

NAME_MAX = 200
URL_MAX = 500
TOKEN_MAX = 500


def _name(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("must not be blank")
    return value


def validate_base_url(value: str) -> str:
    """An http(s) URL with a host and no credentials; the token travels apart, never inside the URL."""
    value = value.strip()
    if not value:
        raise ValueError("must not be blank")
    if len(value) > URL_MAX:
        raise ValueError(f"must have at most {URL_MAX} characters")
    if any(ch.isspace() or not ch.isprintable() for ch in value):
        raise ValueError("must not contain spaces or control characters")
    try:
        parts = urlsplit(value)
        _ = parts.port  # raises ValueError on a malformed port
    except ValueError:
        raise ValueError("must be a valid URL") from None
    if parts.scheme not in ("http", "https"):
        raise ValueError("must start with http:// or https://")
    if not parts.hostname:
        raise ValueError("must have a host")
    if parts.username is not None or parts.password is not None:
        raise ValueError("must not contain credentials")
    return value


def _token(value: str) -> str:
    # The messages never repeat the value: it is a secret.
    value = value.strip()
    if not value:
        raise ValueError("must not be blank")
    if len(value) > TOKEN_MAX:
        raise ValueError(f"must have at most {TOKEN_MAX} characters")
    return value


class ProviderProfileCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=NAME_MAX)
    base_url: str
    token: str = Field(repr=False)

    check_name = field_validator("name")(_name)
    check_base_url = field_validator("base_url")(validate_base_url)
    check_token = field_validator("token")(_token)


class ProviderProfileUpdate(BaseModel):
    """Partial update. A token that is absent, `null` or blank keeps the stored one; a filled token replaces it."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=NAME_MAX)
    base_url: str | None = None
    token: str | None = Field(default=None, repr=False)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str | None) -> str | None:
        return None if value is None else _name(value)

    @field_validator("base_url")
    @classmethod
    def _base_url(cls, value: str | None) -> str | None:
        return None if value is None else validate_base_url(value)

    @field_validator("token")
    @classmethod
    def _token(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return _token(value)


class ProviderProfileRead(BaseModel):
    """What the API returns: whether a token is set, never the token (encrypted or not)."""

    id: uuid.UUID
    name: str
    base_url: str
    token_configured: bool
    created_at: datetime
    updated_at: datetime


class ProviderProfileModelRef(BaseModel):
    """A catalog model linked to a profile, as listed when the profile cannot be deleted."""

    id: uuid.UUID
    title: str
    identifier: str
