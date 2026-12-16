import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

GitHubPatType = Literal["classic", "fine-grained"]

TOKEN_MAX = 500


def _token(value: str) -> str:
    # The messages never repeat the value: it is a secret.
    value = value.strip()
    if not value:
        raise ValueError("must not be blank")
    if len(value) > TOKEN_MAX:
        raise ValueError(f"must have at most {TOKEN_MAX} characters")
    return value


class GitHubPatWrite(BaseModel):
    """Body of PUT /me/github-pat: the token is write-only and never returned."""

    model_config = ConfigDict(extra="forbid")

    token: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=TOKEN_MAX)] = Field(
        repr=False
    )

    check_token = field_validator("token")(_token)


class GitHubPatRead(BaseModel):
    """The stored PAT metadata, never the token itself. `configured` is false when there is none."""

    configured: bool
    token_type: GitHubPatType | None = None
    github_login: str | None = None
    scopes: list[str] = Field(default_factory=list)
    updated_at: datetime | None = None
