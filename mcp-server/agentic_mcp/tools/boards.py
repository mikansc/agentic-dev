"""Kanban boards (feature 026): list them, and resolve the readable references the other tools accept —
a board prefix (SPEC) for `board_id` and a card key (SPEC-7) for `card_id`."""

import re
from typing import Any

from mcp.server.mcpserver import MCPServer

from agentic_mcp.client import ApiClient, ToolError
from agentic_mcp.tools._common import READ_ONLY, ProjectId, tool


# A board prefix (2-10 letters) and a card key (PREFIX-N); anything else is taken as an ID.
BOARD_PREFIX = re.compile(r"^[A-Za-z]{2,10}$")
CARD_KEY = re.compile(r"^[A-Za-z]{2,10}-[0-9]+$")


async def resolve_board_ref(client: ApiClient, project_id: str | None, board_ref: str | None) -> str | None:
    """ID of the board for an optional `board_id`: None stays None (the API then keeps the card's board);
    a prefix is looked up in `project_id`, which must be informed; anything else is taken as an ID."""
    if board_ref is None or not BOARD_PREFIX.match(board_ref):
        return board_ref
    if project_id is None:
        raise ToolError(
            "validacao",
            "informe project_id para usar o prefixo do quadro",
            detalhes={"campos": [{"campo": "project_id", "regra": "obrigatório com o prefixo do quadro"}]},
        )
    board = await client.get(f"/projects/{project_id}/boards/by-prefix/{board_ref}")
    return str(board["id"])


async def resolve_board(client: ApiClient, project_id: str, board_ref: str | None) -> str:
    """ID of the board: a prefix is looked up, None is the default board, anything else is an ID."""
    if board_ref is None:
        boards = await client.get(f"/projects/{project_id}/boards")
        return str(next(board["id"] for board in boards if board["is_default"]))
    board = await resolve_board_ref(client, project_id, board_ref)
    assert board is not None
    return board


async def resolve_card(client: ApiClient, card_ref: str, project_id: str | None) -> str:
    """ID of the card: a key (SPEC-7) is looked up in the project, where the prefix is unique; anything
    else is an ID."""
    if not CARD_KEY.match(card_ref):
        return card_ref
    if project_id is None:
        raise ToolError(
            "validacao",
            "informe project_id para usar a chave do card",
            detalhes={"campos": [{"campo": "project_id", "regra": "obrigatório com a chave do card"}]},
        )
    card = await client.get(f"/projects/{project_id}/cards/by-key/{card_ref}")
    return str(card["id"])


def register(mcp: MCPServer, client: ApiClient) -> None:
    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Quadros Kanban do projeto: o padrão primeiro, depois por criação. Cada quadro traz id, prefixo (usado nas "
            "chaves dos cards, ex.: SPEC-7, e aceito em board_id), nome, descrição, se é o padrão e suas colunas em "
            "ordem (key, name, role). Cards de épicos podem estar em qualquer quadro."
        ),
    )
    async def list_boards(project_id: ProjectId) -> dict[str, Any]:
        boards = await client.get(f"/projects/{project_id}/boards")
        result = []
        for board in boards:
            columns = (await client.get(f"/boards/{board['id']}/columns"))["columns"]
            result.append(
                {
                    "id": board["id"],
                    "prefix": board["prefix"],
                    "name": board["name"],
                    "description": board["description"],
                    "is_default": board["is_default"],
                    "columns": [{"key": c["key"], "name": c["name"], "role": c["role"]} for c in columns],
                }
            )
        # An object, not a bare list: MCP would split a list into one content block per item.
        return {"boards": result}
