import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

GitHubPatType = Literal["classic", "fine-grained"]

TOKEN_MAX = 500


class GitHubPatWrite(BaseModel):
    """Body of PUT /me/github-pat: the token is write-only and never returned."""

    model_config = ConfigDict(extra="forbid")

    # The validation messages never repeat the value: it is a secret (main.py redacts the input too).
    token: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=TOKEN_MAX)] = Field(
        repr=False
    )


class GitHubPatRead(BaseModel):
    """The stored PAT metadata, never the token itself. `configured` is false when there is none."""

    configured: bool
    token_type: GitHubPatType | None = None
    github_login: str | None = None
    scopes: list[str] = Field(default_factory=list)
    updated_at: datetime | None = None
