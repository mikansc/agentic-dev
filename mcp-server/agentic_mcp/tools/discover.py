"""Refine a product idea with the project's discover agent until it becomes an epic (features 019 and 029).

An idea is registered `awaiting`, prepared (text, files, links) and only then started: the same flow and rules as
the web. Turns run asynchronously on the project's runner: the operations that start one return the idea with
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
CONFIRM_START = "iniciar aciona o agente; confirme com confirm=true após o ok explícito do usuário sobre o resumo da ideia"
POLL_HINT = "A resposta do agente é assíncrona: consulte get_idea até active_turn ficar nulo."
NOT_STARTED_HINT = (
    "Uma ideia awaiting ainda não começou e é recusada com conflito/idea_not_started: apresente o resumo de "
    "get_idea e chame start_idea_refinement com confirm=true depois do ok do usuário."
)

IdeaId = Annotated[str, Field(description="ID (UUID) da ideia. Use list_ideas para descobrir.")]
IdeaStatus = Literal["awaiting", "refining", "closed", "discarded"]
IdeaFileId = Annotated[str, Field(description="ID (UUID) do arquivo do contexto. Está em context.files de get_idea.")]
IdeaLinkId = Annotated[str, Field(description="ID (UUID) do link do contexto. Está em context.links de get_idea.")]
ExpectedRevision = Annotated[
    int,
    Field(
        ge=0,
        description="context_revision lida em get_idea. Se o texto ou o contexto mudou depois, a resposta é "
        "conflito/idea_changed: leia a ideia de novo.",
    ),
]


class Answer(BaseModel):
    index: int = Field(ge=0, description="Posição da pergunta no card de perguntas (0 = primeira).")
    selected: list[str] = Field(
        default_factory=list,
        description="Rótulos (label) das opções escolhidas; no máximo um se a pergunta não for multiSelect.",
    )
    other: str | None = Field(default=None, description="Resposta livre, quando nenhuma opção serve.")


class IdeaFile(BaseModel):
    name: str = Field(description="Nome do arquivo, com a extensão (ex.: contexto.md).")
    content: str = Field(description="Conteúdo do arquivo, em texto.")


def register(mcp: MCPServer, client: ApiClient) -> None:
    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Lista as ideias de produto (Discover) do projeto, da atividade mais recente para a mais antiga, com "
            "status (awaiting = registrada e ainda não iniciada, refining, closed, discarded), épico gerado e se "
            "há turno do agente em andamento. Aceita buscar por título (q) e filtrar por várias situações de uma "
            "vez (status). A resposta traz total (ideias que atendem aos filtros), project_total (ideias do "
            "projeto sem filtros) e next_offset (offset da próxima página; nulo na última)."
        ),
    )
    async def list_ideas(
        project_id: ProjectId,
        status: Annotated[
            IdeaStatus | list[IdeaStatus] | None,
            Field(
                description="Filtra por status: awaiting, refining, closed ou discarded. Aceita uma situação ou "
                "uma lista de situações (ex.: [\"awaiting\", \"refining\"]); sem filtro, traz todas."
            ),
        ] = None,
        q: Annotated[
            str | None,
            Field(
                description="Busca por título: ignora espaços nas pontas, acentos e maiúsculas, e casa se o título "
                "contém o texto. Vazio não filtra."
            ),
        ] = None,
        limit: Limit = None,
        offset: Offset = 0,
    ) -> dict[str, Any]:
        params = {"status": status, "q": q, "limit": limit, "offset": offset or None}
        result: dict[str, Any] = await client.get(f"/projects/{project_id}/ideas", params=params)
        return result

    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Mostra uma ideia com o texto, o contexto (context: arquivos e links, com o uso de cada limite), a "
            "revisão do contexto (context_revision), a conversa (mensagens em ordem), o turno do agente em "
            "andamento (active_turn) e o rascunho do PRD (draft), quando houver. Uma ideia awaiting ainda não tem "
            "conversa: é o resumo que o usuário confirma antes de start_idea_refinement. Para acompanhar a "
            "resposta do agente, consulte até active_turn ficar nulo."
        ),
    )
    async def get_idea(idea_id: IdeaId) -> dict[str, Any]:
        result: dict[str, Any] = await client.get(f"/ideas/{idea_id}")
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Registra uma ideia de produto no projeto com o status awaiting (aguardando), sem acionar o agente "
            "de discover: não há mensagem nem turno. O título inicial é a primeira linha do texto, com até 120 "
            "caracteres; ajuste-o depois com update_idea_title. Depois, edite o texto (update_idea_text), anexe "
            "arquivos e links e inicie com start_idea_refinement, que é o único gatilho do agente."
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
            "Edita o texto de uma ideia awaiting (1 a 20.000 caracteres); nada é disparado, e o título da ideia não "
            "muda (use update_idea_title para ajustá-lo). Passe a "
            "context_revision lida em get_idea. Com a revisão desatualizada, a resposta é conflito/idea_changed; "
            "ideia já iniciada, fechada ou descartada é recusada, como na web."
        ),
    )
    async def update_idea_text(
        idea_id: IdeaId,
        text: Annotated[str, Field(description="Novo texto da ideia, em texto livre (1 a 20.000 caracteres).")],
        expected_revision: ExpectedRevision,
    ) -> dict[str, Any]:
        result: dict[str, Any] = await client.patch(
            f"/ideas/{idea_id}", json={"text": text, "expected_revision": expected_revision}
        )
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Ajusta o título de uma ideia (1 a 120 caracteres), com as mesmas regras e recusas da tela. O título é "
            "independente do texto: editar o texto não o muda. Vale para ideia awaiting ou refining; ideia "
            "encerrada (fechada ou descartada) é recusada com conflito/idea_not_refining, e conversa técnica de "
            "épico, com technical_conversation. Quebras de linha viram espaço; em branco ou acima de 120 "
            "caracteres é recusado com idea_title_invalid. Passe em expected_title o title lido em get_idea: se o "
            "título mudou depois, a resposta é conflito/idea_title_changed com current_title, e você deve ler a "
            "ideia de novo. Devolve a ideia atualizada e não aciona o agente de discover."
        ),
    )
    async def update_idea_title(
        idea_id: IdeaId,
        title: Annotated[str, Field(description="Novo título da ideia (1 a 120 caracteres; quebras viram espaço).")],
        expected_title: Annotated[
            str, Field(description="O title atual lido em get_idea. Se mudou depois, a resposta é idea_title_changed.")
        ],
    ) -> dict[str, Any]:
        result: dict[str, Any] = await client.put(
            f"/ideas/{idea_id}/title", json={"title": title, "expected_title": expected_title}
        )
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Anexa arquivos Markdown (.md ou .markdown) ao contexto de uma ideia awaiting, com o conteúdo em texto "
            "(name e content). Cada arquivo é validado sozinho, com as regras e os limites da web (nome, "
            "quantidade e caracteres do contexto): devolve a ideia atualizada (idea) e os recusados (rejected, com name, code e "
            "message), mesmo que nenhum tenha entrado. Ideia já iniciada é recusada."
        ),
    )
    async def add_idea_files(
        idea_id: IdeaId,
        files: Annotated[
            list[IdeaFile], Field(description="Arquivos a anexar, até 20 por chamada, com nome e conteúdo.")
        ],
    ) -> dict[str, Any]:
        body = {"files": [file.model_dump() for file in files]}
        result: dict[str, Any] = await client.post(f"/ideas/{idea_id}/files", json=body)
        return result

    @tool(
        mcp,
        annotations=READ_ONLY,
        description=(
            "Lê um arquivo do contexto da ideia, com o conteúdo inteiro (content), em qualquer estágio da ideia. "
            "Os arquivos e seus IDs estão em context.files de get_idea."
        ),
    )
    async def get_idea_file(idea_id: IdeaId, file_id: IdeaFileId) -> dict[str, Any]:
        result: dict[str, Any] = await client.get(f"/ideas/{idea_id}/files/{file_id}")
        return result

    @tool(
        mcp,
        annotations=DESTRUCTIVE,
        description=(
            "Tira um arquivo do contexto de uma ideia awaiting; o conteúdo é apagado e a context_revision muda. "
            "Ideia já iniciada é recusada. Devolve a ideia atualizada."
        ),
    )
    async def delete_idea_file(idea_id: IdeaId, file_id: IdeaFileId) -> dict[str, Any]:
        result: dict[str, Any] = await client.delete(f"/ideas/{idea_id}/files/{file_id}")
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Anexa um link de referência ao contexto de uma ideia awaiting. O endereço nunca é aberto: o agente "
            "recebe só a URL e o que você escrever em title e description. Link inválido ou repetido é "
            "validacao (link_invalid, link_duplicate); com o limite de links atingido, conflito/idea_context_limit. "
            "Devolve a ideia atualizada."
        ),
    )
    async def add_idea_link(
        idea_id: IdeaId,
        url: Annotated[str, Field(description="Endereço http ou https do link.")],
        title: Annotated[str | None, Field(description="Título do link, opcional.")] = None,
        description: Annotated[
            str | None, Field(description="O que o link traz e por que importa, opcional.")
        ] = None,
    ) -> dict[str, Any]:
        body = {"url": url, "title": title, "description": description}
        result: dict[str, Any] = await client.post(f"/ideas/{idea_id}/links", json=body)
        return result

    @tool(
        mcp,
        annotations=DESTRUCTIVE,
        description=(
            "Remove um link do contexto de uma ideia awaiting, de quem quer que o tenha anexado; a context_revision "
            "muda. Ideia já iniciada é recusada. Devolve a ideia atualizada."
        ),
    )
    async def delete_idea_link(idea_id: IdeaId, link_id: IdeaLinkId) -> dict[str, Any]:
        result: dict[str, Any] = await client.delete(f"/ideas/{idea_id}/links/{link_id}")
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Inicia o refinamento de uma ideia awaiting: dispara o primeiro turno do agente de discover no runner "
            "de quem inicia, e é o único gatilho do agente. Antes, apresente ao usuário o resumo de get_idea (texto, "
            "arquivos e links do contexto) e só chame com confirm=true depois do ok explícito dele; sem confirm=true "
            "a chamada é recusada e nada é enviado. Passe a context_revision que esse resumo mostrou: se o texto ou "
            "o contexto mudou, a resposta é conflito/idea_changed, e você deve ler get_idea e apresentar o resumo "
            "de novo antes de tentar outra vez. Ideia já iniciada, fechada ou descartada é recusada, como na web; "
            "sem runner online ou sem agente de discover, conflito/runner_offline ou conflito/discover_agent_missing. "
            f"{POLL_HINT}"
        ),
    )
    async def start_idea_refinement(
        idea_id: IdeaId,
        expected_revision: ExpectedRevision,
        confirm: Annotated[
            bool,
            Field(description="Precisa ser true, depois de o usuário aprovar o resumo da ideia e pedir para iniciar."),
        ] = False,
    ) -> dict[str, Any]:
        if not confirm:
            raise ToolError("validacao", CONFIRM_START, detalhes={"campos": [{"campo": "confirm", "regra": "deve ser true"}]})
        result: dict[str, Any] = await client.post(f"/ideas/{idea_id}/start", json={"expected_revision": expected_revision})
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Envia uma mensagem do usuário na conversa da ideia e dispara um turno do agente. Se houver um card de "
            "perguntas sem resposta, a resposta é conflito/questions_pending: use answer_idea_questions. "
            f"{NOT_STARTED_HINT} {POLL_HINT}"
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
            f"texto em other; senão, validacao/answers_invalid. {NOT_STARTED_HINT} {POLL_HINT}"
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
            f"A ideia continua aberta e pode voltar à conversa. {NOT_STARTED_HINT}"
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
