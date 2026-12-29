"""Create a GitHub repository from a rendered template and register its project (RF-06 to RF-09, D4).

The credential follows the owner: the user's own account (owner omitted or equal to their GitHub login)
uses the stored personal token through ``POST /user/repos``; any other owner is an organization and uses
the App user-to-server token through ``POST /orgs/{owner}/repos`` (D11).

Partial failures do not lose the project: a transient failure while writing the template files, or an App
that cannot see a repository created by a personal token, becomes a warning in the result. A missing App
permission while writing files stays a hard ``403 github_app_permission_missing`` (RF-08, D22); because the
repository already exists by then, the failure compensates it with a best-effort remote deletion (#338).

The request is validated before any GitHub call, so an invalid name never creates a remote repository (D11).
A fatal failure after the repository exists but before the project is committed rolls the repository back in
best effort (D12). A creation whose answer was lost (timeout or 5xx) is also probed and, when GitHub did
create the repository, it is removed in best effort so the retry does not receive a 409. The probe never
deletes a repository older than the attempt or one a saved project points at (N1, R2). When the DELETE
itself fails — a classic PAT with only the `repo` scope cannot delete repositories — the error carries a
`repository_leftover` field so the caller can tell the user to remove it; a non-domain failure is wrapped
in `provisioning_failed` for the same reason (N2, R3).
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any, overload

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.current_user import CurrentUser
from app.models import Project, ProjectRepository
from app.models.mixins import utcnow
from app.schemas.project import (
    MAX_PROJECT_NAME,
    ProjectCreate,
    ProjectRepositoryCreate,
    normalize_name,
    validate_default_branch,
)
from app.schemas.repo_template import (
    MAX_REPO_NAME,
    TemplateProjectDefaults,
    validate_owner,
    validate_repo_name,
)
from app.services import github_auth, github_pat, projects, repo_access
from app.services.errors import (
    DomainError,
    GitHubAppPermissionError,
    GitHubPatPermissionError,
    GitHubPatRequiredError,
    GitHubUnavailableError,
    ProvisioningFailedError,
    ValidationFailed,
)
from app.services.github_client import GitHubClient, GitHubRepo, get_github_client, install_url

logger = logging.getLogger(__name__)

TEMPLATE_COMMIT_MESSAGE = "chore: apply repository template"
PAT_REQUIRED_MESSAGE = "Configure um token pessoal do GitHub para criar repositórios na sua conta"
CACHE_PREWARM_MESSAGE = "O GitHub App ainda não enxerga o repositório recém-criado"
# GitHub's `created_at` has second precision; a small difference between its clock and ours must not make a
# repository created by this attempt look older than it is.
LOST_CREATION_CLOCK_SKEW = timedelta(minutes=1)


@dataclass(frozen=True)
class ProvisionRequest:
    """Everything the caller has already resolved: names, rendered files and the template defaults."""

    repo_name: str
    project_name: str | None = None
    owner: str | None = None
    description: str | None = None
    files: Mapping[str, str] = field(default_factory=dict)
    project_defaults: TemplateProjectDefaults = field(default_factory=TemplateProjectDefaults)
    gitignore_template: str | None = None
    license_template: str | None = None
    write_adrs: bool = True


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
class ProvisionResult[T]:
    registered: T
    repository: GitHubRepo
    warnings: list[ProvisionWarning] = field(default_factory=list)


type RegisterStep[T] = Callable[[AsyncSession, GitHubRepo], Awaitable[T]]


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


def _validated_request(request: ProvisionRequest, *, require_project_name: bool = True) -> ProvisionRequest:
    """Validates and normalizes what the project schema requires before touching GitHub (D11).

    The public schema already validates an API request, but the service is also called directly; doing it
    here guarantees an invalid name or owner never creates a remote repository that would be left orphan.
    """
    errors: list[dict[str, Any]] = []
    try:
        repo_name = validate_repo_name(request.repo_name)
        if len(repo_name) > MAX_REPO_NAME:
            raise ValueError(f"repo_name must have at most {MAX_REPO_NAME} characters")
    except ValueError as exc:
        errors.append({"loc": ["repo_name"], "msg": str(exc)})
        repo_name = request.repo_name
    project_name = request.project_name
    if require_project_name or request.project_name is not None:
        try:
            if request.project_name is None:
                raise ValueError("project_name is required")
            project_name = normalize_name(request.project_name)
            if len(project_name) > MAX_PROJECT_NAME:
                raise ValueError(f"project_name must have at most {MAX_PROJECT_NAME} characters")
        except ValueError as exc:
            errors.append({"loc": ["project_name"], "msg": str(exc)})
            project_name = request.project_name
    try:
        owner = validate_owner(request.owner)
    except ValueError as exc:
        errors.append({"loc": ["owner"], "msg": str(exc)})
        owner = request.owner
    defaults = request.project_defaults
    try:
        default_branch = validate_default_branch(defaults.default_branch)
    except ValueError as exc:
        errors.append({"loc": ["project_defaults", "default_branch"], "msg": str(exc)})
        default_branch = defaults.default_branch
    if errors:
        raise ValidationFailed("Invalid provisioning request", errors=errors)
    return replace(
        request,
        repo_name=repo_name,
        project_name=project_name,
        owner=owner,
        project_defaults=defaults.model_copy(update={"default_branch": default_branch}),
    )


async def _project_is_saved(session: AsyncSession, repo_url: str) -> bool:
    return (
        await session.scalar(
            select(ProjectRepository.id).where(
                ProjectRepository.repo_url == repo_url,
                ProjectRepository.unlinked_at.is_(None),
            )
        )
    ) is not None


def _leftover_warning(repository: GitHubRepo, reason: BaseException) -> ProvisionWarning:
    """The repository could not be removed: the user must know it is still on GitHub and why."""
    detail = f"O repositório {repository.full_name} ficou no GitHub e precisa ser removido manualmente: {reason}"
    if isinstance(reason, GitHubPatPermissionError):
        detail += (
            " Um token pessoal classic com apenas o escopo 'repo' não pode apagar repositórios:"
            " adicione o escopo 'delete_repo' para que a remoção automática funcione."
        )
    return ProvisionWarning(code="repository_leftover", detail=detail)


def _note_leftover(
    error: BaseException, warning: ProvisionWarning | None
) -> ProvisioningFailedError | None:
    """Exposes a failed compensation on the error the caller will receive, never hiding it.

    A `DomainError` already reaches the client as JSON, so the warning rides in `extra`. Any other
    failure would become an opaque 500: it is wrapped in a `DomainError` that carries the same warning
    (the original stays as `__cause__`). Returns the error to raise instead of the original, if any (R3).
    """
    if warning is None:
        return None
    if isinstance(error, DomainError):
        error.extra["repository_leftover"] = warning.as_dict()
        return None
    return ProvisioningFailedError(
        f"O registro não pôde ser concluído e o repositório não pôde ser removido automaticamente. "
        f"{warning.detail}",
        repository_leftover=warning.as_dict(),
    )


async def _created_by_attempt(
    session: AsyncSession, repository: GitHubRepo, attempt_started: datetime
) -> bool:
    """Whether the repository found by the lost-creation probe was born from that attempt.

    A saved project always wins: even a recent `created_at` cannot justify deleting a repository the
    database already points at — a concurrent attempt may have created it moments ago and committed its
    project while this request was probing (R2). Recency is then only the remaining evidence, and without
    GitHub's `created_at` there is none. A probe failure is treated as "not ours" for the same reason (N1).
    """
    try:
        if await _project_is_saved(session, repository.html_url):
            return False
    except Exception:
        logger.warning("Could not check whether %s was saved; keeping it", repository.html_url, exc_info=True)
        return False
    if repository.created_at is not None:
        return repository.created_at >= attempt_started - LOST_CREATION_CLOCK_SKEW
    return True


async def _rollback_provisioning(
    session: AsyncSession,
    user: CurrentUser,
    client: GitHubClient,
    repository: GitHubRepo,
    *,
    personal: bool,
) -> ProvisionWarning | None:
    """Undoes a provisioning that already created the remote repository but could not save the project.

    The session is rolled back first, then the project is looked up: when it was committed after all, the
    repository must stay. The DELETE is best effort because a missing permission here must not hide the
    original failure (D12); when it fails, a warning explains the leftover to the caller (N2).
    """
    try:
        await session.rollback()
    except Exception:
        logger.warning("Could not roll back the provisioning session", exc_info=True)
    try:
        if await _project_is_saved(session, repository.html_url):
            return None
    except Exception:
        # Without a trustworthy answer, deleting could destroy a repository a saved project points at.
        logger.warning("Could not check whether %s was saved; keeping it", repository.html_url, exc_info=True)
        return None
    owner, _, name = repository.full_name.partition("/")
    try:
        await _token_call(
            session,
            user,
            personal=personal,
            work=lambda token: client.delete_repo(token, owner, name, as_app=not personal),
        )
    except Exception as exc:
        logger.warning("Could not delete the orphan repository %s: %s", repository.full_name, exc)
        return _leftover_warning(repository, exc)
    return None


async def _discard_lost_creation(
    session: AsyncSession,
    user: CurrentUser,
    client: GitHubClient,
    request: ProvisionRequest,
    *,
    owner: str | None,
    personal: bool,
    attempt_started: datetime,
) -> ProvisionWarning | None:
    """Removes a repository GitHub may have created when the creation POST lost its answer (D12).

    A timeout or 5xx before ``repository`` is assigned can still mean GitHub created the repository.
    Left behind, it makes the next attempt fail with ``409 repo_already_exists``, the very symptom this
    change exists to remove. The probe avoids deleting a name that is not there, and only removes a
    repository born after this attempt started: a lost answer may also hide a duplicate-name 422, so the
    repository found may be older than the attempt (N1). Every failure here is only reported: the caller
    re-raises the original error, so cleanup never masks it.
    """
    warning: ProvisionWarning | None = None

    async def probe_and_delete(token: str) -> None:
        nonlocal warning
        login = owner
        if login is None:
            try:
                login = (await client.get_user(token)).login
            except Exception as exc:
                logger.warning("Could not identify the owner of %s: %s", request.repo_name, exc)
                return
        try:
            existing = await client.get_repo(token, login, request.repo_name)
        except Exception as exc:
            logger.warning("Could not probe %s/%s after a lost creation: %s", login, request.repo_name, exc)
            return
        if existing is None:
            return
        if not await _created_by_attempt(session, existing, attempt_started):
            logger.info("Repository %s existed before this attempt; keeping it", existing.full_name)
            return
        try:
            await client.delete_repo(token, login, request.repo_name, as_app=not personal)
        except Exception as exc:
            logger.warning("Could not delete the orphan repository %s: %s", existing.full_name, exc)
            warning = _leftover_warning(existing, exc)

    try:
        await _token_call(session, user, personal=personal, work=probe_and_delete)
    except Exception as exc:
        logger.warning("Could not clean up a possibly created repository %s: %s", request.repo_name, exc)
    return warning


async def _register_new_project(
    session: AsyncSession, repository: GitHubRepo, request: ProvisionRequest
) -> Project:
    assert request.project_name is not None
    defaults = request.project_defaults
    return await projects.create_project(
        session,
        ProjectCreate(
            name=request.project_name,
            description=request.description,
            write_adrs=request.write_adrs,
            repositories=[
                ProjectRepositoryCreate(
                    repo_url=repository.html_url,
                    default_branch=repository.default_branch,
                )
            ],
        ),
        worktree_setup_command=defaults.worktree_setup_command,
        adr_dir=defaults.adr_dir,
        from_template=True,
    )


@overload
async def provision_repository(
    session: AsyncSession,
    user: CurrentUser,
    request: ProvisionRequest,
    *,
    register: None = None,
) -> ProvisionResult[Project]: ...


@overload
async def provision_repository[T](
    session: AsyncSession,
    user: CurrentUser,
    request: ProvisionRequest,
    *,
    register: RegisterStep[T],
) -> ProvisionResult[T]: ...


async def provision_repository[T](
    session: AsyncSession,
    user: CurrentUser,
    request: ProvisionRequest,
    *,
    register: RegisterStep[T] | None = None,
) -> ProvisionResult[Any]:
    """Creates the repository, applies the template in one commit and registers the target."""
    request = _validated_request(request, require_project_name=register is None)
    client = get_github_client()
    defaults = request.project_defaults
    personal = await _is_personal_owner(session, user, request.owner)
    warnings: list[ProvisionWarning] = []
    repository: GitHubRepo | None = None

    try:
        creation_attempted = False

        async def create(token: str) -> GitHubRepo:
            nonlocal creation_attempted
            creation_attempted = True
            if personal:
                return await client.create_user_repo(
                    token,
                    request.repo_name,
                    login=user.github_login,
                    description=request.description,
                    gitignore_template=request.gitignore_template,
                    license_template=request.license_template,
                )
            assert request.owner is not None  # an omitted owner is always personal
            return await client.create_org_repo(
                token,
                request.owner,
                request.repo_name,
                description=request.description,
                gitignore_template=request.gitignore_template,
                license_template=request.license_template,
            )

        creation_started = utcnow()
        try:
            created = await _token_call(session, user, personal=personal, work=create)
        except GitHubUnavailableError as original:
            # The POST may have reached GitHub even though its answer did not (D12).
            if creation_attempted:
                leftover = await _discard_lost_creation(
                    session,
                    user,
                    client,
                    request,
                    owner=request.owner if not personal else user.github_login,
                    personal=personal,
                    attempt_started=creation_started,
                )
                wrapped = _note_leftover(original, leftover)
                if wrapped is not None:
                    raise wrapped from original
            raise
        repository = created

        branch = created.default_branch
        if defaults.default_branch != branch:
            try:
                renamed = await _token_call(
                    session,
                    user,
                    personal=personal,
                    work=lambda token: client.rename_branch(
                        token,
                        created.owner,
                        request.repo_name,
                        branch,
                        defaults.default_branch,
                        as_app=not personal,
                    ),
                )
                branch = renamed or defaults.default_branch
            except (
                GitHubUnavailableError,
                GitHubAppPermissionError,
                GitHubPatPermissionError,
                ValidationFailed,
            ) as exc:
                # The repository already exists: a rename failure is reported, never fatal (D15).
                # This includes the new PAT-permission and 422 mappings, which must not trigger a DELETE.
                logger.warning("Could not rename %s branch %s: %s", created.full_name, branch, exc)
                warnings.append(
                    ProvisionWarning(
                        code="branch_rename_failed",
                        detail=f"A branch inicial do repositório continua '{branch}': {exc}",
                    )
                )
        repository = replace(created, default_branch=branch)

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

        if register is not None:
            registered: Any = await register(session, repository)
        else:
            registered = await _register_new_project(session, repository, request)
    except Exception as original:
        # Only failures before the target is committed reach here; check_access is outside this boundary
        # so a saved target never loses its repository (D12, D16). The rollback undoes the session
        # before compensating the remote repository, and never hides the original failure (#338, N2, R3).
        if repository is not None:
            leftover = await _rollback_provisioning(session, user, client, repository, personal=personal)
            wrapped = _note_leftover(original, leftover)
            if wrapped is not None:
                raise wrapped from original
        raise

    access = await repo_access.check_access(session, user, repository.html_url)
    if access == "granted":
        # The App has just seen the repository: the project's first screens need no extra round trip.
        repo_access.remember_access(user.id, repository.html_url, "granted")
    elif access == "denied":
        logger.warning("The GitHub App cannot see %s after provisioning", repository.html_url)
        warnings.append(
            ProvisionWarning(
                code="github_app_access_missing",
                detail=CACHE_PREWARM_MESSAGE,
                install_url=install_url(),
            )
        )

    return ProvisionResult(registered=registered, repository=repository, warnings=warnings)
