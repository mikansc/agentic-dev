class DomainError(Exception):
    status_code = 400
    code = "invalid_request"

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class NotFoundError(DomainError):
    status_code = 404
    code = "not_found"


class ConflictError(DomainError):
    status_code = 409
    code = "conflict"


class JobRunningError(ConflictError):
    """A card is moved while its agent job runs; the client must confirm with force=true."""

    code = "job_running"


class NoRunnerError(ConflictError):
    code = "runner_offline"
