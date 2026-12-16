"""Repository templates: discovery and instantiation (RF-11, US-05, D7)."""

from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from agentic_mcp.client import ApiClient
from agentic_mcp.results import paginate
from agentic_mcp.tools._common import READ_ONLY, Limit, Offset, tool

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
