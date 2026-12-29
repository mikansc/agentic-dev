import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.github import GitHubRepositoryRead
from app.schemas.project import (
    MAX_DEFAULT_BRANCH,
    ProjectRead,
    ProjectRepositoryRead,
    _normalize_description,
    _validate_adr_dir,
    normalize_name,
    validate_default_branch,
)
from app.schemas.project import validate_default_branch as validate_default_branch

BUILTIN_TEMPLATE_VARIABLES: frozenset[str] = frozenset(
    {"repo_name", "owner", "project_name", "description", "default_branch"}
)
PARAMETER_NAME_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")
# GitHub's own rules for repository names and account logins (owners).
GITHUB_REPO_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
GITHUB_OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?$")
MAX_REPO_NAME = 100
MAX_OWNER = 100
MAX_CATALOG_KEY = 200

MAX_TEMPLATE_FILES = 100
MAX_FILE_BYTES = 256 * 1024
MAX_TOTAL_BYTES = 1024 * 1024

TemplateParameterType = Literal["string", "boolean", "select"]


def _validate_template_name(value: str) -> str:
    value = normalize_name(value)
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ValueError("name must not contain control characters")
    return value


def validate_template_file_path(path: str) -> str:
    """Validate and normalize a relative POSIX file path inside a template (RNF-05)."""
    if not isinstance(path, str):
        raise ValueError("file path must be a string")
    if "\x00" in path or any(ord(ch) < 32 or ord(ch) == 127 for ch in path):
        raise ValueError("file path must not contain control characters")
    stripped = path.strip()
    if not stripped or stripped != path:
        raise ValueError("file path must not be blank or have leading/trailing whitespace")
    if "\\" in path:
        raise ValueError("file path must use '/' separators, not '\\'")
    if path.startswith("/") or path.startswith("~"):
        raise ValueError("file path must be relative")
    if path.endswith("/") or "//" in path:
        raise ValueError("file path must not end with '/' or contain empty segments")
    parts = path.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError("file path must not contain '.', '..' or empty segments")
    if parts[0].lower() == ".git":
        raise ValueError("file path must not target '.git/'")
    return path


class TemplateParameterSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    type: TemplateParameterType
    label: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=500)
    required: bool = False
    default: str | bool | None = None
    options: list[str] | None = None

    _check_label = field_validator("label", mode="before")(_normalize_description)
    _check_description = field_validator("description", mode="before")(_normalize_description)

    @field_validator("name")
    @classmethod
    def _check_name(cls, value: str) -> str:
        value = value.strip()
        if not PARAMETER_NAME_RE.match(value):
            raise ValueError("parameter name must be a valid identifier ([a-zA-Z_][a-zA-Z0-9_]*)")
        if value in BUILTIN_TEMPLATE_VARIABLES:
            raise ValueError(f"parameter name '{value}' collides with built-in variable")
        return value

    @model_validator(mode="after")
    def _check_type_constraints(self) -> "TemplateParameterSpec":
        if self.type == "select":
            if not self.options:
                raise ValueError("select parameter requires non-empty options")
            cleaned: list[str] = []
            seen: set[str] = set()
            for opt in self.options:
                item = opt.strip()
                if not item:
                    raise ValueError("select options must not contain blank values")
                if item in seen:
                    raise ValueError(f"duplicate select option '{item}'")
                seen.add(item)
                cleaned.append(item)
            self.options = cleaned
            if self.default is not None:
                if not isinstance(self.default, str) or self.default not in seen:
                    raise ValueError("select parameter default must be one of options")
        else:
            if self.options is not None:
                raise ValueError("options is only allowed for 'select' parameters")
            if self.default is not None:
                if self.type == "boolean" and not isinstance(self.default, bool):
                    raise ValueError("boolean parameter default must be a boolean")
                if self.type == "string" and not isinstance(self.default, str):
                    raise ValueError("string parameter default must be a string")
        return self


class TemplateProjectDefaults(BaseModel):
    model_config = ConfigDict(extra="forbid")

    default_branch: str = Field(default="main", min_length=1, max_length=MAX_DEFAULT_BRANCH)
    worktree_setup_command: str | None = Field(default=None, max_length=2000)
    adr_dir: str = Field(default="docs/adr", max_length=200)

    _check_adr_dir = field_validator("adr_dir")(_validate_adr_dir)
    _check_setup_command = field_validator("worktree_setup_command", mode="before")(_normalize_description)
    _check_default_branch = field_validator("default_branch")(validate_default_branch)


class TemplateDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parameters: list[TemplateParameterSpec] = Field(default_factory=list)
    files: dict[str, str] = Field(default_factory=dict)
    project_defaults: TemplateProjectDefaults = Field(default_factory=TemplateProjectDefaults)

    @field_validator("parameters")
    @classmethod
    def _check_unique_parameters(cls, value: list[TemplateParameterSpec]) -> list[TemplateParameterSpec]:
        seen: set[str] = set()
        for param in value:
            if param.name in seen:
                raise ValueError(f"duplicate parameter name '{param.name}'")
            seen.add(param.name)
        return value

    @field_validator("files")
    @classmethod
    def _check_files(cls, value: dict[str, str]) -> dict[str, str]:
        if len(value) > MAX_TEMPLATE_FILES:
            raise ValueError(f"template cannot contain more than {MAX_TEMPLATE_FILES} files")
        total_bytes = 0
        normalized: dict[str, str] = {}
        for raw_path, content in value.items():
            path = validate_template_file_path(raw_path)
            if path in normalized:
                raise ValueError(f"duplicate file path '{path}'")
            try:
                encoded = content.encode("utf-8")
            except UnicodeEncodeError as exc:
                raise ValueError(f"file '{path}' content must be valid UTF-8") from exc
            size = len(encoded)
            if size > MAX_FILE_BYTES:
                raise ValueError(f"file '{path}' exceeds {MAX_FILE_BYTES} bytes limit")
            total_bytes += size
            if total_bytes > MAX_TOTAL_BYTES:
                raise ValueError(f"total template files size exceeds {MAX_TOTAL_BYTES} bytes limit")
            normalized[path] = content
        return normalized


class RepoTemplateCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    definition: TemplateDefinition = Field(default_factory=TemplateDefinition)

    _check_name = field_validator("name")(_validate_template_name)
    _check_description = field_validator("description", mode="before")(_normalize_description)


class RepoTemplateUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    definition: TemplateDefinition | None = None

    _check_description = field_validator("description", mode="before")(_normalize_description)

    @field_validator("name")
    @classmethod
    def _check_name(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("name must not be null")
        return _validate_template_name(value)

    @field_validator("definition")
    @classmethod
    def _check_definition(cls, value: TemplateDefinition | None) -> TemplateDefinition:
        if value is None:
            raise ValueError("definition must not be null")
        return value


class RepoTemplateRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    is_builtin: bool
    definition: TemplateDefinition
    created_at: datetime
    updated_at: datetime


def validate_repo_name(value: str) -> str:
    """A GitHub repository name; public so the provisioning service validates before any remote call (D11)."""
    value = value.strip()
    if not value:
        raise ValueError("repo_name must not be blank")
    if not GITHUB_REPO_NAME_RE.match(value) or value in (".", ".."):
        raise ValueError("repo_name must contain only letters, digits, '.', '-' and '_'")
    return value


def validate_owner(value: str | None) -> str | None:
    """A GitHub account login; public for the same pre-GitHub validation as `validate_repo_name` (D11)."""
    if value is None:
        return None
    value = value.strip()
    if not value or not GITHUB_OWNER_RE.match(value):
        raise ValueError("owner must be a GitHub account login (letters, digits and '-')")
    return value


def _validate_optional_key(value: str | None) -> str | None:
    """A `.gitignore` template name or a license key; blank means "not chosen"."""
    if value is None:
        return None
    value = value.strip()
    if not value:
        return None
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ValueError("value must not contain control characters")
    return value


class ProjectDefaultsOverride(BaseModel):
    """Fields of `project_defaults` the caller may override; omitted fields keep the template's value."""

    model_config = ConfigDict(extra="forbid")

    default_branch: str | None = Field(default=None, max_length=MAX_DEFAULT_BRANCH)
    worktree_setup_command: str | None = Field(default=None, max_length=2000)
    adr_dir: str | None = Field(default=None, max_length=200)

    _check_setup_command = field_validator("worktree_setup_command", mode="before")(_normalize_description)

    @field_validator("adr_dir")
    @classmethod
    def _check_adr_dir(cls, value: str | None) -> str | None:
        return None if value is None else _validate_adr_dir(value)

    @field_validator("default_branch")
    @classmethod
    def _check_default_branch(cls, value: str | None) -> str | None:
        return None if value is None else validate_default_branch(value)

    @model_validator(mode="after")
    def _check_explicit_nulls(self) -> "ProjectDefaultsOverride":
        # These two are NOT NULL in the project; an explicit null is a validation error, not "keep the default".
        for field in ("default_branch", "adr_dir"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} must not be null")
        return self


class _TemplateInstantiationBase(BaseModel):
    """Shared template instantiation fields for new projects or existing project repositories."""

    model_config = ConfigDict(extra="forbid")

    template_id: uuid.UUID | None = None
    template_name: str | None = Field(default=None, min_length=1, max_length=200)
    owner: str | None = None
    repo_name: str = Field(min_length=1, max_length=MAX_REPO_NAME)
    description: str | None = None
    gitignore_template: str | None = Field(default=None, max_length=MAX_CATALOG_KEY)
    license_template: str | None = Field(default=None, max_length=MAX_CATALOG_KEY)
    parameters: dict[str, str | bool] = Field(default_factory=dict)
    project_defaults: ProjectDefaultsOverride | None = None

    _check_repo = field_validator("repo_name")(validate_repo_name)
    _check_owner = field_validator("owner")(validate_owner)
    _check_description = field_validator("description", mode="before")(_normalize_description)
    _check_gitignore = field_validator("gitignore_template")(_validate_optional_key)
    _check_license = field_validator("license_template")(_validate_optional_key)

    @field_validator("template_name")
    @classmethod
    def _check_template_name(cls, value: str | None) -> str | None:
        return None if value is None else normalize_name(value)


class ProjectFromTemplateCreate(_TemplateInstantiationBase):
    """Instantiation of one template as a new repository and project (RF-06, D5)."""

    project_name: str | None = Field(default=None, min_length=1, max_length=200)
    write_adrs: bool = True

    @field_validator("project_name")
    @classmethod
    def _check_project_name(cls, value: str | None) -> str | None:
        return None if value is None else normalize_name(value)


class ProjectRepositoryFromTemplateCreate(_TemplateInstantiationBase):
    """Instantiation of one template as a new repository linked to an existing project (RF-03, D16)."""

    alias: str | None = Field(default=None, max_length=200)

    @field_validator("alias")
    @classmethod
    def _check_alias(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class ProvisioningWarningRead(BaseModel):
    """A partial failure of the provisioning, returned instead of aborting the request (RF-09)."""

    code: str
    detail: str = ""
    install_url: str | None = None


class ProjectFromTemplateRead(BaseModel):
    project: ProjectRead
    repository: GitHubRepositoryRead
    warnings: list[ProvisioningWarningRead]


class ProjectRepositoryFromTemplateRead(BaseModel):
    repository: ProjectRepositoryRead
    github: GitHubRepositoryRead
    warnings: list[ProvisioningWarningRead]
