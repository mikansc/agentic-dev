"""Alerts of the context manifest validation (epic 04edd5a0, D10/D20)."""

from pydantic import BaseModel


class ManifestWarning(BaseModel):
    """A non-blocking alert: what is wrong (`message`, with cause and next step) and where."""

    code: str
    message: str
    # Key of the column the alert refers to; None when it concerns the agent as a whole.
    column: str | None = None
