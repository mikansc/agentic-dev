import logging
import re
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import RepoTemplate
from app.schemas.repo_template import (
    MAX_FILE_BYTES,
    MAX_TOTAL_BYTES,
    RepoTemplateCreate,
    RepoTemplateRead,
    RepoTemplateUpdate,
    TemplateDefinition,
    TemplateProjectDefaults,
    validate_template_file_path,
)
from app.services.errors import ConflictError, NotFoundError, TemplateProtectedError, ValidationFailed

logger = logging.getLogger(__name__)

BUILTIN_BLANK_TEMPLATE_NAME = "em branco"
PLACEHOLDER_RE = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}")

BUILTIN_BLANK_FILES: dict[str, str] = {
    "README.md": "# {{project_name}}\n\n{{description}}\n",
    "AGENTS.md": (
        "# Repository Guidelines\n\n"
        "## 1. Graphify\n"
        "- Consulte `graphify-out/` com `graphify query` antes de explorar arquivos manualmente.\n\n"
        "## 2. RTK\n"
        "- Execute comandos de terminal via `rtk` sempre que suportado.\n"
    ),
    ".agents/rules/graphify.md": (
        "---\n"
        "trigger: always_on\n"
        "description: Consult the graphify knowledge graph at graphify-out/ for codebase and architecture questions.\n"
        "---\n\n"
        "## graphify\n\n"
        "When `graphify-out/graph.json` exists, run `graphify query \"<question>\"` first.\n"
        "After modifying code files, run `graphify update .` to keep the graph current.\n"
    ),
    ".agents/rules/rtk.md": (
        "---\n"
        "trigger: always_on\n"
        "description: Always use RTK CLI proxy (rtk <cmd>) for repository commands and queries to save tokens.\n"
        "---\n\n"
        "# RTK Execution Rule\n\n"
        "Always use `rtk` when running supported shell commands (`rtk git`, `rtk pytest`, `rtk rg`, `rtk ls`).\n"
    ),
}

BUILTIN_BLANK_DEFINITION = TemplateDefinition(
    parameters=[],
    files=BUILTIN_BLANK_FILES,
    project_defaults=TemplateProjectDefaults(default_branch="main", worktree_setup_command=None, adr_dir="docs/adr"),
)


def _read(template: RepoTemplate) -> RepoTemplateRead:
    return RepoTemplateRead.model_validate(template)


async def ensure_builtin_blank_template(session_factory: Callable[[], AsyncSession]) -> bool:
    """Create the protected 'em branco' built-in template idempotently on startup (D1, D15)."""
    async with session_factory() as session:
        existing = await session.scalar(
            select(RepoTemplate.id).where(func.lower(RepoTemplate.name) == BUILTIN_BLANK_TEMPLATE_NAME.lower())
        )
        if existing is not None:
            return False
        template = RepoTemplate(
            name=BUILTIN_BLANK_TEMPLATE_NAME,
            description="Template inicial em branco com estrutura base do repositório.",
            is_builtin=True,
            definition=BUILTIN_BLANK_DEFINITION.model_dump(),
        )
        session.add(template)
        try:
            await session.flush()
        except IntegrityError:
            await session.rollback()
            return False
        await session.commit()
    logger.info("Seeded built-in repository template '%s'", BUILTIN_BLANK_TEMPLATE_NAME)
    return True


async def list_templates(session: AsyncSession) -> list[RepoTemplateRead]:
    rows = (
        await session.scalars(
            select(RepoTemplate).order_by(RepoTemplate.is_builtin.desc(), func.lower(RepoTemplate.name))
        )
    ).all()
    return [_read(row) for row in rows]


async def get_template(session: AsyncSession, template_id: uuid.UUID) -> RepoTemplate:
    template = await session.scalar(select(RepoTemplate).where(RepoTemplate.id == template_id))
    if template is None:
        raise NotFoundError("Repository template not found")
    return template


async def get_template_by_name(session: AsyncSession, name: str) -> RepoTemplate:
    normalized = name.strip().lower()
    template = await session.scalar(select(RepoTemplate).where(func.lower(RepoTemplate.name) == normalized))
    if template is None:
        raise NotFoundError("Repository template not found")
    return template


async def _ensure_name_free(session: AsyncSession, name: str, exclude: uuid.UUID | None = None) -> None:
    query = select(RepoTemplate.id).where(func.lower(RepoTemplate.name) == name.lower())
    if exclude is not None:
        query = query.where(RepoTemplate.id != exclude)
    if await session.scalar(query) is not None:
        raise ConflictError("Repository template name already in use")


async def create_template(session: AsyncSession, data: RepoTemplateCreate) -> RepoTemplateRead:
    await _ensure_name_free(session, data.name)
    template = RepoTemplate(
        name=data.name,
        description=data.description,
        is_builtin=False,
        definition=data.definition.model_dump(),
    )
    session.add(template)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("Repository template name already in use") from exc
    await session.commit()
    await session.refresh(template)
    return _read(template)


async def update_template(
    session: AsyncSession, template_id: uuid.UUID, data: RepoTemplateUpdate
) -> RepoTemplateRead:
    template = await get_template(session, template_id)
    fields = data.model_fields_set
    if template.is_builtin and "name" in fields and data.name is not None and data.name != template.name:
        raise TemplateProtectedError("Built-in repository template cannot be renamed")
    if "name" in fields and data.name is not None and data.name != template.name:
        await _ensure_name_free(session, data.name, exclude=template.id)
        template.name = data.name
    if "description" in fields:
        template.description = data.description
    if "definition" in fields and data.definition is not None:
        template.definition = data.definition.model_dump()
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("Repository template name already in use") from exc
    await session.commit()
    await session.refresh(template)
    return _read(template)


async def delete_template(session: AsyncSession, template_id: uuid.UUID) -> None:
    template = await get_template(session, template_id)
    if template.is_builtin:
        raise TemplateProtectedError("Built-in repository template cannot be deleted")
    await session.delete(template)
    await session.commit()


def _resolve_parameters(
    definition: TemplateDefinition, parameter_values: Mapping[str, Any] | None
) -> dict[str, str]:
    provided = dict(parameter_values or {})
    declared = {param.name: param for param in definition.parameters}
    unknown = set(provided) - set(declared)
    if unknown:
        unknown_list = ", ".join(sorted(unknown))
        raise ValidationFailed(
            f"Unknown template parameter(s): {unknown_list}",
            errors=[{"loc": ["parameters", k], "msg": "unknown template parameter"} for k in sorted(unknown)],
        )

    resolved: dict[str, str] = {}
    errors: list[dict[str, Any]] = []
    for param in definition.parameters:
        raw = provided.get(param.name)
        if raw is None:
            if param.default is not None:
                raw = param.default
            elif param.required:
                errors.append({"loc": ["parameters", param.name], "msg": "required template parameter is missing"})
                continue
            else:
                resolved[param.name] = ""
                continue

        if param.type == "boolean":
            if not isinstance(raw, bool):
                errors.append({"loc": ["parameters", param.name], "msg": "expected a boolean value"})
                continue
            resolved[param.name] = "true" if raw else "false"
        elif param.type == "select":
            if not isinstance(raw, str) or raw not in (param.options or []):
                errors.append({"loc": ["parameters", param.name], "msg": "value must be one of the declared options"})
                continue
            resolved[param.name] = raw
        else:
            if not isinstance(raw, str):
                errors.append({"loc": ["parameters", param.name], "msg": "expected a string value"})
                continue
            resolved[param.name] = raw

    if errors:
        raise ValidationFailed("Invalid template parameter values", errors=errors)
    return resolved


def _substitute(text: str, variables: Mapping[str, str]) -> str:
    return PLACEHOLDER_RE.sub(lambda m: variables.get(m.group(1), m.group(0)), text)


@dataclass(frozen=True)
class RenderedTemplate:
    """What a template becomes for one repository: files and project defaults already interpolated."""

    files: dict[str, str]
    project_defaults: TemplateProjectDefaults


def _template_variables(
    definition: TemplateDefinition,
    *,
    repo_name: str,
    owner: str,
    project_name: str,
    description: str | None,
    default_branch: str | None,
    parameter_values: Mapping[str, Any] | None,
) -> dict[str, str]:
    variables: dict[str, str] = {
        "repo_name": repo_name,
        "owner": owner,
        "project_name": project_name,
        "description": description or "",
        "default_branch": default_branch or definition.project_defaults.default_branch,
    }
    variables.update(_resolve_parameters(definition, parameter_values))
    return variables


def _render_files(files: Mapping[str, str], variables: Mapping[str, str]) -> dict[str, str]:
    rendered: dict[str, str] = {}
    total_bytes = 0
    for raw_path, raw_content in files.items():
        interpolated_path = _substitute(raw_path, variables)
        try:
            safe_path = validate_template_file_path(interpolated_path)
        except ValueError as exc:
            raise ValidationFailed(
                f"Interpolated path '{interpolated_path}' is invalid: {exc}",
                errors=[{"loc": ["files", raw_path], "msg": str(exc)}],
            ) from exc
        if safe_path in rendered:
            raise ValidationFailed(
                f"Interpolated file path collision: '{safe_path}'",
                errors=[{"loc": ["files", raw_path], "msg": f"collides with '{safe_path}'"}],
            )
        rendered_content = _substitute(raw_content, variables)
        size = len(rendered_content.encode("utf-8"))
        if size > MAX_FILE_BYTES:
            raise ValidationFailed(
                f"Interpolated file '{safe_path}' exceeds {MAX_FILE_BYTES} bytes limit",
                errors=[{"loc": ["files", raw_path], "msg": f"exceeds {MAX_FILE_BYTES} bytes limit"}],
            )
        total_bytes += size
        if total_bytes > MAX_TOTAL_BYTES:
            raise ValidationFailed(
                f"Total interpolated files size exceeds {MAX_TOTAL_BYTES} bytes limit",
                errors=[{"loc": ["files"], "msg": f"exceeds {MAX_TOTAL_BYTES} bytes limit"}],
            )
        rendered[safe_path] = rendered_content
    return rendered


def _render_defaults(
    defaults: TemplateProjectDefaults,
    variables: Mapping[str, str],
    *,
    default_branch: str | None = None,
) -> TemplateProjectDefaults:
    """Interpolate and revalidate the project defaults, so a rendered value is still a valid project one.

    `default_branch` is passed already rendered so its own placeholders are never substituted twice.
    """
    payload: dict[str, object] = {
        "default_branch": (
            default_branch if default_branch is not None else _substitute(defaults.default_branch, variables)
        ),
        "worktree_setup_command": (
            None
            if defaults.worktree_setup_command is None
            else _substitute(defaults.worktree_setup_command, variables)
        ),
        "adr_dir": _substitute(defaults.adr_dir, variables),
    }
    try:
        return TemplateProjectDefaults.model_validate(payload)
    except ValidationError as exc:
        errors = [
            {
                "loc": ["project_defaults", *(str(part) for part in error["loc"])],
                "msg": error["msg"],
            }
            for error in exc.errors()
        ]
        raise ValidationFailed("Invalid interpolated project defaults", errors=errors) from exc


def interpolate_template(
    definition: TemplateDefinition,
    *,
    repo_name: str,
    owner: str,
    project_name: str,
    description: str | None = None,
    default_branch: str | None = None,
    parameter_values: Mapping[str, Any] | None = None,
) -> dict[str, str]:
    """Deterministically interpolate {{variable}} placeholders in template paths and contents (D1, D14)."""
    variables = _template_variables(
        definition,
        repo_name=repo_name,
        owner=owner,
        project_name=project_name,
        description=description,
        default_branch=default_branch,
        parameter_values=parameter_values,
    )
    return _render_files(definition.files, variables)


def render_template(
    definition: TemplateDefinition,
    *,
    repo_name: str,
    owner: str,
    project_name: str,
    description: str | None = None,
    project_defaults: TemplateProjectDefaults | None = None,
    parameter_values: Mapping[str, Any] | None = None,
) -> RenderedTemplate:
    """Interpolate files and `project_defaults` with the built-ins plus the declared parameters (RF-06).

    `project_defaults` carries the template defaults already merged with the caller's overrides, so the
    `{{default_branch}}` built-in used by the files matches the branch the repository will end up on.
    """
    defaults = project_defaults or definition.project_defaults
    variables = _template_variables(
        definition,
        repo_name=repo_name,
        owner=owner,
        project_name=project_name,
        description=description,
        default_branch=defaults.default_branch,
        parameter_values=parameter_values,
    )
    # The branch may itself contain placeholders: resolve it once, then use the result everywhere.
    rendered_branch = _substitute(defaults.default_branch, variables)
    variables = {**variables, "default_branch": rendered_branch}
    return RenderedTemplate(
        files=_render_files(definition.files, variables),
        project_defaults=_render_defaults(defaults, variables, default_branch=rendered_branch),
    )
