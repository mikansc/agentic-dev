"""Instantiation of a repository template as a new repository plus its project (RF-06 to RF-09, D5).

Resolves `template_id` or `template_name` (default: the protected "em branco"), renders files and
`project_defaults`, and delegates creation to `repo_provisioning`. A missing template is a 422 here: the
caller sent an instantiation request, not a lookup, and a 404 would blame the wrong resource.
"""

from __future__ import annotations

from dataclasses import asdict

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.current_user import CurrentUser
from app.models import RepoTemplate
from app.schemas.github import GitHubRepositoryRead
from app.schemas.repo_template import (
    ProjectDefaultsOverride,
    ProjectFromTemplateCreate,
    ProjectFromTemplateRead,
    ProvisioningWarningRead,
    TemplateDefinition,
    TemplateProjectDefaults,
)
from app.services import projects, repo_provisioning, repo_templates
from app.services.errors import NotFoundError, ValidationFailed


async def _resolve_template(session: AsyncSession, data: ProjectFromTemplateCreate) -> RepoTemplate:
    if data.template_id is not None and data.template_name is not None:
        raise ValidationFailed(
            "Send either template_id or template_name, not both",
            errors=[{"loc": ["template_id"], "msg": "template_id and template_name are mutually exclusive"}],
        )
    try:
        if data.template_id is not None:
            return await repo_templates.get_template(session, data.template_id)
        name = data.template_name or repo_templates.BUILTIN_BLANK_TEMPLATE_NAME
        return await repo_templates.get_template_by_name(session, name)
    except NotFoundError as exc:
        loc = ["template_id"] if data.template_id is not None else ["template_name"]
        raise ValidationFailed(
            f"Repository template '{data.template_name or data.template_id}' not found",
            errors=[{"loc": loc, "msg": "repository template not found"}],
        ) from exc


def _merge_defaults(
    defaults: TemplateProjectDefaults, override: ProjectDefaultsOverride | None
) -> TemplateProjectDefaults:
    """Overrides only the fields the caller sent; an omitted field keeps the template's value."""
    values = defaults.model_dump()
    if override is not None:
        for field in override.model_fields_set:
            values[field] = getattr(override, field)
    return TemplateProjectDefaults.model_validate(values)


async def instantiate_project(
    session: AsyncSession, user: CurrentUser, data: ProjectFromTemplateCreate
) -> ProjectFromTemplateRead:
    """Creates the repository, commits the rendered template and registers the project in one request."""
    template = await _resolve_template(session, data)
    definition = TemplateDefinition.model_validate(template.definition)
    project_name = data.project_name or data.repo_name
    owner = data.owner or user.github_login
    defaults = _merge_defaults(definition.project_defaults, data.project_defaults)

    rendered = repo_templates.render_template(
        definition,
        repo_name=data.repo_name,
        owner=owner,
        project_name=project_name,
        description=data.description,
        project_defaults=defaults,
        parameter_values=data.parameters,
    )

    result = await repo_provisioning.provision_repository(
        session,
        user,
        repo_provisioning.ProvisionRequest(
            repo_name=data.repo_name,
            project_name=project_name,
            owner=data.owner,
            description=data.description,
            files=rendered.files,
            project_defaults=rendered.project_defaults,
            gitignore_template=data.gitignore_template,
            license_template=data.license_template,
        ),
    )
    return ProjectFromTemplateRead(
        project=await projects.to_read(session, result.project),
        repository=GitHubRepositoryRead(**asdict(result.repository)),
        warnings=[ProvisioningWarningRead(**warning.as_dict()) for warning in result.warnings],
    )
