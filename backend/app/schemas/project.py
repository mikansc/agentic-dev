import re
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

GITHUB_URL_RE = re.compile(
    r"^(https://github\.com/|git@github\.com:)[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?(\.git)?/?$"
)


def _validate_repo_url(value: str) -> str:
    value = value.strip()
    if not GITHUB_URL_RE.match(value):
        raise ValueError("repo_url must be a GitHub repository URL (https://github.com/<owner>/<repo>)")
    return value


def _normalize_name(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("name must not be blank")
    return value


def _normalize_description(value: object) -> object:
    # Blank descriptions mean "no description".
    return None if isinstance(value, str) and not value.strip() else value


def _validate_adr_dir(value: str | None) -> str:
    """A relative directory of the repository, without `..` (feature 029): where the epic ADRs go."""
    if value is None:
        raise ValueError("adr_dir must not be null")
    value = value.strip().strip("/")
    parts = value.split("/")
    if not value or value.startswith("~") or "\\" in value or any(p in ("", ".", "..") for p in parts):
        raise ValueError("adr_dir must be a relative directory of the repository, without '..'")
    return value


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    repo_url: str
    description: str | None = None
    default_branch: str = Field(default="main", min_length=1, max_length=200)

    _check_repo = field_validator("repo_url")(_validate_repo_url)
    _check_name = field_validator("name")(_normalize_name)
    _check_description = field_validator("description", mode="before")(_normalize_description)


class ProjectUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    repo_url: str | None = None
    description: str | None = None
    default_branch: str | None = Field(default=None, min_length=1, max_length=200)
    # Feature 028: slots per runner and the command run once in each new job worktree.
    max_parallel: int | None = Field(default=None, ge=1, le=8)
    worktree_setup_command: str | None = Field(default=None, max_length=2000)
    # Feature 029: where the approved epics' ADRs are written in the repository.
    adr_dir: str | None = Field(default=None, max_length=200)

    _check_description = field_validator("description", mode="before")(_normalize_description)
    _check_adr_dir = field_validator("adr_dir")(_validate_adr_dir)
    _check_setup_command = field_validator("worktree_setup_command", mode="before")(_normalize_description)

    @field_validator("max_parallel")
    @classmethod
    def _check_max_parallel(cls, value: int | None) -> int:
        # The field may be omitted, but an explicit null would violate NOT NULL (FR-013).
        if value is None:
            raise ValueError("max_parallel must not be null")
        return value

    @field_validator("repo_url")
    @classmethod
    def _check_repo(cls, value: str | None) -> str | None:
        return None if value is None else _validate_repo_url(value)

    @field_validator("name")
    @classmethod
    def _check_name(cls, value: str | None) -> str:
        # The field may be omitted, but an explicit null would violate NOT NULL.
        if value is None:
            raise ValueError("name must not be null")
        return _normalize_name(value)


class ProjectRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    repo_url: str
    default_branch: str
    created_at: datetime
    updated_at: datetime
    runner_token_prefix: str | None = None
    runner_online: bool = False
    runners: list[str] = Field(default_factory=list)
    max_parallel: int
    worktree_setup_command: str | None
    adr_dir: str = "docs/adr"


class ProjectCreated(ProjectRead):
    # Plaintext token, returned only once.
    runner_token: str


class RunnerTokenIssued(BaseModel):
    runner_token: str
    runner_token_prefix: str
