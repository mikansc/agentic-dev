"""Canonical identifiers shared by the runner's protocol (epic 2866c246, v11).

Project ids are UUIDs. The backend serializes them in lowercase, but an id that reaches the runner in another
case (or with braces) names the same project — and, on a case-insensitive filesystem, the same folder. Every
comparison and every path built for a project must go through `canonical_project_id`, so an alias in another
case cannot bypass the caches and the active-job checks of a CLONE_DELETE.
"""

import uuid


def canonical_project_id(value: object) -> str:
    """The canonical (lowercase) UUID string of a project id; ValueError when `value` is not a UUID."""
    try:
        return str(uuid.UUID(str(value)))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError(f"project_id inválido: {value!r}") from exc
