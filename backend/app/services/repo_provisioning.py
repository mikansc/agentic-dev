"""Create a GitHub repository from a rendered template and register its project (RF-06 to RF-09, D4).

The credential follows the owner: the user's own account (owner omitted or equal to their GitHub login)
uses the stored personal token through ``POST /user/repos``; any other owner is an organization and uses
the App user-to-server token through ``POST /orgs/{owner}/repos`` (D11).

Partial failures do not lose the project: a transient failure while writing the template files, or an App
that cannot see a repository created by a personal token, becomes a warning in the result. A missing App
permission while writing files stays a hard ``403 github_app_permission_missing`` (RF-08, D22); because the
repository already exists by then, the failure compensates it with a best-effort remote deletion (issue #338).
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.current_user import CurrentUser
from app.models import Project
from app.schemas.project import ProjectCreate
from app.schemas.repo_template import TemplateProjectDefaults
from app.services import github_auth, github_pat, projects, repo_access
from app.services.errors import (
    GitHubAppPermissionError,
    GitHubPatRequiredError,
    GitHubUnavailableError,
)
from app.services.github_client import GitHubRepo, get_github_client, install_url

logger = logging.getLogger(__name__)

TEMPLATE_COMMIT_MESSAGE = "chore: apply repository template"
PAT_REQUIRED_MESSAGE = "Configure um token pessoal do GitHub para criar repositórios na sua conta"
CACHE_PREWARM_MESSAGE = "O GitHub App ainda não enxerga o repositório recém-criado"


@dataclass(frozen=True)
class ProvisionRequest:
    """Everything the caller has already resolved: names, rendered files and the template defaults."""

    repo_name: str
    project_name: str
    owner: str | None = None
    description: str | None = None
    files: Mapping[str, str] = field(default_factory=dict)
    project_defaults: TemplateProjectDefaults = field(default_factory=TemplateProjectDefaults)
    gitignore_template: str | None = None
    license_template: str | None = None


@dataclass(frozen=True)
class ProvisionWarning:
    """A partial failure that must not stop the provisioning (RF-09)."""

    code: str
    detail: str = ""
    install_url: str | None = None

    def as_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"code": self.code, "detail": self.detail}
        if self.install_url is not None:
            data["install_url"] = self.install_url
        return data


@dataclass(frozen=True)
class ProvisionResult:
    project: Project
    repository: GitHubRepo
    warnings: list[ProvisionWarning] = field(default_factory=list)


async def _token_call[T](
    session: AsyncSession, user: CurrentUser, *, personal: bool, work: Callable[[str], Awaitable[T]]
) -> T:
    """Runs `work` with the PAT of a personal owner or with the App token of an organization."""
    if not personal:
        return await github_auth.call_as(session, user.id, work)
    token = await github_pat.get_access_token(session, user.id)
    if token is None:
        raise GitHubPatRequiredError(PAT_REQUIRED_MESSAGE)
    return await work(token)


async def _is_personal_owner(session: AsyncSession, user: CurrentUser, owner: str | None) -> bool:
    """An omitted owner always means the personal account; otherwise compare it with the GitHub login."""
    if owner is None:
        return True
    login = user.github_login
    if login is None:
        login = (await github_pat.read(session, user.id)).github_login
    return login is not None and owner.casefold() == login.casefold()


async def _delete_repository_best_effort(
    session: AsyncSession, user: CurrentUser, repository: GitHubRepo, *, personal: bool
) -> None:
    """Removes a repository that a failed provisioning left behind (issue #338).

    Uses the same credential as the creation and never raises: the original failure is what the caller sees.
    The personal path relies on a Classic PAT carrying ``delete_repo``, validated when the token is saved
    (``github_pat``). If a stored or fine-grained token still cannot delete, the orphan is left for a manual
    cleanup and the original error is unchanged.
    """
    _, _, repo_name = repository.full_name.partition("/")
    try:
        await _token_call(
            session,
            user,
            personal=personal,
            work=lambda token: get_github_client().delete_repo(
                token, repository.owner, repo_name, as_app=not personal
            ),
        )
    except Exception as exc:  # noqa: BLE001 - cleanup must never mask the original failure
        logger.warning("Could not delete the orphan repository %s: %s", repository.full_name, exc)


async def provision_repository(
    session: AsyncSession, user: CurrentUser, request: ProvisionRequest
) -> ProvisionResult:
    """Creates the repository, applies the template in one commit and registers the project."""
    client = get_github_client()
    defaults = request.project_defaults
    personal = await _is_personal_owner(session, user, request.owner)
    warnings: list[ProvisionWarning] = []

    if personal:
        repository = await _token_call(
            session,
            user,
            personal=True,
            work=lambda token: client.create_user_repo(
                token,
                request.repo_name,
                login=user.github_login,
                description=request.description,
                gitignore_template=request.gitignore_template,
                license_template=request.license_template,
            ),
        )
    else:
        assert request.owner is not None  # an omitted owner is always personal
        org = request.owner
        repository = await _token_call(
            session,
            user,
            personal=False,
            work=lambda token: client.create_org_repo(
                token,
                org,
                request.repo_name,
                description=request.description,
                gitignore_template=request.gitignore_template,
                license_template=request.license_template,
            ),
        )

    try:
        branch = repository.default_branch
        if defaults.default_branch != branch:
            try:
                renamed = await _token_call(
                    session,
                    user,
                    personal=personal,
                    work=lambda token: client.rename_branch(
                        token,
                        repository.owner,
                        request.repo_name,
                        branch,
                        defaults.default_branch,
                        as_app=not personal,
                    ),
                )
                branch = renamed or defaults.default_branch
            except (GitHubUnavailableError, GitHubAppPermissionError) as exc:
                # The repository already exists: a rename failure is reported, never fatal (D15).
                logger.warning("Could not rename %s branch %s: %s", repository.full_name, branch, exc)
                warnings.append(
                    ProvisionWarning(
                        code="branch_rename_failed",
                        detail=f"A branch inicial do repositório continua '{branch}': {exc}",
                    )
                )
        repository = replace(repository, default_branch=branch)

        if request.files:
            try:
                await _token_call(
                    session,
                    user,
                    personal=personal,
                    work=lambda token: client.commit_files(
                        token,
                        repository.owner,
                        request.repo_name,
                        branch,
                        request.files,
                        message=TEMPLATE_COMMIT_MESSAGE,
                        as_app=not personal,
                    ),
                )
            except GitHubAppPermissionError:
                # Missing Administration/Contents is a configuration error the caller must fix (RF-08).
                raise
            except GitHubUnavailableError as exc:
                logger.warning("Could not commit the template files of %s: %s", repository.full_name, exc)
                warnings.append(
                    ProvisionWarning(
                        code="template_files_commit_failed",
                        detail=f"O repositório foi criado, mas os arquivos do template não foram enviados: {exc}",
                    )
                )

        project = await projects.create_project(
            session,
            ProjectCreate(
                name=request.project_name,
                repo_url=repository.html_url,
                description=request.description,
                default_branch=branch,
            ),
            worktree_setup_command=defaults.worktree_setup_command,
            adr_dir=defaults.adr_dir,
        )
    except Exception:
        # Between the remote creation and the project registration any hard failure must not leave an
        # orphan repository (issue #338): roll back first so the cleanup can still use the session. A
        # rollback that fails must neither replace the original error nor skip the remote cleanup.
        try:
            await session.rollback()
        except Exception as rollback_error:  # noqa: BLE001 - the original failure is what the caller sees
            logger.warning(
                "Could not roll back the session before deleting %s: %s", repository.full_name, rollback_error
            )
        await _delete_repository_best_effort(session, user, repository, personal=personal)
        raise

    access = await repo_access.check_access(session, user, project.repo_url)
    if access == "granted":
        # The App has just seen the repository: the project's first screens need no extra round trip.
        repo_access.remember_access(user.id, project.repo_url, "granted")
    elif access == "denied":
        logger.warning("The GitHub App cannot see %s after provisioning", project.repo_url)
        warnings.append(
            ProvisionWarning(
                code="github_app_access_missing",
                detail=CACHE_PREWARM_MESSAGE,
                install_url=install_url(),
            )
        )

    return ProvisionResult(project=project, repository=repository, warnings=warnings)
