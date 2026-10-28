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


class DeliveryArchivedError(ConflictError):
    """Any change to an archived (read-only) delivery or its cards."""

    code = "delivery_archived"


class CardNotEditableError(ConflictError):
    """Edit, (un)link or delete of a card that is not idle in the Backlog (feature 014, FR-005)."""

    code = "card_not_editable"


class DeliveryBusyError(ConflictError):
    """Archive or delete while agent work is pending or running; `active` lists what blocks it."""

    code = "delivery_busy"


class PermissionDeniedError(DomainError):
    status_code = 403
    code = "forbidden"


class PhasesChangedError(ConflictError):
    """PUT /phases sent a stale `version`: someone else saved the configuration meanwhile."""

    code = "phases_changed"


class UnknownPhaseError(ValidationFailed):
    """A pipeline references a phase key the project does not have (or Execution)."""

    code = "unknown_phase"


class PhasesLockedError(ConflictError):
    """PUT /phases while the project has active deliveries; `active_deliveries` says how many."""

    code = "phases_locked"


class ArchivePermanentError(ConflictError):
    """Archiving is permanent: no user can unarchive a delivery (007, FR-016)."""

    code = "delivery_archive_permanent"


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
    status_code = 503
    code = "github_unavailable"


class RepoAccessDeniedError(DomainError):
    """The user cannot see the repository through the GitHub App (FR-028)."""

    status_code = 403
    code = "repo_access_denied"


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
