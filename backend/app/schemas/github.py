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


class RepositoryAccess(BaseModel):
    access: Literal["granted", "denied", "unknown"]


class GitHubIssueRead(BaseModel):
    number: int
    title: str
    html_url: str
    labels: list[str]
    created_at: str
    comments: int
    body: str | None


class GitHubIssueList(BaseModel):
    items: list[GitHubIssueRead]
    next_page: int | None
    # GitHub's search stops at 1,000 results and may time out: there are issues this list will not reach.
    truncated: bool


class GitHubLabelList(BaseModel):
    items: list[str]
    truncated: bool
