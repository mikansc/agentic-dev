import re
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

GITHUB_URL_RE = re.compile(
    r"^(https://github\.com/|git@github\.com:)[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?(\.git)?/?$"
)
# `ProjectCreate.name` limit, shared with the provisioning service's pre-GitHub validation (D11).
MAX_PROJECT_NAME = 200
# `ProjectCreate.default_branch` limit, shared with the template default branch validators (D11).
MAX_DEFAULT_BRANCH = 200


def _validate_repo_url(value: str) -> str:
    value = value.strip()
    if not GITHUB_URL_RE.match(value):
        raise ValueError("repo_url must be a GitHub repository URL (https://github.com/<owner>/<repo>)")
    return value


def normalize_name(value: str) -> str:
    """Strips a project name and refuses a blank one; also used by the provisioning service (D11)."""
    value = value.strip()
    if not value:
        raise ValueError("name must not be blank")
    return value


def validate_default_branch(value: str) -> str:
    """Normalizes a default branch and refuses names GitHub would reject (D11).

    Git refs cannot hold whitespace or control characters (incl. DEL); the length check is reachable
    from the provisioning service, whose template defaults carry no `Field(max_length=...)`.
    """
    value = value.strip()
    if not value or any(ch.isspace() or not ch.isprintable() for ch in value):
        raise ValueError("default_branch must not be blank or contain whitespace/control characters")
    if len(value) > MAX_DEFAULT_BRANCH:
        raise ValueError(f"default_branch must have at most {MAX_DEFAULT_BRANCH} characters")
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


class ProjectRepositoryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    repo_url: str
    alias: str | None = Field(default=None, max_length=200)
    default_branch: str = Field(default="main", min_length=1, max_length=MAX_DEFAULT_BRANCH)
    worktree_setup_command: str | None = Field(default=None, max_length=2000)
    adr_dir: str = Field(default="docs/adr", max_length=200)

    _check_repo = field_validator("repo_url")(_validate_repo_url)
    _check_default_branch = field_validator("default_branch")(validate_default_branch)
    _check_description = field_validator("worktree_setup_command", mode="before")(_normalize_description)
    _check_adr_dir = field_validator("adr_dir")(_validate_adr_dir)

    @field_validator("alias")
    @classmethod
    def _check_alias(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class ProjectRepositoryUpdate(BaseModel):
    """Editable configuration of one link; `repo_url` is immutable (D2)."""

    model_config = ConfigDict(extra="forbid")

    alias: str | None = Field(default=None, max_length=200)
    default_branch: str | None = Field(default=None, min_length=1, max_length=MAX_DEFAULT_BRANCH)
    worktree_setup_command: str | None = Field(default=None, max_length=2000)
    adr_dir: str | None = Field(default=None, max_length=200)

    _check_setup_command = field_validator("worktree_setup_command", mode="before")(_normalize_description)

    @field_validator("alias")
    @classmethod
    def _check_alias(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @field_validator("default_branch")
    @classmethod
    def _check_default_branch(cls, value: str | None) -> str:
        # Explicit null on this NOT NULL field is refused; omitted fields stay untouched.
        if value is None:
            raise ValueError("default_branch must not be null")
        return validate_default_branch(value)

    @field_validator("adr_dir")
    @classmethod
    def _check_adr(cls, value: str | None) -> str | None:
        if value is None:
            raise ValueError("adr_dir must not be null")
        return _validate_adr_dir(value)


class ProjectRepositoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    repo_url: str
    repo_slug: str
    alias: str | None
    label: str
    default_branch: str
    worktree_setup_command: str | None
    adr_dir: str = "docs/adr"
    position: int
    unlinked_at: datetime | None = None
    unlinked_by_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=MAX_PROJECT_NAME)
    repositories: list[ProjectRepositoryCreate] = Field(min_length=1)
    description: str | None = None
    write_adrs: bool = True

    _check_name = field_validator("name")(normalize_name)
    _check_description = field_validator("description", mode="before")(_normalize_description)


class ProjectUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=MAX_PROJECT_NAME)
    description: str | None = None
    write_adrs: bool | None = None

    _check_description = field_validator("description", mode="before")(_normalize_description)

    @field_validator("name")
    @classmethod
    def _check_name(cls, value: str | None) -> str:
        # The field may be omitted, but an explicit null would violate NOT NULL.
        if value is None:
            raise ValueError("name must not be null")
        return normalize_name(value)

    @field_validator("write_adrs")
    @classmethod
    def _check_write_adrs(cls, value: bool | None) -> bool:
        # The field may be omitted, but an explicit null would violate NOT NULL.
        if value is None:
            raise ValueError("write_adrs must not be null")
        return value


class ProjectRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    write_adrs: bool
    repositories: list[ProjectRepositoryRead] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
