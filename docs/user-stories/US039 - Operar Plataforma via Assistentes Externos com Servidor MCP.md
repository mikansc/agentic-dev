# US039 - Operar Plataforma via Assistentes Externos com Servidor MCP

## 1. Identificação e Enquadramento
- **ID:** US039
- **Épico / Domínio:** Observabilidade de Consumo, Triagem e Servidor MCP
- **Prioridade:** P1
- **Superfícies:** Endpoint HTTP Remoto (`POST /mcp` e `POST /mcp/`), CLI Local (`agentic-mcp` via `stdio`), 85 Tools MCP (`read.py`, `boards.py`, `discover.py`, `epics.py`, `kanban.py`, `notes.py`, `config.py`, `templates.py`)
- **Casos de Uso Relacionados:** [UC037](../use-cases/UC037%20-%20Integrar%20Assistentes%20Externos%20via%20Servidor%20MCP%20Local%20ou%20Remoto.md)

## 2. História de Usuário
> **Como** pessoa desenvolvedora utilizando um assistente externo compatível com MCP (Claude Code, Claude Desktop, Cursor, etc.),
> **Quero** conectar meu assistente usando apenas URL + Personal Access Token (remoto `/mcp`) ou transporte local `stdio` (`agentic-mcp`) para consultar estado e conduzir fluxos de Discover, Épicos, Kanban e Configuração,
> **Para que** eu acelere o gerenciamento de projetos e tarefas diretamente do terminal ou editor com as mesmas regras de negócio, permissões e garantias de segurança da interface web.

## 3. Contexto e Motivação
- Permitir interação fluida de assistentes de IA com o ciclo de desenvolvimento da plataforma — primeiro via `stdio` (`specs/010-agentic-dev-mcp-server`) e depois diretamente via endpoint remoto stateless `/mcp` sem instalação local (`specs/011-remote-mcp-endpoint`) — mantendo paridade estrita com `/api/v1` e limites de contexto seguros.

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Conexão remota stateless (`/mcp`) ou local (`agentic-mcp`) por Token Pessoal
- **Dado** um usuário com token `agd_pat_...` de escopo `read` ou `write` (e `AGENTIC_MCP_HTTP_ENABLED=true` no modo remoto),
- **Quando** um cliente MCP envia `POST /mcp` com `Authorization: Bearer <token>` ou executa `agentic-mcp` com `AGENTIC_MCP_URL` e `AGENTIC_MCP_TOKEN`,
- **Então** o servidor autentica a identidade do usuário dono do token, permite uso concorrente por múltiplos usuários e recusa cookies de sessão web (`401` `WWW-Authenticate: Bearer`) e tokens de escopo `runner` (`403`).

### CA02 - Paridade de fluxo entre as 85 tools com endereçamento amigável e limites de contexto
- **Dado** um assistente conectado operando descoberta (`get_current_user`, `list_projects`, `get_project`, `list_project_repositories`, `get_kanban_board`, `list_epics`, `get_epic`, `list_models`, `list_repo_templates`), configuração de projeto e vínculos (`create_project` com `repositories` e `write_adrs` opcional, `update_project` com `name`, `description` e `write_adrs`, `add_project_repository`, `update_project_repository`, `unlink_project_repository`), Discover (o fluxo de ideia em dois passos: `create_idea` registra, `update_idea_text`, `update_idea_title` (ajusta o título em `awaiting` e `refining`), `add_idea_files`, `get_idea_file`, `delete_idea_file`, `add_idea_link` e `delete_idea_link` preparam o contexto, `start_idea_refinement` inicia; `confirm_idea` com `board_id` opcional), Épicos (`create_epic` com `board_id` opcional e criação automática do card controlador `type = "epic"`), Kanban (incluindo `type` em cards, regras do card `epic`, `get_card_handoff` e `update_card_handoff` por `agent_id`), Notas e configuração (`create_agent`/`update_agent` com `context_manifest`),
- **Quando** chama as tools referenciando quadros por UUID ou prefixo (`SPEC`), cards por UUID ou chave (`SPEC-7`) e templates por nome ou UUID,
- **Então** listas retornam paginadas (50 padrão, máx. 200; logs até 2000), textos longos truncam com segurança em 20.000 chars (`truncated: true`, `truncated_note`), campos de segredo/hash nunca são expostos, `create_agent` e `update_agent` aceitam `context_manifest` (lido em `list_agents`/`get_agent`, com `warnings` não bloqueantes e bloqueio `conflito`/`manifest_breaks_chain` com `usages` ao quebrar uma cadeia em uso), as descrições de `run_card_agent` e `restart_card_agent` dizem que cada agente recebe o contexto definido no seu `context_manifest`, `get_card_handoff` e `update_card_handoff` operam por `agent_id` (devolvendo e mantendo as `refs` da versão anterior), `list_project_repositories` lista apenas vínculos ativos, `add_project_repository` reativa o mesmo slug desvinculado, `unlink_project_repository` faz desvínculo lógico devolvendo erros de bloqueio com `blockers`, e `create_project_from_template` cria repositório privado + projeto novo (com um vínculo ativo, retornando `project`, `repository`, `warnings` e `runner_setup`) ou vincula o novo repositório a um projeto existente quando `project_id` é informado (com `alias` opcional, retornando `repository`, `github` e `warnings`).

### CA03 - Proteção de escrita por escopo `read`, confirmação em destrutivas e erros semânticos
- **Dado** um token `read` tentando mutação, uma chamada destrutiva (`archive_epic`, `delete_agent`, `delete_card`, `discard_idea`) sem `confirm=true`, ou erro de domínio/validação na API,
- **Quando** a tool executa,
- **Então** token `read` é recusado, tools destrutivas exigem `confirm=true` explícito e falhas HTTP são traduzidas em `ToolError` semântico `<categoria>: <mensagem>` (`nao_encontrado`, `validacao` — incluindo parâmetro inválido e `repositories` vazio —, `conflito` — incluindo `epic_card_already_exists`, `epic_card_agent_forbidden`, `epic_completion_blocked`, `epic_state`, `duplicate_repository`, `duplicate_alias`, `last_repository`, `repository_unlink_blocked` com `blockers` e `repository_unlinked` —, `sem_permissao` — incluindo `repo_access_denied` com `repositories` —, `nao_autenticado`, `indisponivel`).

### CA05 - Ideia registrada pelo assistente só começa com confirmação explícita
- **Dado** um assistente com token `write` que registrou uma ideia com `create_idea`,
- **Quando** prepara o contexto e chama `start_idea_refinement` com `expected_revision` (a `context_revision` do resumo de `get_idea`) e `confirm=true` depois do ok do usuário,
- **Então** a ideia começa como na web (primeira mensagem, linha de contexto lido e turno do agente); sem `confirm=true` a chamada é recusada (`validacao`) e nada é enviado, com a revisão desatualizada responde `conflito` com `code=idea_changed`, e `create_idea` sozinho deixa a ideia `awaiting`, visível na web, sem agente nem turno.

### CA04 - Visibilidade do veredito (`outcome` / `outcome_reason`) via MCP
- **Dado** um assistente chamando `list_card_runs` ou `get_card_chain` (cada passo em `latest_run`),
- **Quando** as execuções de um card são devolvidas,
- **Então** cada execução traz `outcome` (`success`, `error` ou `null`) e `outcome_reason` (motivo do veredito de erro ou `null`), com execuções puladas e as anteriores à migração `0039` marcadas como `outcome = null`.

## 5. Regras e Restrições de Negócio
- **RN01:** Todas as 85 tools delegam integralmente às rotas REST `/api/v1/*` (em processo via `ASGITransport` no modo HTTP ou HTTPS no `stdio`), garantindo 100% de consistência com regras de negócio, permissões do dono e validações.
- **RN02:** Operações administrativas fora da v1 (excluir projeto/épico, gerenciar usuários, emitir/revogar tokens, operar clones/runners) permanecem restritas fora do MCP.
- **RN03:** `POST /mcp` é stateless (`GET /mcp` não mantém streams SSE abertos); quando `AGENTIC_MCP_HTTP_ENABLED=false`, responde `404`.
- **RN04:** As tools de templates (`list_repo_templates` e `create_project_from_template`) delegam a `GET /api/v1/repo-templates`, `POST /api/v1/projects/from-template` e `POST /api/v1/projects/{project_id}/repositories/from-template`; o PAT pessoal do GitHub nunca é lido nem exposto, e o CRUD de templates e a gestão de PAT permanecem fora do MCP (D7).
- **RN05:** As tools de vínculos de repositório delegam às mesmas rotas REST e regras da interface: `create_project` exige `repositories` com ao menos um item (validando duplicidade e acesso por repositório) e aceita `write_adrs` opcional (padrão `true`), `update_project` altera `name`, `description` e `write_adrs`, `create_project_from_template` aceita `write_adrs` apenas para projeto novo (recusando junto com `project_id`), `update_project_repository` não altera a URL e aceita string vazia para limpar `alias`/`worktree_setup_command`, e `unlink_project_repository` não pede `confirm` porque a desvinculação é lógica e reversível ao adicionar de novo o mesmo slug. A republicação manual do comentário de ADRs (**Publicar de novo**) é exclusiva da web/REST e não possui tool MCP.
- **RN07:** O fluxo de ideias pelo MCP tem paridade com a web: `create_idea` só registra e `start_idea_refinement` (com `confirm=true`) é o único gatilho do agente; depois do início o contexto fica congelado (`idea_already_started`) e `get_idea_file` continua lendo em qualquer estágio. Assistentes e automações que dependiam de `create_idea` iniciar a conversa precisam do passo extra (`docs/releases/contexto-da-ideia-no-discover.md`).
- **RN06:** O modelo de fallback e o esforço dele têm paridade com a interface web: `create_agent`/`update_agent` configuram `fallback_model_id` e `fallback_effort` (`clear_fallback_model`/`clear_fallback_effort` limpam, recusados com `validacao` quando combinados com o próprio campo), `list_models` expõe `available_efforts` e `list_card_runs`/`get_card_chain` trazem o resumo compacto `fallback` sem logs do principal (`mcp-server/tests/contract/test_tools.py`, `mcp-server/tests/integration/test_flows.py`).

## 6. Cenários de Borda e Segurança
- **CB01 - `agentic-mcp` sem `AGENTIC_MCP_URL`/`AGENTIC_MCP_TOKEN`:** Sobe normalmente para não derrubar o cliente, devolvendo `nao_autenticado` em todas as tools com instrução de configuração.
- **CB02 - Validação de `Host` em deploys públicos:** `AGENTIC_MCP_ALLOWED_HOSTS` protege contra DNS rebinding quando configurado.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Modos HTTP `/mcp` e `stdio`, isolamento `read`/`write`/`runner`/cookie, 85 tools funcionais (incluindo catálogo de tags de agentes `list_agent_tags`, `create_agent_tag`, `update_agent_tag`, `delete_agent_tag`, filtros em `list_agents` e `tag_ids` em `create_agent`/`update_agent`, além de vínculos de repositório: criação multi-repositório, listar, adicionar/reativar, editar e desvincular com bloqueios), paginação, truncamento em 20k chars, `confirm=true`, criação por template com avisos e tradução de erros semânticos.
- **Referências no Código:** `mcp-server/agentic_mcp/server.py`, `mcp-server/agentic_mcp/http.py`, `mcp-server/agentic_mcp/cli.py`, `mcp-server/agentic_mcp/results.py`, `mcp-server/agentic_mcp/tools/` (`read.py`, `boards.py`, `discover.py`, `epics.py`, `kanban.py`, `notes.py`, `config.py`, `templates.py`), `backend/app/main.py`, `backend/app/services/project_repositories.py`, `backend/app/services/errors.py`, `mcp-server/tests/integration/test_flows.py`.
- **Specs e ADRs Associados:** `specs/010-agentic-dev-mcp-server/spec.md`, `specs/011-remote-mcp-endpoint/spec.md`, `specs/011-remote-mcp-endpoint/adr-0008-remote-mcp-endpoint.md`, `docs/adr/0e59abf6-D4-contrato-mcp-de-criacao-edicao-e-leitura.md`, `docs/adr/dbea89f9-D6-tool-mcp-set-column-handoff-com-aviso-ca.md`, `docs/adr/fefb9785-D1-criacao-atomica-do-card-epico-com-board.md`, `docs/adr/fefb9785-D2-unicidade-do-card-epico-por-epico-e-regr.md`, `docs/adr/fefb9785-D3-bloqueio-total-de-agentes-automatico-e-m.md`, `docs/adr/fefb9785-D5-conclusao-do-epico-na-entrada-do-card-ep.md`, `docs/adr/449a84ee-D7-novas-tools-mcp-list-repo-templates-e-cr.md`, `docs/adr/a3d8de89-D11-mcp-com-o-mesmo-fluxo-e-confirmacao-expl.md`.
