from typing import Any


class DomainError(Exception):
    status_code = 400
    code = "invalid_request"

    def __init__(self, detail: str, **extra: Any) -> None:
        super().__init__(detail)
        self.detail = detail
        # Additional JSON fields merged into the error response (e.g. `usages` of an agent).
        self.extra = extra


class NotFoundError(DomainError):
    status_code = 404
    code = "not_found"


class ConflictError(DomainError):
    status_code = 409
    code = "conflict"


class ValidationFailed(DomainError):
    """Mirrors FastAPI's 422 shape: `detail` holds `[{"loc", "msg"}]` via the `errors` extra."""

    status_code = 422
    code = "validation_error"


class JobRunningError(ConflictError):
    """A card is moved while its agent job runs; the client must confirm with force=true."""

    code = "job_running"


class NoRunnerError(ConflictError):
    code = "runner_offline"


class AlreadyClonedError(ConflictError):
    """"Clonar" on a machine that already has the project's clone (RF-11: never reclone)."""

    code = "already_cloned"


# ---------- manual clone deletion (epic 2866c246, D2, D3, D4) ----------


class RunnerOutdatedError(ConflictError):
    """The machine's protocol predates CLONE_DELETE: v11 is the first version that understands it (D1)."""

    code = "runner_outdated"


class CloneNotFoundError(ConflictError):
    """The project is not cloned on that machine, so there is nothing to delete."""

    code = "clone_not_found"


class CloneInProgressError(ConflictError):
    """A clone of the project is being created on that machine: deleting now would race with it."""

    code = "clone_in_progress"


class CloneDeleteInProgressError(ConflictError):
    """Another manual deletion of the same project on the same machine is already running (D2)."""

    code = "clone_delete_in_progress"


class CloneActiveJobsError(ConflictError):
    """Jobs of the project run on that machine; the deletion is blocked even with force (D4). `active_jobs`
    carries what blocks it."""

    code = "clone_active_jobs"


class CloneGitPendingError(ConflictError):
    """Uncommitted or unpushed state would be lost; the user repeats the repository name to force (D4).
    `git_issues` carries what blocks it."""

    code = "clone_git_pending"


class CloneConfirmNameMismatchError(ValidationFailed):
    """A forced deletion without `confirm_name` equal to the repository folder name (D3)."""

    code = "confirm_name_mismatch"


class CloneDeleteTimeoutError(DomainError):
    """The machine did not answer CLONE_DELETE within the wait window (D2); a late result is orphaned."""

    status_code = 504
    code = "clone_delete_timeout"


class CloneDeleteFailedError(DomainError):
    """The machine reported an IO or path failure while deleting the clone (D2)."""

    status_code = 502
    code = "clone_delete_failed"


class EpicArchivedError(ConflictError):
    """Any change to an archived (read-only) epic or its cards."""

    code = "epic_archived"


class CardNotEditableError(ConflictError):
    """Edit, (un)link or delete of a card that is not idle in the Backlog (feature 014, FR-005)."""

    code = "card_not_editable"


class EpicBusyError(ConflictError):
    """Archive or delete while agent work is pending or running; `active` lists what blocks it."""

    code = "epic_busy"


class PermissionDeniedError(DomainError):
    status_code = 403
    code = "forbidden"


class RunnerScopeNotAllowedError(PermissionDeniedError):
    """A runner-scoped token only connects a Local Runner; REST and MCP refuse it (AD-134)."""

    code = "runner_scope_not_allowed"


class EpicStateError(ConflictError):
    """The action does not apply to the epic's current status (e.g. editing the PRD after approval)."""

    code = "epic_state"


class EpicCardAlreadyExistsError(ConflictError):
    """At most one controller card (type='epic') may be linked to a given epic (RF-03, RNF-01)."""

    code = "epic_card_already_exists"


class EpicCompletionBlockedError(ConflictError):
    """Moving or archiving an epic controller card while its epic is not executing or still has active child cards (D5)."""

    code = "epic_completion_blocked"


class EpicCardAgentForbiddenError(ConflictError):
    """Epic control cards never run agents, automatically or manually (RF-05, US-03, D3)."""

    code = "epic_card_agent_forbidden"


class ProductInReviewError(ConflictError):
    """A technical action or the approval while the epic's product conversation is reopened (recomeçar, D6)."""

    code = "product_in_review"


class TechnicalChangedError(ConflictError):
    """A review or approval sent a stale `revision`: the technical epic changed meanwhile."""

    code = "technical_changed"


class ArchivePermanentError(ConflictError):
    """Archiving is permanent: no user can unarchive an epic (007, FR-016)."""

    code = "epic_archive_permanent"


class UnauthenticatedError(DomainError):
    status_code = 401
    code = "unauthenticated"


class EmailLockedError(ConflictError):
    """The email of a user who already signed in cannot change: GitHub identifies them now (FR-019a)."""

    code = "email_locked"


class RootProtectedError(ConflictError):
    """The root administrator cannot be demoted or disabled (FR-006)."""

    code = "root_protected"


class SelfDeactivationError(ConflictError):
    code = "self_deactivation"


class GitHubAuthorizationRequiredError(ConflictError):
    """No usable GitHub authorization for the user: they must sign in with GitHub again (FR-026)."""

    code = "github_authorization_required"


class GitHubUnavailableError(DomainError):
    """Rate limits carry `reason: "rate_limited"` and `retry_after` (seconds or null) as extras (D4)."""

    status_code = 503
    code = "github_unavailable"


class RepoAccessDeniedError(DomainError):
    """The user cannot see the repository through the GitHub App (FR-028); `repositories` names the refused URLs."""

    status_code = 403
    code = "repo_access_denied"


class DuplicateRepositoryError(ConflictError):
    """The repository is already linked to the project, or repeated in the request (D21)."""

    code = "duplicate_repository"


class DuplicateAliasError(ConflictError):
    """Another active link of the project already uses the alias, case-insensitively (D1, D21)."""

    code = "duplicate_alias"


class LastRepositoryError(ConflictError):
    """The project must keep at least one active repository link (D15, D21)."""

    code = "last_repository"


class RepositoryUnlinkBlockedError(ConflictError):
    """Unarchived cards or open/incomplete epics still reference the link (D15, D21); `blockers` lists them."""

    code = "repository_unlink_blocked"


class RepositoryRequiredError(DomainError):
    """A repository must be chosen (D2, D7, D21): a project needs at least one, and a card of a project with
    several active links and no board default needs one (`repositories` lists the choices)."""

    status_code = 422
    code = "repository_required"


class RepositoryUnlinkedError(ConflictError):
    """The repository link is unlinked and read-only until the same repository is added again (D15, D21)."""

    code = "repository_unlinked"


class NoAffectedRepositoriesError(ConflictError):
    """No active decision of the epic cites a repository of the project, so the approval has nothing to prepare
    (epic 1e9a218d, D10, D21): the decisions must be reviewed to name the affected repositories."""

    code = "no_affected_repositories"


class IssueRepositoryMismatchError(ValidationFailed):
    """The issue URL points to another repository than the card's (D7, D21)."""

    code = "issue_repository_mismatch"


class GitHubIssuesPermissionError(DomainError):
    """GitHub refused the labels of the repository: the App lacks Issues: Read on this installation (D4)."""

    status_code = 403
    code = "github_issues_permission_missing"


class GitHubAppPermissionError(PermissionDeniedError):
    """The App installation lacks permissions to create repositories (D3, RNF-02)."""

    code = "github_app_permission_missing"
    MESSAGE = (
        "The GitHub App is missing the Administration: Read & Write and Contents: Read & Write "
        "permissions. Update the App's permissions in GitHub and approve them on the installation."
    )

    def __init__(self, detail: str | None = None, *, install_url: str | None = None) -> None:
        if install_url is None:
            from app.core.config import get_settings

            install_url = f"https://github.com/apps/{get_settings().github_app_slug}/installations/new"
        super().__init__(detail or self.MESSAGE, install_url=install_url)


class RepoAlreadyExistsError(ConflictError):
    """GitHub refused the name because the owner already has a repository with it (RF-07, D4)."""

    code = "repo_already_exists"

    def __init__(self, detail: str, *, existing_repo: dict[str, Any] | None = None) -> None:
        extra: dict[str, Any] = {}
        # The repository is only included when the same token can see it on GitHub.
        if existing_repo is not None:
            extra["existing_repo"] = existing_repo
        super().__init__(detail, **extra)



class ProvisioningFailedError(DomainError):
    """The repository was created but the project could not be registered, and the rollback could not
    remove the repository either (D12). `repository_leftover` carries what the user must clean up."""

    status_code = 500
    code = "provisioning_failed"


class GitHubPatInvalidError(ValidationFailed):
    """The personal GitHub token is invalid, belongs to another account or lacks the Classic `repo` scope (D2)."""

    code = "github_pat_invalid"


class GitHubPatRequiredError(ConflictError):
    """No personal GitHub token is configured for the user, so their own account cannot be used (D2)."""

    code = "github_pat_required"


class GitHubPatPermissionError(PermissionDeniedError):
    """The personal token lacks the permissions to create repositories or write files (D13).

    This is a configuration problem of the user's own token, not a GitHub outage: the response must be
    actionable (the PAT settings page), never the generic `503 github_unavailable`.
    """

    code = "github_pat_permission_missing"
    MESSAGE = (
        "The personal GitHub token is missing the permissions to create repositories or commit files. "
        "Use a classic token with the 'repo' scope, or a fine-grained token with Administration and "
        "Contents read & write, then update it in the PAT settings. To let the automatic cleanup remove "
        "a repository whose project could not be registered, the classic token also needs the "
        "'delete_repo' scope."
    )

    def __init__(self, detail: str | None = None) -> None:
        super().__init__(detail or self.MESSAGE)



# ---------- restart / stop of one chain step (feature 016, research R10) ----------


class ChainChangedError(ConflictError):
    """The step does not exist in the column's current chain or holds another agent."""

    code = "chain_changed"


class PreviousStepNotDoneError(ConflictError):
    code = "previous_step_not_done"


class CardBusyError(ConflictError):
    """The card already runs a job, or another restart won the compare-and-set."""

    code = "card_busy"


class AgentNotRunningError(ConflictError):
    code = "agent_not_running"


class CardNotRestartableError(ConflictError):
    """Idle (nothing ran in this column yet) or archived card."""

    code = "card_not_restartable"


class StepNotRunnableError(ConflictError):
    """Only a step that never ran, was skipped or was cancelled can run on its own (epic 76be5000, D1)."""

    code = "step_not_runnable"


# ---------- discover (feature 019, contracts/discover-api.md) ----------


class IdeaNotRefiningError(ConflictError):
    """Any write to a closed or discarded idea, which is read-only."""

    code = "idea_not_refining"


class IdeaChangedError(ConflictError):
    """The idea's text or context changed since the revision the caller read (D6): it must read it again."""

    code = "idea_changed"


class IdeaTitleChangedError(ConflictError):
    """The title is no longer the one the caller read (D3): `current_title` in the body lets it decide again."""

    code = "idea_title_changed"


class IdeaTitleInvalidError(ValidationFailed):
    """The title is empty, too long or has control characters (D4): refused whole, never cut."""

    code = "idea_title_invalid"

    def __init__(self, detail: str, reason: str) -> None:
        super().__init__(detail)
        # `empty`, `too_long` or `control`: for the logs only, never part of the response.
        self.reason = reason


class IdeaNotStartedError(ConflictError):
    """A conversation action on an idea still `awaiting`: the refinement has not started (D1)."""

    code = "idea_not_started"


class IdeaAlreadyStartedError(ConflictError):
    """Editing the text of an idea whose refinement already started: the text is fixed as its first message."""

    code = "idea_already_started"


class IdeaContextLimitError(ConflictError):
    """The context of the idea already has the maximum of links (D5): nothing more fits until one is removed."""

    code = "idea_context_limit"


class LinkInvalidError(ValidationFailed):
    """The address, title or description of a reference link breaks a rule (D5, D12, D13)."""

    code = "link_invalid"


class LinkDuplicateError(ValidationFailed):
    """The idea already has a link to this address, ignoring the case of scheme and host (D5, D12)."""

    code = "link_duplicate"


class TurnInProgressError(ConflictError):
    """One turn at a time per idea (R6)."""

    code = "turn_in_progress"


class QuestionsPendingError(ConflictError):
    """The agent's last questions must be answered before anything else is sent."""

    code = "questions_pending"


class DiscoverAgentMissingError(ConflictError):
    """The project has no agent in its discover pipeline (FR-028)."""

    code = "discover_agent_missing"


class NotRetryableError(ConflictError):
    """Only the last failed user message, or the latest failed chat turn, can run again."""

    code = "not_retryable"


class TurnNotRunningError(ConflictError):
    code = "turn_not_running"


class NoDraftError(ConflictError):
    """Confirm before any close turn produced a PRD."""

    code = "no_draft"


class AnswersInvalidError(ValidationFailed):
    """The answers do not match the pending questions card (422)."""

    code = "answers_invalid"


class MessageNotRestartableError(ValidationFailed):
    """A restart must start from an active agent reply of a product idea still being refined (recomeçar, D5)."""

    code = "message_not_restartable"


class DiscoverAgentCanWriteError(ValidationFailed):
    """The discover agent only talks: it must not write to the repository (R10)."""

    code = "discover_agent_can_write"


class DiscoverAgentCustomCommandError(ValidationFailed):
    """Resuming the session needs the default CLI: the discover agent cannot have its own command (R10)."""

    code = "discover_agent_custom_command"


class DiscoverTooManyStepsError(ValidationFailed):
    code = "discover_too_many_steps"


# ---------- Kanban boards (feature 026, data-model.md "Mapa de validação → erro") ----------


class BoardNotFoundError(NotFoundError):
    code = "board_not_found"


class ChainInvalidError(ValidationFailed):
    """A column chain breaks a manifest rule (epic 04edd5a0, D10/D12); `errors` locate the offending steps."""

    code = "chain_invalid"


class ManifestBreaksChainError(ConflictError):
    """Editing an agent's manifest would break a chain where it is used; `usages` lists where (D13)."""

    code = "manifest_breaks_chain"


class CardNotFoundError(NotFoundError):
    code = "card_not_found"


class BoardNameInvalidError(ValidationFailed):
    code = "board_name_invalid"


class BoardNameTakenError(ValidationFailed):
    code = "board_name_taken"


class PrefixInvalidError(ValidationFailed):
    code = "prefix_invalid"


class PrefixTakenError(ValidationFailed):
    code = "prefix_taken"


class BoardDescriptionTooLongError(ValidationFailed):
    code = "board_description_too_long"


class BoardIsDefaultError(ConflictError):
    """Delete of the default board; another board must become the default first."""

    code = "board_is_default"


class BoardHasCardsError(ConflictError):
    """Delete of a board with active cards; `active_cards` says how many."""

    code = "board_has_cards"


class ColumnsChangedError(ConflictError):
    """PUT /columns sent a stale `expected_version`: someone else saved the columns meanwhile."""

    code = "columns_changed"


class ColumnHasCardsError(ConflictError):
    """PUT /columns removes a column with active cards; `active_cards` and `column` say which."""

    code = "column_has_cards"


class ColumnsInvalidError(ValidationFailed):
    code = "columns_invalid"


class ColumnRolesInvalidError(ValidationFailed):
    """The columns would leave the board without exactly one initial and one final column (issue #681). Each entry of
    `errors` carries a `reason`: no_initial, multiple_initial, no_final or multiple_final."""

    code = "column_roles_invalid"


class ColumnOpenPrInvalidError(ValidationFailed):
    """More than one column of the board has `open_pr` enabled (issue #683). Each extra entry of `errors` carries
    `reason: multiple_open_pr`."""

    code = "column_open_pr_invalid"


class ColumnNotInBoardError(ValidationFailed):
    code = "column_not_in_board"


# ---------- column handoff (feature 027, data-model.md "Mapa de validação → erro") ----------


class HandoffNotFoundError(NotFoundError):
    code = "handoff_not_found"


class CardRunningError(ConflictError):
    """A handoff cannot be written while the card's job runs (research R10)."""

    code = "card_running"


class HandoffColumnNotProducerError(ValidationFailed):
    """A new version for a removed column or one that does not produce a handoff."""

    code = "handoff_column_not_producer"


class HandoffRefsReadOnlyError(ValidationFailed):
    """References sent in a handoff write: they are not editable, a human version keeps the previous ones (D7)."""

    code = "handoff_refs_read_only"


class HandoffExtraTooLongError(ValidationFailed):
    """An extra above its ceiling in a human edit: refused, never cut (epic 04edd5a0, D13)."""

    code = "handoff_extra_too_long"


class HandoffExtrasTotalTooLongError(ValidationFailed):
    """Extras of a human edit whose sum passes the delivery ceiling."""

    code = "handoff_extras_total_too_long"


class HandoffExtraNotEditableError(ValidationFailed):
    """An extra the agent's manifest does not declare and its latest version does not carry: no new extras here."""

    code = "handoff_extra_not_editable"


# ---------- technical epic (feature 029) ----------


class TechnicalStartedError(ConflictError):
    """The epic already has its technical conversation."""

    code = "technical_started"


class RoundOpenError(ConflictError):
    code = "round_open"


class RoundNotOpenError(ConflictError):
    """The technical conversation only takes messages while a round is open."""

    code = "round_not_open"


class TechnicalConversationError(ConflictError):
    """Product-only operations (close / confirm / discard) asked on a technical conversation."""

    code = "technical_conversation"


# ---------- model catalog (cadastro de modelos, D5) ----------


class ModelInUseError(ConflictError):
    """Delete of a model that agents or instance settings still use; `usages` lists them and `confirm_title` must repeat the title."""

    code = "model_in_use"

    def __init__(
        self,
        detail: str,
        *,
        usages: list[dict[str, Any]] | None = None,
        used_in_settings: bool = False,
        **extra: Any,
    ) -> None:
        super().__init__(
            detail,
            usages=usages if usages is not None else [],
            used_in_settings=used_in_settings,
            **extra,
        )
        self.used_in_settings = used_in_settings


class ModelProfileRequiredBySettingsError(ConflictError):
    """Clearing `provider_profile_id` of a model selected in `AppSettings.structured_output_model_id` (FR-012)."""

    code = "model_used_in_settings"


class ProviderProfileInUseError(ConflictError):
    """Delete of a provider profile that catalog models still use; `models` lists them."""

    code = "provider_profile_in_use"


class ProviderProfileClaudeModelsError(ConflictError):
    """Changing a profile's `provider` away from `anthropic` while `harness='claude'` models still use it (FR-009)."""

    code = "provider_profile_claude_models"


class ProviderProfileUnavailableError(DomainError):
    """The token of a model's provider profile cannot be decrypted at dispatch. The detail is generic on
    purpose: it ends up in card errors and turn errors, which must never carry the token or its ciphertext."""

    code = "provider_profile_unavailable"


class RunnerTokenRefusedError(UnauthenticatedError):
    """GET /runner/whoami refused the token; `code` tells the runner's `setup` why (AD-138, D8)."""

    def __init__(self, detail: str, code: str, status_code: int = 401) -> None:
        super().__init__(detail)
        self.code = code
        self.status_code = status_code


class TemplateProtectedError(ConflictError):
    """Built-in repository template cannot be deleted or renamed (D1, D15)."""

    code = "template_protected"


# ---------- agent tags (epic b88e5fc2, D1, D3) ----------


class TagNameConflictError(ConflictError):
    """Another tag already has an equivalent name (same `name_key`: ignoring edge spaces, case and accents)."""

    code = "tag_name_conflict"


class TagInUseError(ConflictError):
    """The tag is linked to agents and the deletion was not confirmed; carries the real impact."""

    code = "tag_in_use"


class UnknownDecisionError(ValidationFailed):
    """A manual card link cites a decision that is not an active, non-removed decision of the card's epic."""

    code = "unknown_decision"


class UnknownRequirementError(ValidationFailed):
    """A manual card link cites a requirement the epic's PRD does not mention."""

    code = "unknown_requirement"
