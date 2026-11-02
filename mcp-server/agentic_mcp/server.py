"""The `agentic-dev` MCP server: one operation per Agentic Dev action, all through /api/v1."""

from mcp.server.mcpserver import MCPServer

from agentic_mcp.client import ApiClient
from agentic_mcp.config import Settings
from agentic_mcp.tools import boards, config, deliveries, discover, kanban, read

INSTRUCTIONS = """\
O Agentic Dev organiza o trabalho em projetos (um repositório GitHub cada). Cada entrega percorre as fases do \
projeto, em ordem: o conteúdo da fase atual é gravado, aprovado e só então a entrega avança. Ao avançar da \
Lista de Tarefas, cada tarefa vira um card no Backlog do quadro Kanban padrão do projeto. Um projeto pode ter \
vários quadros, cada um com suas colunas e agentes: `list_boards` lista os quadros (com o prefixo e as chaves \
das colunas); as tools de Kanban aceitam `board_id` (UUID ou prefixo, ex.: SPEC) e, sem ele, usam o quadro \
padrão. Cada card tem uma chave legível (ex.: SPEC-7), aceita em `card_id` junto com `project_id`. Cards também podem ser criados direto no Kanban com `create_card`, avulsos (sem \
entrega) ou vinculados a uma entrega ativa (só no quadro padrão); `update_card` e `delete_card` só valem para cards no Backlog sem \
execução. Mover um card de coluna dispara os agentes daquela coluna no runner local do projeto. Cada runner executa \
até `max_parallel` jobs ao mesmo tempo (`update_project`); com todas as vagas ocupadas, o card ou a fase fica \
em `waiting_slot` ("aguardando vaga") e começa sozinho quando uma vaga abre, enquanto `queued` continua \
significando sem runner online. Para \
reexecutar ou parar um agente específico do card, consulte `get_card_chain` e use `restart_card_agent` / \
`stop_card_agent`. Colunas podem produzir e consumir handoff (resumo, decisões, pendências, riscos) entre \
si; veja `get_card_handoff` e `update_card_handoff`. Para partir de uma ideia de produto (Discover): `create_idea`, converse com o agente \
(`send_idea_message`, `answer_idea_questions`, consultando `get_idea` até `active_turn` ficar nulo), gere o PRD \
com `close_idea` e crie a Entrega com `confirm_idea` (ideia → PRD → Entrega).

Comece por `list_projects` para obter IDs; use `get_phases` para as chaves das fases e `get_kanban_board` \
para os cards. As listas são paginadas (`limit`, `offset`, `next_offset`). Erros vêm como \
"<categoria>: <mensagem>" (nao_encontrado, validacao, conflito, sem_permissao, nao_autenticado, \
indisponivel); em `conflito/phases_changed`, leia de novo e repita. Arquivar entrega, excluir agente, \
excluir card e descartar ideia são irreversíveis: confirme com o usuário antes de enviar `confirm=true`.\
"""


def build_server(client: ApiClient | None = None) -> MCPServer:
    """The server with every operation registered; without `client`, one configured from the environment."""
    api = client or ApiClient(Settings.from_env())
    server: MCPServer = MCPServer("agentic-dev", instructions=INSTRUCTIONS, version="0.1.0")
    for module in (read, boards, deliveries, kanban, config, discover):
        module.register(server, api)
    return server
