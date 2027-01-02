"""Kanban boards (feature 026): list them, and resolve the readable references the other tools accept —
a board prefix (SPEC) for `board_id` and a card key (SPEC-7) for `card_id`."""

import re
import uuid
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from agentic_mcp.client import ApiClient, ToolError
from agentic_mcp.tools._common import READ_ONLY, WRITE, BoardRef, ProjectId, tool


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


async def resolve_repository_ref(client: ApiClient, project_id: str | None, repository_ref: str | None) -> str | None:
    """ID of a project's repository link: None stays None, a UUID passes through, and a label/slug/alias
    is looked up among the project's active links."""
    if repository_ref is None:
        return None
    try:
        uuid.UUID(repository_ref)
        return repository_ref
    except ValueError:
        pass
    if project_id is None:
        raise ToolError(
            "validacao",
            "informe project_id para usar o rótulo do repositório",
            detalhes={"campos": [{"campo": "project_id", "regra": "obrigatório com o rótulo do repositório"}]},
        )
    target = repository_ref.strip().casefold()
    links = await client.get(f"/projects/{project_id}/repositories")
    matches = [
        link
        for link in links
        if link.get("unlinked_at") is None
        and target in {
            str(link.get("label") or "").casefold(),
            str(link.get("repo_slug") or "").casefold(),
            str(link.get("alias") or "").casefold(),
        }
    ]
    if len(matches) == 1:
        return str(matches[0]["id"])
    if not matches:
        raise ToolError(
            "validacao",
            f"repositório '{repository_ref}' não encontrado nos vínculos ativos do projeto",
            detalhes={"campos": [{"campo": "repository_id", "regra": "vínculo ativo do projeto"}]},
        )
    raise ToolError(
        "validacao",
        f"rótulo '{repository_ref}' é ambíguo; informe o ID do repositório",
        detalhes={"campos": [{"campo": "repository_id", "regra": "ID único"}]},
    )


def register(mcp: MCPServer, client: ApiClient) -> None:
    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Quadros Kanban do projeto: o padrão primeiro, depois por criação. Cada quadro traz id, prefixo (usado nas "
            "chaves dos cards, ex.: SPEC-7, e aceito em board_id), nome, descrição, se é o padrão, "
            "default_repository_id e suas colunas em ordem (key, name, role, auto_merge, auto_archive, open_pr). O role diz "
            "qual coluna é a inicial (os cards novos entram nela), qual é a final e quais são livres; auto_merge e "
            "auto_archive valem só na final; open_pr pode estar ativo em no máximo uma coluna por quadro."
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
                    "default_repository_id": board.get("default_repository_id"),
                    "columns": [
                        {
                            "key": c["key"],
                            "name": c["name"],
                            "role": c["role"],
                            "auto_merge": c["auto_merge"],
                            "auto_archive": c["auto_archive"],
                            "open_pr": c.get("open_pr", False),
                        }
                        for c in columns
                    ],
                }
            )
        # An object, not a bare list: MCP would split a list into one content block per item.
        return {"boards": result}

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Define ou remove o repositório padrão de um quadro Kanban (board_id; omitido, o quadro padrão). "
            "Aceita repository_id por ID (UUID) ou rótulo do vínculo ativo do projeto; use clear=true para remover."
        ),
    )
    async def set_board_default_repository(
        project_id: ProjectId,
        board_id: BoardRef = None,
        repository_id: Annotated[
            str | None,
            Field(description="Repositório padrão: ID (UUID) ou rótulo do vínculo ativo do projeto."),
        ] = None,
        clear: Annotated[
            bool,
            Field(description="true para remover o repositório padrão do quadro (envia default_repository_id=null)."),
        ] = False,
    ) -> dict[str, Any]:
        if clear and repository_id is not None:
            raise ToolError(
                "validacao",
                "use repository_id ou clear=true, não os dois",
                detalhes={"campos": [{"campo": "clear", "regra": "não combina com repository_id"}]},
            )
        if not clear and repository_id is None:
            raise ToolError(
                "validacao",
                "informe repository_id ou clear=true",
                detalhes={"campos": [{"campo": "repository_id", "regra": "obrigatório sem clear=true"}]},
            )
        board = await resolve_board(client, project_id, board_id)
        resolved = None if clear else await resolve_repository_ref(client, project_id, repository_id)
        result: dict[str, Any] = await client.patch(
            f"/boards/{board}",
            json={"default_repository_id": resolved},
            keep_null=["default_repository_id"] if clear else [],
        )
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Define qual coluna de um quadro Kanban (board_id; omitido, o quadro padrão) é a inicial e qual é a final, "
            "e as opções da final. Todo quadro tem exatamente uma coluna de cada papel e a mesma coluna não é as duas; "
            "as demais ficam livres. initial e final são chaves de coluna (list_boards); auto_merge liga ou desliga o "
            "merge automático do PR de um card de épico ao entrar na final e auto_archive, o arquivamento automático do "
            "card (omitidos, mantêm o valor atual). open_pr_column define a coluna (chave) que abre o PR do card ao "
            "entrar (opcional; string vazia desativa em todas). A API recusa com column_roles_invalid o que deixar o "
            "quadro sem uma das duas colunas e com column_open_pr_invalid se mais de uma coluna tiver open_pr."
        ),
    )
    async def set_board_column_roles(
        project_id: ProjectId,
        initial: Annotated[str, Field(description="Chave da coluna inicial: onde os cards novos entram.")],
        final: Annotated[str, Field(description="Chave da coluna final, diferente da inicial.")],
        board_id: BoardRef = None,
        auto_merge: Annotated[
            bool | None, Field(description="Merge automático do PR ao entrar na final; omitido, mantém.")
        ] = None,
        auto_archive: Annotated[
            bool | None, Field(description="Arquivamento automático na final; omitido, mantém.")
        ] = None,
        open_pr_column: Annotated[
            str | None,
            Field(description="Chave da coluna que abre o PR ao entrar; omitido, mantém; '' desativa em todas."),
        ] = None,
    ) -> dict[str, Any]:
        if initial == final:
            raise ToolError(
                "validacao",
                "a mesma coluna não pode ser a inicial e a final",
                detalhes={"campos": [{"campo": "final", "regra": "diferente de initial"}]},
            )
        board = await resolve_board(client, project_id, board_id)
        current = await client.get(f"/boards/{board}/columns")
        known = {c["key"] for c in current["columns"]}
        unknown = [key for key in (initial, final) if key not in known]
        if open_pr_column and open_pr_column not in known:
            unknown.append(open_pr_column)
        if unknown:
            raise ToolError(
                "validacao",
                f"coluna não encontrada no quadro: {', '.join(unknown)}",
                detalhes={"campos": [{"campo": "initial/final", "regra": "chave de uma coluna do quadro (list_boards)"}]},
            )
        columns = []
        for column in current["columns"]:
            role = "initial" if column["key"] == initial else "final" if column["key"] == final else "free"
            item: dict[str, Any] = {
                "key": column["key"],
                "name": column["name"],
                "description": column["description"],
                "auto_advance": column["auto_advance"],
                "role": role,
            }
            if open_pr_column is not None:
                item["open_pr"] = column["key"] == open_pr_column
            if role == "final":
                item["auto_merge"] = column["auto_merge"] if auto_merge is None else auto_merge
                item["auto_archive"] = column["auto_archive"] if auto_archive is None else auto_archive
            columns.append(item)
        result: dict[str, Any] = await client.put(
            f"/boards/{board}/columns", json={"expected_version": current["columns_version"], "columns": columns}
        )
        return result
