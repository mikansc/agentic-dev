from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class GitHubRepositoryRead(BaseModel):
    full_name: str
    html_url: str
    default_branch: str
    private: bool
    owner: str


class GitHubRepositoryList(BaseModel):
    repositories: list[GitHubRepositoryRead]
    # Where to install or configure the App when a repository is missing from the list.
    install_url: str
    truncated: bool


class GitHubPersonalOwner(BaseModel):
    login: str
    pat_configured: bool
    pat_updated_at: datetime | None


class GitHubOrganizationOwner(BaseModel):
    login: str
    avatar_url: str | None
    repository_selection: str | None
    # None when GitHub did not send the installation permissions.
    can_create_repositories: bool | None


class GitHubOwnerList(BaseModel):
    personal: GitHubPersonalOwner
    organizations: list[GitHubOrganizationOwner]
    install_url: str
    github_authorization_required: bool


class RepositoryAccessItem(BaseModel):
    repo_url: str
    label: str
    access: Literal["granted", "denied", "unknown"]


class RepositoryAccess(BaseModel):
    access: Literal["granted", "denied", "unknown"]
    repositories: list[RepositoryAccessItem] = []


class GitHubIssueRead(BaseModel):
    number: int
    title: str
    html_url: str
    labels: list[str]
    created_at: str
    comments: int
    body: str | None
    repository: str


class GitHubIssueList(BaseModel):
    items: list[GitHubIssueRead]
    next_page: int | None
    # GitHub's search stops at 1,000 results and may time out: there are issues this list will not reach.
    truncated: bool


class GitHubLabelList(BaseModel):
    items: list[str]
    truncated: bool


class GitHubLicenseOption(BaseModel):
    """One license GitHub accepts in `license_template` when creating a repository."""

    key: str
    name: str
    spdx_id: str | None = None
    url: str | None = None


class GitHubRepoOptions(BaseModel):
    """Options for a new repository, read from GitHub with a 24h in-memory cache (D5).

    `source` tells whether the lists came from GitHub or from the embedded fallback used when GitHub is
    unavailable or rate-limits the anonymous requests.
    """

    gitignore_templates: list[str]
    licenses: list[GitHubLicenseOption]
    source: Literal["github", "fallback"]
    fetched_at: datetime
