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
