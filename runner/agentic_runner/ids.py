"""Canonical identifiers shared by the runner's protocol (epic 2866c246 v11; multi-repo v16).

Repository (and legacy project) ids are UUIDs. The backend serializes them in lowercase, but an id that
reaches the runner in another case (or with braces) names the same repository — and, on a case-insensitive
filesystem, the same folder. Every comparison and every path built for a repository must go through
`canonical_repository_id`, so an alias in another case cannot bypass the caches and the active-job checks
of a CLONE_DELETE.
"""

import uuid
from pathlib import Path


def canonical_repository_id(value: object) -> str:
    """The canonical (lowercase) UUID string of a repository id; ValueError when `value` is not a UUID."""
    try:
        return str(uuid.UUID(str(value)))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError(f"repository_id inválido: {value!r}") from exc


def canonical_project_id(value: object) -> str:
    """The canonical (lowercase) UUID string of a project id; ValueError when `value` is not a UUID."""
    try:
        return str(uuid.UUID(str(value)))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError(f"project_id inválido: {value!r}") from exc


def repository_worktrees_root(data_dir: Path, repository_id: object) -> Path:
    """`<data_dir>/worktrees/<repository_id>`, with the id canonicalized first (v16).

    Every path built for a repository's worktrees goes through here, so an alias in another case names the
    same folder as the canonical id. ValueError when `repository_id` is not a UUID."""
    return data_dir / "worktrees" / canonical_repository_id(repository_id)


def project_worktrees_root(data_dir: Path, project_id: object) -> Path:
    """`<data_dir>/worktrees/<project_id>`, with the id canonicalized first (v11, R1)."""
    return data_dir / "worktrees" / canonical_project_id(project_id)
