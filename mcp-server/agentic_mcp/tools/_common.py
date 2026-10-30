"""Parameter types and annotations shared by the operation modules."""

import functools
from collections.abc import Awaitable, Callable
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.types import CallToolResult, TextContent, ToolAnnotations
from pydantic import Field

from agentic_mcp.client import ToolError

READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)
DESTRUCTIVE = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False)

ProjectId = Annotated[str, Field(description="ID (UUID) do projeto. Use list_projects para descobrir.")]
DeliveryId = Annotated[str, Field(description="ID (UUID) da entrega. Use list_deliveries para descobrir.")]
CardId = Annotated[
    str,
    Field(
        description="Card: ID (UUID) ou chave legível (ex.: SPEC-7). Com a chave, informe também project_id. "
        "Use get_kanban_board ou list_delivery_cards."
    ),
]
CardProjectId = Annotated[
    str | None, Field(description="ID (UUID) do projeto; obrigatório quando card_id é a chave legível (ex.: SPEC-7).")
]
BoardRef = Annotated[
    str | None,
    Field(description="Quadro: ID (UUID) ou prefixo (ex.: SPEC). Omitido = quadro padrão. Use list_boards para descobrir."),
]
AgentId = Annotated[str, Field(description="ID (UUID) do agente. Use list_agents para descobrir.")]
PhaseKey = Annotated[
    str, Field(description="Chave da fase (ex.: discovery, task_breakdown). Use get_phases para ver as chaves.")
]
StepIndex = Annotated[int, Field(ge=0, description="Posição do agente na cadeia da coluna (de get_card_chain).")]
ChainAgentId = Annotated[
    str,
    Field(description="ID do agente esperado nessa posição (de get_card_chain); protege contra cadeia alterada."),
]
Limit = Annotated[int | None, Field(description="Máximo de itens por página (padrão 50, máximo 200).")]
Offset = Annotated[int, Field(description="Posição inicial da página; use o next_offset da página anterior.")]
ColumnParam = Annotated[
    str,
    Field(
        description="Chave da coluna no quadro (ex.: backlog, doing, c_1a2b3c4d). As colunas de cada quadro "
        "estão em list_boards."
    ),
]


ToolFn = Callable[..., Awaitable[Any]]


def tool(mcp: MCPServer, *, annotations: ToolAnnotations, description: str) -> Callable[[ToolFn], ToolFn]:
    """Registers an operation whose ToolError becomes an `isError` result with exactly the R9 text.

    (MCPServer would prefix the text with "Error executing tool <name>:", hiding the category.)
    """

    def decorator(fn: ToolFn) -> ToolFn:
        @functools.wraps(fn)
        async def run_tool(*args: Any, **kwargs: Any) -> Any:
            try:
                return await fn(*args, **kwargs)
            except ToolError as error:
                return CallToolResult(content=[TextContent(type="text", text=str(error))], is_error=True)

        mcp.add_tool(run_tool, description=description, annotations=annotations)
        return fn

    return decorator
