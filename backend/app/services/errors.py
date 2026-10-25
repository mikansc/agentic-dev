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
