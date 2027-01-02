"""The `agentic-dev` MCP server: one operation per Agentic Dev action, all through /api/v1."""

from mcp.server.mcpserver import MCPServer

from agentic_mcp.client import ApiClient
from agentic_mcp.config import Settings
from agentic_mcp.tools import boards, config, discover, epics, kanban, notes, read, templates

INSTRUCTIONS = """\
O Agentic Dev organiza o trabalho em projetos (com um ou mais repositórios GitHub vinculados). Para descobrir os templates de \
repositório disponíveis, com os parâmetros, os padrões do projeto e os caminhos dos arquivos de cada um, use \
`list_repo_templates`; para criar o repositório e o projeto juntos (ou vincular a um projeto existente com `project_id` e `alias` opcionais) a partir de um template, use \
`create_project_from_template` (template por nome ou UUID; omitido, "em branco"). Para projetos sem template, `create_project` aceita `repositories`; os vínculos podem ser consultados em `list_project_repositories` e editados com `add_project_repository`, `update_project_repository` e `unlink_project_repository`. O trabalho de uma ideia vive num \
épico: PRD, épico técnico (decisões de engenharia ligadas aos requisitos do PRD), cards no Kanban, progresso e \
relatório. O caminho é ideia → preparar → iniciar → conversar → PRD → épico: `create_idea` só registra a ideia, \
aguardando (`awaiting`), e não aciona o agente. Prepare o contexto com `update_idea_text` (texto), `add_idea_files`, \
`get_idea_file` e `delete_idea_file` (arquivos Markdown) e `add_idea_link` e `delete_idea_link` (links de referência), \
sempre com os mesmos limites e validações da web. Apresente ao usuário o resumo de `get_idea` (texto, arquivos, links) \
e, só depois do ok explícito dele, chame `start_idea_refinement` com a `context_revision` desse resumo e \
`confirm=true`: é o único gatilho do agente. Se a resposta for `idea_changed` (o texto ou o contexto mudou), leia \
`get_idea` e apresente o resumo de novo antes de tentar outra vez; ideia já iniciada não aceita mais edição nem novo \
início. Depois, converse com o agente (`send_idea_message`, `answer_idea_questions`, consultando `get_idea` até \
`active_turn` ficar nulo), gere o PRD com `close_idea` e crie o épico com `confirm_idea`, que aprova o PRD. O épico técnico é refinado numa conversa do mesmo jeito: \
`start_technical_refinement`, `send_technical_message` / `answer_technical_questions` e \
`close_technical_refinement`, que gera o resumo e as decisões (consulte `get_epic` até `open_round` ficar nulo). \
Decisões a rever vão para uma nova rodada com `submit_technical_review` (só pendentes: ajuste focado); novidades \
aditivas vão numa rodada complementar (`start_complementary_round`, `cancel_complementary_round`, e \
`confirm_technical_changes` para confirmá-las; confirme com o usuário antes de cancelar ou confirmar); com todas aprovadas, `approve_epic` \
aprova o épico e escolhe o quadro dos cards. A aprovação prepara no runner a feature branch com as ADRs, o PR \
draft e os cards; se falhar, use `retry_epic_preparation`, e após uma reaprovação \
`generate_epic_cards_for_changes` gera cards só para as decisões alteradas. \
`list_epics`, `get_epic`, `list_epic_cards` e `get_epic_report` mostram os épicos. Um projeto pode ter vários quadros, cada um com suas colunas e agentes: `list_boards` lista \
os quadros (com o prefixo e as chaves das colunas); as tools de Kanban aceitam `board_id` (UUID ou prefixo, \
ex.: SPEC) e, sem ele, usam o quadro padrão. Cada card tem uma chave legível (ex.: SPEC-7), aceita em `card_id` \
junto com `project_id`. Cards são criados direto no Kanban com `create_card`, avulsos ou vinculados a um épico \
ativo (`epic_id`, em qualquer quadro), com o tipo em `type` (`task`=Tarefa, `epic`=Épico, `bug`=Bug, \
`study`=Estudo; omitido, Tarefa). `update_card` aceita `type`: um payload só com `type` reclassifica o card em \
qualquer coluna e status, inclusive arquivado, sem confirmação. Título, descrição, vínculo de épico e \
`delete_card` só valem para cards no Backlog sem execução. Ambos `create_card` e `update_card` aceitam \
`github_issue_number` (número, `#123` ou URL) para vincular uma issue do GitHub ao card (também sujeito à regra \
do Backlog na edição; `clear_github_issue=true` remove o vínculo). Mover um card de coluna dispara os agentes daquela \
coluna no runner local do projeto; com `board_id` \
de outro quadro, o card muda de quadro com nova chave e número, sem disparar agentes e com a Execução Agêntica \
(`agentic_execution`) desligada. A flag controla só os disparos automáticos: `set_card_agentic_execution` liga ou \
desliga, `create_card` pode criá-la desligada e `run_card` executa a cadeia da coluna na hora com a flag ligada ou \
desligada, desde que o card não tenha execução ativa; com execução ativa, a resposta é conflito. O limite de \
jobs simultâneos por runner é global nesta versão; com todas as vagas ocupadas, o card fica em \
`waiting_slot` ("aguardando vaga") e começa sozinho quando uma vaga abre, enquanto `queued` continua \
significando sem runner online. Com runner online sem o clone do repositório, o card fica em `waiting_clone` \
("aguardando clone") até o dono confirmar o clone na interface web e o clone terminar; recusar o clone leva o card \
a `failed`, e `retry_card` pede o clone de novo. Para agir sobre a cadeia do card, consulte `get_card_chain`: \
`run_card_agent` executa só um agente (Play, conforme `can_run`), `restart_card_agent` reinicia a partir de um \
agente e segue até o fim, `stop_card_agent` para o agente em execução, e `run_card` / `retry_card` executam a \
cadeia inteira desde o início. O que cada agente lê e produz de handoff (resumo, decisões, pendências, riscos, \
referências e extras) é definido no `context_manifest` do cadastro do agente (`create_agent`/`update_agent`, lido em \
`get_agent`/`list_agents`); `get_card_handoff` / `update_card_handoff` leem e editam o handoff do card por agente.
Notas pessoais são privadas do usuário autenticado (opcionais por projeto, texto de até 20.000 caracteres): \
`list_notes` lista notas (padrão `active`; aceita `archived` ou `all`), `get_note` lê uma nota, `create_note` \
cria, `update_note` edita (`clear_project=true` desvincula do projeto), `archive_note` arquiva (reversível, sem \
confirmação) e `reopen_note` reabre. Para levar uma nota ao Discover, leia o texto com `get_note` ou `list_notes` \
e registre com `create_idea`; o agente só começa depois do passo de iniciar (`start_idea_refinement`, com a \
confirmação do usuário). As tags de agentes vivem num catálogo global compartilhado por todos os projetos: \
`list_agent_tags` lista as tags com uso real, `create_agent_tag` e `update_agent_tag` gerenciam o catálogo e \
`delete_agent_tag` exclui diretamente tags sem uso (tags em uso retornam conflito até `confirm=true`). \
`list_agents` aceita filtros (`scope`, `q`, `tag_ids`, `tag_mode`, `untagged`) e `create_agent`/`update_agent` \
aceitam `tag_ids` (omitido mantém em `update_agent`; `[]` limpa). Tokens `read` executam apenas leitura; mutações exigem token `write`.

Comece por `list_projects` para obter IDs e use `get_kanban_board` para os cards. As listas são paginadas \
(`limit`, `offset`, `next_offset`). Erros vêm como "<categoria>: <mensagem>" (nao_encontrado, validacao, \
conflito, sem_permissao, nao_autenticado, indisponivel); num conflito por dado desatualizado, leia de novo e \
repita. Arquivar épico, excluir agente, excluir card, excluir arquivo ou link do contexto da ideia e descartar ideia \
são irreversíveis: confirme com o usuário antes. Descartar ideia e iniciar o refinamento exigem \
`confirm=true`, enviado só depois da confirmação do usuário.\
"""


def build_server(client: ApiClient | None = None) -> MCPServer:
    """The server with every operation registered; without `client`, one configured from the environment."""
    api = client or ApiClient(Settings.from_env())
    server: MCPServer = MCPServer("agentic-dev", instructions=INSTRUCTIONS, version="0.1.0")
    for module in (read, boards, epics, kanban, config, discover, notes, templates):
        module.register(server, api)
    return server
