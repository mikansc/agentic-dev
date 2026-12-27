"""Personal notes operations (/api/v1/notes, epic bc12fa44, D2, D5)."""

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from agentic_mcp.client import ApiClient, ToolError
from agentic_mcp.tools._common import READ_ONLY, WRITE, Offset, tool

NOTE_TEXT_MAX = 20_000

NoteId = Annotated[str, Field(description="ID (UUID) da nota. Use list_notes para descobrir.")]
NoteStatusFilter = Literal["active", "archived", "all"]
NoteText = Annotated[
    str,
    Field(
        min_length=1,
        max_length=NOTE_TEXT_MAX,
        description="Texto da nota (1 a 20.000 caracteres).",
    ),
]


def _validate_note_text(text: str) -> str:
    stripped = text.strip()
    if not stripped:
        raise ToolError(
            "validacao",
            "o texto da nota não pode ficar vazio",
            detalhes={"campos": [{"campo": "text", "regra": "não pode ser vazio"}]},
        )
    if len(stripped) > NOTE_TEXT_MAX:
        raise ToolError(
            "validacao",
            f"o texto da nota deve ter no máximo {NOTE_TEXT_MAX} caracteres",
            detalhes={"campos": [{"campo": "text", "regra": f"máximo de {NOTE_TEXT_MAX} caracteres"}]},
        )
    return stripped


def register(mcp: MCPServer, client: ApiClient) -> None:
    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Lista as notas pessoais do usuário autenticado, da atualização mais recente para a mais antiga. "
            "Por padrão retorna apenas notas ativas (status=active); aceita archived ou all, além de filtros por "
            "projeto (project_id, unassigned_only, include_unassigned) e paginação (limit, offset)."
        ),
    )
    async def list_notes(
        status: Annotated[
            NoteStatusFilter,
            Field(description="Filtra por status: active (padrão), archived ou all (todas)."),
        ] = "active",
        project_id: Annotated[
            str | None,
            Field(description="Filtra notas vinculadas a este projeto (ID UUID). Use list_projects para descobrir."),
        ] = None,
        unassigned_only: Annotated[
            bool,
            Field(description="true para listar apenas notas sem projeto vinculado (não combine com project_id)."),
        ] = False,
        include_unassigned: Annotated[
            bool,
            Field(description="true para incluir notas sem projeto junto às do project_id informado."),
        ] = False,
        limit: Annotated[
            int | None,
            Field(ge=1, le=100, description="Máximo de itens por página (padrão 50, máximo 100)."),
        ] = None,
        offset: Offset = 0,
    ) -> dict[str, Any]:
        params = {
            "status": None if status == "all" else status,
            "project_id": project_id,
            "unassigned_only": True if unassigned_only else None,
            "include_unassigned": True if include_unassigned else None,
            "limit": limit,
            "offset": offset or None,
        }
        result: dict[str, Any] = await client.get("/notes", params=params)
        return result

    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Lê os detalhes de uma nota pessoal pelo ID (texto, status, projeto vinculado e datas). "
            "Para transformar uma nota em ideia no Discover, leia o texto com esta tool e chame create_idea, que só "
            "registra a ideia (awaiting); o agente começa depois de start_idea_refinement com confirm=true."
        ),
    )
    async def get_note(note_id: NoteId) -> dict[str, Any]:
        result: dict[str, Any] = await client.get(f"/notes/{note_id}")
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Cria uma nota pessoal para o usuário autenticado, opcionalmente vinculada a um projeto (project_id). "
            "O texto é normalizado e deve ter entre 1 e 20.000 caracteres."
        ),
    )
    async def create_note(
        text: NoteText,
        project_id: Annotated[
            str | None,
            Field(description="ID (UUID) opcional do projeto para vincular à nota. Use list_projects para descobrir."),
        ] = None,
    ) -> dict[str, Any]:
        validated_text = _validate_note_text(text)
        result: dict[str, Any] = await client.post(
            "/notes",
            json={"text": validated_text, "project_id": project_id},
        )
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Edita uma nota pessoal (texto e/ou vínculo de projeto). Use clear_project=true para desvincular a nota "
            "do projeto (envia project_id=null). Informe ao menos um de text, project_id ou clear_project=true."
        ),
    )
    async def update_note(
        note_id: NoteId,
        text: Annotated[
            str | None,
            Field(min_length=1, max_length=NOTE_TEXT_MAX, description="Novo texto da nota (1 a 20.000 caracteres)."),
        ] = None,
        project_id: Annotated[
            str | None,
            Field(description="Novo ID (UUID) do projeto para vincular à nota. Use list_projects para descobrir."),
        ] = None,
        clear_project: Annotated[
            bool,
            Field(description="true para remover o vínculo com o projeto (envia project_id=null)."),
        ] = False,
    ) -> dict[str, Any]:
        if clear_project and project_id is not None:
            raise ToolError(
                "validacao",
                "use project_id ou clear_project=true, não os dois",
                detalhes={"campos": [{"campo": "clear_project", "regra": "não combina com project_id"}]},
            )
        if not clear_project and text is None and project_id is None:
            raise ToolError(
                "validacao",
                "informe ao menos um de text, project_id ou clear_project=true",
                detalhes={"campos": [{"campo": "text", "regra": "ao menos um campo"}]},
            )
        validated_text = _validate_note_text(text) if text is not None else None
        body: dict[str, Any] = {
            "text": validated_text,
            "project_id": None if clear_project else project_id,
        }
        keep_null = ("project_id",) if clear_project else ()
        result: dict[str, Any] = await client.patch(f"/notes/{note_id}", json=body, keep_null=keep_null)
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Arquiva uma nota pessoal (operação reversível e idempotente, sem confirmação). "
            "Use reopen_note para reabrir uma nota arquivada."
        ),
    )
    async def archive_note(note_id: NoteId) -> dict[str, Any]:
        result: dict[str, Any] = await client.post(f"/notes/{note_id}/archive")
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description="Reabre uma nota pessoal arquivada, voltando-a ao status active (operação idempotente).",
    )
    async def reopen_note(note_id: NoteId) -> dict[str, Any]:
        result: dict[str, Any] = await client.post(f"/notes/{note_id}/reopen")
        return result
