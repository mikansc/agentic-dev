"""Create and archive epics and refine their technical epic (feature 029). The rules (the PRD of a new epic
is approved by its creator, archived epics are read-only, one technical round at a time, …) are the API's;
refusals are passed on unchanged.

The technical refinement is a conversation like the Discover's: the operations that start a turn return
at once, and the assistant polls `get_epic` (open_round, technical_conversation_id) or `get_idea` on the
conversation until its `active_turn` is null.

While the epic's product conversation is reopened (`product_in_review` in `get_epic`, recomeçar conversas D6),
the technical actions and the approval are refused with conflito/product_in_review until the new PRD is
confirmed with `confirm_idea`.
"""

from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel, Field

from agentic_mcp.client import ApiClient, ToolError
from agentic_mcp.tools._common import DESTRUCTIVE, WRITE, BoardRef, EpicId, ProjectId, tool
from agentic_mcp.tools.boards import resolve_board
from agentic_mcp.tools.discover import Answer

CONFIRM_ARCHIVE = "arquivar é permanente; confirme com confirm=true após verificar com o usuário"
TECH_POLL_HINT = (
    "A resposta do agente é assíncrona: consulte get_idea com o technical_conversation_id do épico até "
    "active_turn ficar nulo."
)
PRODUCT_REVIEW_HINT = (
    "Com o produto em revisão (product_in_review em get_epic), a resposta é conflito/product_in_review até o PRD "
    "novo ser confirmado com confirm_idea."
)


Revision = Annotated[
    int, Field(description="technical_revision do épico lido em get_epic; se mudou, a resposta é conflito/technical_changed.")
]


class ReviewItem(BaseModel):
    key: str = Field(description="Chave da decisão a revisar (ex.: D2).")
    comment: str | None = Field(default=None, description="O que incomoda nessa decisão (opcional).")


def _base(project_id: str, epic_id: str) -> str:
    return f"/projects/{project_id}/epics/{epic_id}"


def register(mcp: MCPServer, client: ApiClient) -> None:
    async def conversation_id(project_id: str, epic_id: str) -> str:
        """The epic's technical conversation, which the Discover routes drive."""
        epic: dict[str, Any] = await client.get(_base(project_id, epic_id))
        found = epic.get("technical_conversation_id")
        if not found:
            raise ToolError(
                "conflito", "o refinamento técnico ainda não começou; use start_technical_refinement"
            )
        return str(found)

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Cria um épico no projeto com o PRD informado, que fica aprovado por quem cria (o primeiro gate), "
            "e cria o card controlador (type='epic') no Backlog do quadro informado (ou do quadro padrão). "
            "Para partir de uma ideia, prefira o Discover (confirm_idea), que cria o épico com o PRD revisado. "
            "Devolve o épico criado, com o id usado nas outras operações."
        ),
    )
    async def create_epic(
        project_id: ProjectId,
        title: Annotated[str, Field(description="Título do épico (1 a 300 caracteres).")],
        objective: Annotated[str | None, Field(description="Objetivo do épico, em texto livre.")] = None,
        prd: Annotated[str | None, Field(description="PRD do épico em markdown.")] = None,
        board_id: BoardRef = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"title": title, "objective": objective, "prd": prd}
        if board_id is not None:
            body["board_id"] = await resolve_board(client, project_id, board_id)
        result: dict[str, Any] = await client.post(f"/projects/{project_id}/epics", json=body)
        return result

    @tool(
        mcp,
        annotations=DESTRUCTIVE,
        description=(
            "Arquiva o épico: ele sai da lista e do quadro e fica somente leitura. É PERMANENTE (não existe "
            "desarquivar). Confirme com o usuário e só então chame com confirm=true; sem isso a operação é recusada."
        ),
    )
    async def archive_epic(
        project_id: ProjectId,
        epic_id: EpicId,
        reason: Annotated[str, Field(description="Motivo do arquivamento (1 a 1000 caracteres), registrado no histórico.")],
        confirm: Annotated[
            bool, Field(description="Precisa ser true, depois de o usuário confirmar que quer arquivar.")
        ] = False,
    ) -> dict[str, Any]:
        if not confirm:
            raise ToolError("validacao", CONFIRM_ARCHIVE, detalhes={"campos": [{"campo": "confirm", "regra": "deve ser true"}]})
        result: dict[str, Any] = await client.post(f"{_base(project_id, epic_id)}/archive", json={"reason": reason})
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Inicia o refinamento técnico do épico (em planejamento): cria a conversa técnica com o agente do "
            "pipeline técnico (o preset \"Arquiteto técnico\" quando o projeto não tem um), abre a rodada inicial "
            "e dispara o primeiro turno com o PRD como contexto. Exige runner online (senão, "
            f"conflito/runner_offline); se já começou, conflito/technical_started. {PRODUCT_REVIEW_HINT} "
            f"{TECH_POLL_HINT}"
        ),
    )
    async def start_technical_refinement(project_id: ProjectId, epic_id: EpicId) -> dict[str, Any]:
        result: dict[str, Any] = await client.post(f"{_base(project_id, epic_id)}/technical/start")
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Envia uma mensagem do usuário na conversa técnica do épico e dispara um turno do agente. Só vale com "
            "uma rodada aberta (senão, conflito/round_not_open); com perguntas pendentes, use "
            f"answer_technical_questions. {PRODUCT_REVIEW_HINT} {TECH_POLL_HINT}"
        ),
    )
    async def send_technical_message(
        project_id: ProjectId,
        epic_id: EpicId,
        text: Annotated[str, Field(description="Texto da mensagem, em markdown.")],
    ) -> dict[str, Any]:
        idea_id = await conversation_id(project_id, epic_id)
        result: dict[str, Any] = await client.post(f"/ideas/{idea_id}/messages", json={"text": text})
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Responde o card de perguntas pendente da conversa técnica do épico (o mais recente sem resposta) e "
            "dispara o próximo turno. Uma resposta por pergunta, com opções existentes ou texto em other; senão, "
            f"validacao/answers_invalid. {TECH_POLL_HINT}"
        ),
    )
    async def answer_technical_questions(
        project_id: ProjectId,
        epic_id: EpicId,
        answers: Annotated[list[Answer], Field(description="Uma resposta para cada pergunta do card pendente.")],
    ) -> dict[str, Any]:
        idea_id = await conversation_id(project_id, epic_id)
        idea: dict[str, Any] = await client.get(f"/ideas/{idea_id}")
        pending = [
            m
            for m in idea.get("messages", [])
            if m.get("kind") == "questions" and not (m.get("payload") or {}).get("answered")
        ]
        if not pending:
            raise ToolError("conflito", "a conversa técnica não tem perguntas pendentes")
        body = {
            "question_message_id": pending[-1]["id"],
            "answers": [answer.model_dump(exclude_none=True) for answer in answers],
        }
        result: dict[str, Any] = await client.post(f"/ideas/{idea_id}/answers", json=body)
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Fecha a rodada aberta do refinamento técnico: o agente consolida a conversa no resumo arquitetural e "
            "nas decisões ligadas aos requisitos do PRD. Consulte get_epic até open_round ficar nulo para ver as "
            "decisões; se a resposta do agente for inválida, a rodada continua aberta e a conversa mostra o erro. "
            f"{PRODUCT_REVIEW_HINT}"
        ),
    )
    async def close_technical_refinement(project_id: ProjectId, epic_id: EpicId) -> dict[str, Any]:
        result: dict[str, Any] = await client.post(f"{_base(project_id, epic_id)}/technical/close")
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Envia decisões do épico técnico para revisão: abre uma rodada de revisão na conversa técnica, com só "
            "essas decisões e os comentários como escopo, e dispara o turno do agente. Num épico já aprovado, a "
            "aprovação é invalidada e o épico volta ao planejamento; os cards existentes não mudam. Recusado com "
            "rodada aberta (conflito/round_open) ou turno em andamento. Depois, converse com "
            "send_technical_message e feche com close_technical_refinement; consulte get_epic e get_idea "
            "para acompanhar. Ajuste focado: se os itens enviados forem apenas decisões pendentes (ainda não "
            "aprovadas), a rodada ajusta só elas e as demais decisões ficam como estão; uma decisão fora desse "
            "escopo é sinalizada pelo backend. Para só acrescentar novidades, use start_complementary_round. "
            f"{PRODUCT_REVIEW_HINT}"
        ),
    )
    async def submit_technical_review(
        project_id: ProjectId,
        epic_id: EpicId,
        revision: Revision,
        items: Annotated[
            list[ReviewItem], Field(min_length=1, description="As decisões a revisar (ao menos uma), com comentário opcional.")
        ],
    ) -> dict[str, Any]:
        body = {"revision": revision, "items": [item.model_dump(exclude_none=True) for item in items]}
        result: dict[str, Any] = await client.post(f"{_base(project_id, epic_id)}/technical/review", json=body)
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Aprova o épico técnico (o segundo gate): registra quem aprovou e o quadro onde os cards serão criados, "
            "e o épico passa a preparing. Exige todas as decisões aprovadas e nenhuma rodada aberta "
            "(conflito/round_open ou conflito/epic_state). Confirme com o usuário antes de aprovar. "
            f"{PRODUCT_REVIEW_HINT}"
        ),
    )
    async def approve_epic(
        project_id: ProjectId,
        epic_id: EpicId,
        revision: Revision,
        board_id: BoardRef = None,
    ) -> dict[str, Any]:
        board = await resolve_board(client, project_id, board_id)
        result: dict[str, Any] = await client.post(
            f"{_base(project_id, epic_id)}/approve", json={"revision": revision, "board_id": board}
        )
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Abre uma rodada complementar do épico técnico, com um objetivo obrigatório (o que acrescentar): as "
            "decisões existentes não vão para revisão e o agente propõe só novidades. A rodada precisa ser "
            "fechada com close_technical_refinement ou cancelada com cancel_complementary_round. Recusado com "
            "rodada aberta (conflito/round_open), turno em andamento ou estado inválido do épico; os mesmos "
            f"bloqueios da web chegam sem mudança. {PRODUCT_REVIEW_HINT} {TECH_POLL_HINT}"
        ),
    )
    async def start_complementary_round(
        project_id: ProjectId,
        epic_id: EpicId,
        objective: Annotated[str, Field(description="Objetivo da rodada complementar: o que o agente deve acrescentar.")],
    ) -> dict[str, Any]:
        result: dict[str, Any] = await client.post(
            f"{_base(project_id, epic_id)}/technical/complement", json={"objective": objective}
        )
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Cancela a rodada complementar aberta do épico técnico e o turno em andamento: a rodada é arquivada "
            "sem versões e o que o agente já gerou nela é descartado. Confirme com o usuário antes de cancelar. "
            "Sem rodada complementar aberta, a resposta é o conflito do backend."
        ),
    )
    async def cancel_complementary_round(project_id: ProjectId, epic_id: EpicId) -> dict[str, Any]:
        result: dict[str, Any] = await client.post(f"{_base(project_id, epic_id)}/technical/complement/cancel")
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Confirma as novidades aditivas de uma rodada complementar como uma reaprovação do épico técnico, na "
            "revisão informada: o épico volta a preparar e os cards das novas decisões podem ser gerados com "
            "generate_epic_cards_for_changes. Confirme com o usuário antes de confirmar. Se a revisão mudou, a "
            "resposta é conflito/technical_changed; estado ou rodada inválidos devolvem o conflito do backend. "
            f"{PRODUCT_REVIEW_HINT}"
        ),
    )
    async def confirm_technical_changes(project_id: ProjectId, epic_id: EpicId, revision: Revision) -> dict[str, Any]:
        result: dict[str, Any] = await client.post(
            f"{_base(project_id, epic_id)}/technical/confirm", json={"revision": revision}
        )
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Tenta de novo a preparação de um épico aprovado que falhou (status prepare_failed, motivo em "
            "prepare_error): criar a feature branch com as ADRs, o PR draft e os cards. Em outro estado, a resposta é "
            "conflito/epic_state. A preparação roda no runner: consulte get_epic até job_state ficar nulo."
        ),
    )
    async def retry_epic_preparation(project_id: ProjectId, epic_id: EpicId) -> dict[str, Any]:
        result: dict[str, Any] = await client.post(f"{_base(project_id, epic_id)}/prepare/retry")
        return result

    @tool(
        mcp,
        annotations=WRITE,
        description=(
            "Gera cards só para as decisões que mudaram desde a última geração, depois de uma reaprovação do épico "
            "(status executing e cards_generated_revision menor que approved_revision; senão, conflito/epic_state). "
            "O agente gerador recebe os cards existentes para não repeti-los; os novos entram no Backlog do quadro "
            "do épico. Consulte get_epic até job_state ficar nulo."
        ),
    )
    async def generate_epic_cards_for_changes(project_id: ProjectId, epic_id: EpicId) -> dict[str, Any]:
        result: dict[str, Any] = await client.post(f"{_base(project_id, epic_id)}/cards/generate")
        return result
