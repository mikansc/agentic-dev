"""Repository templates: discovery and instantiation (RF-11, US-05, D7)."""

import uuid
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from agentic_mcp.client import ApiClient, ToolError
from agentic_mcp.results import paginate
from agentic_mcp.tools._common import READ_ONLY, WRITE, Limit, Offset, tool
from agentic_mcp.tools.config import RUNNER_SETUP

TEMPLATE_FIELDS = ("id", "name", "description", "is_builtin", "created_at", "updated_at")


def _template_view(template: dict[str, Any]) -> dict[str, Any]:
    """Template metadata and contract; `files` carries the paths only, never the file contents."""
    definition = template.get("definition") or {}
    return {
        **{key: template.get(key) for key in TEMPLATE_FIELDS},
        "parameters": definition.get("parameters", []),
        "project_defaults": definition.get("project_defaults", {}),
        "files": sorted((definition.get("files") or {}).keys()),
    }


def _template_reference(template: str | None) -> dict[str, str]:
    """The backend accepts a UUID or a name; the tool exposes a single `template` argument.

    Omitido, nenhuma referência vai no body: o backend resolve o template embutido "em branco"
    (BUILTIN_BLANK_TEMPLATE_NAME em backend/app/services/repo_templates.py), sem repetir o literal aqui.
    """
    if template is None:
        return {}
    try:
        return {"template_id": str(uuid.UUID(template))}
    except ValueError:
        return {"template_name": template}


def register(mcp: MCPServer, client: ApiClient) -> None:
    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Lista os templates de repositório disponíveis: nome, descrição, se é o template embutido, os "
            "parâmetros que aceita (parameters), os padrões do projeto (project_defaults) e os caminhos dos "
            "arquivos (files, sem o conteúdo). Use o nome ou o ID em create_project_from_template."
        ),
    )
    async def list_repo_templates(limit: Limit = None, offset: Offset = 0) -> dict[str, Any]:
        templates = await client.get("/repo-templates")
        return paginate([_template_view(template) for template in templates], limit, offset)

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Cria um repositório privado no GitHub a partir de um template e cadastra um projeto novo ou o "
            "vincula a um projeto existente quando project_id é informado (com alias opcional). template aceita "
            "o nome ou o ID (UUID) de list_repo_templates; omitido, o backend usa o template embutido 'em branco'. "
            "owner omitido cria na conta pessoal do usuário. Os parâmetros aceitos por cada template estão em "
            "list_repo_templates. Em projeto novo, o MCP não cria token de runner: runner_setup explica como "
            "gerar um na interface. write_adrs (projeto novo; omitido, o backend aplica true) define se as ADRs dos "
            "épicos aprovados são gravadas; não pode ser informado junto com project_id."
        ),
    )
    async def create_project_from_template(
        repo_name: Annotated[str, Field(description="Nome do repositório a criar no GitHub.")],
        template: Annotated[
            str | None,
            Field(
                description=(
                    "Nome ou ID (UUID) do template; omitido, o backend usa o template embutido 'em branco'."
                )
            ),
        ] = None,
        owner: Annotated[
            str | None,
            Field(description="Dono no GitHub (conta pessoal ou organização); omitido, usa a conta pessoal do usuário."),
        ] = None,
        project_id: Annotated[
            str | None,
            Field(
                description=(
                    "ID (UUID) de um projeto existente para vincular o novo repositório; omitido, cria um projeto "
                    "novo. Use list_projects para descobrir."
                )
            ),
        ] = None,
        alias: Annotated[
            str | None,
            Field(
                description=(
                    "Rótulo curto único do vínculo no projeto existente (ex.: api); só se aplica quando "
                    "project_id é informado."
                )
            ),
        ] = None,
        project_name: Annotated[
            str | None,
            Field(
                description=(
                    "Nome do projeto novo; omitido, usa o nome do repositório. Não informe junto com project_id."
                )
            ),
        ] = None,
        description: Annotated[str | None, Field(description="Descrição do repositório (e do projeto, quando novo).")] = None,
        gitignore_template: Annotated[
            str | None,
            Field(description="Nome de um template de .gitignore do GitHub (ex.: Python); omitido, não aplica."),
        ] = None,
        license_template: Annotated[
            str | None,
            Field(description="Chave de uma licença do GitHub (ex.: mit); omitido, não aplica."),
        ] = None,
        parameters: Annotated[
            dict[str, str | bool] | None,
            Field(description="Valores dos parâmetros declarados pelo template; veja list_repo_templates."),
        ] = None,
        write_adrs: Annotated[
            bool | None,
            Field(
                description=(
                    "Só para projeto novo: se as ADRs dos épicos aprovados são gravadas nos repositórios; omitido, "
                    "o backend aplica true. Não informe junto com project_id."
                )
            ),
        ] = None,
    ) -> dict[str, Any]:
        if project_id is not None:
            if write_adrs is not None:
                raise ToolError(
                    "validacao",
                    "write_adrs não se aplica quando project_id é informado; a escolha pertence ao projeto existente "
                    "(use update_project)",
                )
            clean_project_id = project_id.strip()
            if not clean_project_id:
                raise ToolError("validacao", "project_id não pode estar em branco")
            if project_name is not None:
                raise ToolError(
                    "validacao",
                    "project_name não se aplica quando project_id é informado; o repositório será vinculado ao projeto existente",
                )
            body: dict[str, Any] = {
                **_template_reference(template),
                "owner": owner,
                "repo_name": repo_name,
                "alias": alias,
                "description": description,
                "gitignore_template": gitignore_template,
                "license_template": license_template,
                "parameters": parameters or {},
            }
            existing_result: dict[str, Any] = await client.post(
                f"/projects/{clean_project_id}/repositories/from-template", json=body
            )
            # Allowlist: only return the documented link, GitHub metadata, and warnings.
            return {
                "repository": existing_result.get("repository"),
                "github": existing_result.get("github"),
                "warnings": existing_result.get("warnings", []),
            }

        if alias is not None:
            raise ToolError("validacao", "alias só se aplica quando project_id é informado")

        body = {
            **_template_reference(template),
            "owner": owner,
            "repo_name": repo_name,
            "project_name": project_name,
            "description": description,
            "gitignore_template": gitignore_template,
            "license_template": license_template,
            "parameters": parameters or {},
        }
        if write_adrs is not None:
            body["write_adrs"] = write_adrs
        result: dict[str, Any] = await client.post("/projects/from-template", json=body)
        # Allowlist: a new field from the backend never reaches the assistant without an explicit decision.
        return {
            "project": result.get("project"),
            "repository": result.get("repository"),
            "warnings": result.get("warnings", []),
            "runner_setup": RUNNER_SETUP,
        }
