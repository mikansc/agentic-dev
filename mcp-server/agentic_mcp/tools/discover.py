"""Refine a product idea with the project's discover agent until it becomes an epic (features 019 and 029).

Turns run asynchronously on the project's runner: the operations that start one return the idea with
`active_turn` set, and the assistant polls `get_idea` until it is null to read the agent's reply. The
rules (one turn at a time, pending questions, terminal states, …) are the API's; refusals pass unchanged.
"""

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel, Field

from agentic_mcp.client import ApiClient, ToolError
from agentic_mcp.tools._common import DESTRUCTIVE, READ_ONLY, WRITE, BoardRef, Limit, Offset, ProjectId, tool
from agentic_mcp.tools.boards import BOARD_PREFIX, resolve_board_ref

CONFIRM_DISCARD = "descartar é definitivo; confirme com confirm=true após verificar com o usuário"
POLL_HINT = "A resposta do agente é assíncrona: consulte get_idea até active_turn ficar nulo."

IdeaId = Annotated[str, Field(description="ID (UUID) da ideia. Use list_ideas para descobrir.")]
IdeaStatus = Literal["refining", "closed", "discarded"]


class Answer(BaseModel):
    index: int = Field(ge=0, description="Posição da pergunta no card de perguntas (0 = primeira).")
    selected: list[str] = Field(
        default_factory=list,
        description="Rótulos (label) das opções escolhidas; no máximo um se a pergunta não for multiSelect.",
    )
    other: str | None = Field(default=None, description="Resposta livre, quando nenhuma opção serve.")


def register(mcp: MCPServer, client: ApiClient) -> None:
    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Lista as ideias de produto (Discover) do projeto, da atividade mais recente para a mais antiga, com "
            "status (refining, closed, discarded), épico gerado e se há turno do agente em andamento."
        ),
    )
    async def list_ideas(
        project_id: ProjectId,
        status: Annotated[
            IdeaStatus | None, Field(description="Filtra por status: refining, closed ou discarded.")
        ] = None,
        limit: Limit = None,
        offset: Offset = 0,
    ) -> dict[str, Any]:
        params = {"status": status, "limit": limit, "offset": offset or None}
        result: dict[str, Any] = await client.get(f"/projects/{project_id}/ideas", params=params)
        return result

    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Mostra uma ideia com toda a conversa (mensagens em ordem), o turno do agente em andamento "
            "(active_turn) e o rascunho do PRD (draft), quando houver. Use para acompanhar a resposta do agente: "
            "enquanto active_turn não for nulo, o agente ainda está respondendo."
        ),
    )
    async def get_idea(idea_id: IdeaId) -> dict[str, Any]:
        result: dict[str, Any] = await client.get(f"/ideas/{idea_id}")
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Cria uma ideia de produto no projeto e dispara o primeiro turno do agente de discover no runner "
            "local. Exige runner online e agente de discover configurado (senão, conflito/runner_offline ou "
            f"conflito/discover_agent_missing). {POLL_HINT}"
        ),
    )
    async def create_idea(
        project_id: ProjectId,
        text: Annotated[str, Field(description="Descrição da ideia, em texto livre (1 a 20.000 caracteres).")],
    ) -> dict[str, Any]:
        result: dict[str, Any] = await client.post(f"/projects/{project_id}/ideas", json={"text": text})
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Envia uma mensagem do usuário na conversa da ideia e dispara um turno do agente. Se houver um card de "
            "perguntas sem resposta, a resposta é conflito/questions_pending: use answer_idea_questions. "
            f"{POLL_HINT}"
        ),
    )
    async def send_idea_message(
        idea_id: IdeaId,
        text: Annotated[str, Field(description="Texto da mensagem, em markdown.")],
    ) -> dict[str, Any]:
        result: dict[str, Any] = await client.post(f"/ideas/{idea_id}/messages", json={"text": text})
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Responde o card de perguntas pendente do agente (mensagem kind=questions com answered=false) e "
            "dispara o próximo turno. Precisa de exatamente uma resposta por pergunta, com opções existentes ou "
            f"texto em other; senão, validacao/answers_invalid. {POLL_HINT}"
        ),
    )
    async def answer_idea_questions(
        idea_id: IdeaId,
        question_message_id: Annotated[
            str, Field(description="ID da mensagem de perguntas pendente (de get_idea).")
        ],
        answers: Annotated[list[Answer], Field(description="Uma resposta para cada pergunta do card.")],
    ) -> dict[str, Any]:
        body = {
            "question_message_id": question_message_id,
            "answers": [answer.model_dump(exclude_none=True) for answer in answers],
        }
        result: dict[str, Any] = await client.post(f"/ideas/{idea_id}/answers", json=body)
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Interrompe o turno do agente em andamento na ideia; a mensagem que o originou fica como interrompida. "
            "Se o turno já terminou, a resposta é conflito/turn_not_running."
        ),
    )
    async def cancel_idea_turn(
        idea_id: IdeaId,
        turn_id: Annotated[str, Field(description="ID do turno em andamento (active_turn.id de get_idea).")],
    ) -> dict[str, Any]:
        result: dict[str, Any] = await client.post(f"/ideas/{idea_id}/turns/{turn_id}/cancel")
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Encerra o refinamento: o agente consolida a conversa num PRD (turno de fechamento). Consulte get_idea "
            "até active_turn ficar nulo e draft estar preenchido; depois revise com o usuário e chame confirm_idea. "
            "A ideia continua aberta e pode voltar à conversa."
        ),
    )
    async def close_idea(idea_id: IdeaId) -> dict[str, Any]:
        result: dict[str, Any] = await client.post(f"/ideas/{idea_id}/close")
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Cria o épico a partir da ideia com o título, o objetivo e o PRD revisados (pré-preencha com o draft "
            "de get_idea) e cria o card controlador (type='epic') no Backlog do quadro informado (UUID ou prefixo, "
            "ou quadro padrão). Confirmar aprova o PRD (o primeiro gate do épico) e a ideia fica closed. "
            "Sem rascunho, a resposta é conflito/no_draft. Devolve a ideia e o epic_id."
        ),
    )
    async def confirm_idea(
        idea_id: IdeaId,
        title: Annotated[str, Field(description="Título do épico (não vazio).")],
        objective: Annotated[str, Field(description="Objetivo do épico, em 1 a 3 frases.")],
        prd: Annotated[str, Field(description="PRD completo em markdown (não vazio).")],
        board_id: BoardRef = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"title": title, "objective": objective, "prd": prd}
        if board_id is not None:
            if BOARD_PREFIX.match(board_id):
                idea: dict[str, Any] = await client.get(f"/ideas/{idea_id}")
                resolved_board = await resolve_board_ref(client, str(idea["project_id"]), board_id)
            else:
                resolved_board = board_id
            body["board_id"] = resolved_board
        result: dict[str, Any] = await client.post(f"/ideas/{idea_id}/confirm", json=body)
        return result

    @tool(
        mcp,
        annotations=DESTRUCTIVE,
        description=(
            "Descarta a ideia: ela fica discarded, só leitura, e não pode mais virar épico (irreversível). Não "
            "vale com turno em andamento. Confirme com o usuário e só então chame com confirm=true."
        ),
    )
    async def discard_idea(
        idea_id: IdeaId,
        confirm: Annotated[
            bool, Field(description="Precisa ser true, depois de o usuário confirmar que quer descartar.")
        ] = False,
    ) -> dict[str, Any]:
        if not confirm:
            raise ToolError("validacao", CONFIRM_DISCARD, detalhes={"campos": [{"campo": "confirm", "regra": "deve ser true"}]})
        result: dict[str, Any] = await client.post(f"/ideas/{idea_id}/discard")
        return result
