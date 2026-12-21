# UC037 - Integrar Assistentes Externos via Servidor MCP Local ou Remoto

## 1. Visão Geral
- **ID:** UC037
- **Domínio:** Servidor MCP
- **Objetivo:** Permitir que assistentes de IA compatíveis com o Model Context Protocol (Claude Code, Claude Desktop, Cursor, VS Code e agentes customizados) consultem e conduzam projetos, Discover, épicos, quadros, cards e pipelines do Agentic Dev em nome de um usuário autenticado por Personal Access Token (`agd_pat_...`), via endpoint HTTP remoto (`/mcp`) ou transporte local (`stdio`).
- **Superfícies de Acesso:** Endpoint HTTP Remoto (`POST /mcp` e `POST /mcp/`), CLI Local (`agentic-mcp` via `stdio`), API REST subjacente (`/api/v1/*` chamada em processo no modo HTTP ou via HTTPS no modo `stdio`).

## 2. Atores e Permissões
- **Ator Principal:** Assistente de IA externo operando via cliente MCP (em nome de um usuário dono do token).
- **Atores Secundários:** Servidor `McpHttpApp` (ou processo `agentic-mcp`), `AuthMiddleware` / API `/api/v1`.
- **Pré-condições de Permissão:**
  - Exige exclusivamente Personal Access Token de escopo `read` (somente consultas) ou `write` (consultas e mutações permitidas ao dono).
  - Sessões web por cookie (login GitHub) e tokens de escopo `runner` são recusados em `/mcp` (`401` `WWW-Authenticate: Bearer` / `403`).
  - As permissões administrativas do dono (ex.: `settings.manage`) são respeitadas integralmente; operações fora da v1 (excluir épico/projeto, gerenciar usuários, gerar/revogar tokens, operar clones/runners) não estão expostas no MCP.

## 3. Pré-condições
- Usuário emitiu um Personal Access Token válido (`read` ou `write`) em `/settings/tokens` (UC005).
- Para modo remoto (`/mcp`): `AGENTIC_MCP_HTTP_ENABLED=true` (padrão) e cabeçalho `Host` compatível com `AGENTIC_MCP_ALLOWED_HOSTS` (se configurado).
- Para modo local (`stdio`): variáveis `AGENTIC_MCP_URL` e `AGENTIC_MCP_TOKEN` configuradas no ambiente do processo `agentic-mcp`.

## 4. Pós-condições
- **Em caso de sucesso:**
  - Operação executada entre as **72 tools** disponíveis (Leitura, Quadros, Discover, Épicos, Kanban, Notas, Configuração e Templates), com listas paginadas (`items`, `total`, `offset`, `limit`, `next_offset`), textos longos truncados com segurança em `20.000` caracteres (`truncated: true`, `truncated_note`) e sanitização garantindo ausência de campos de token/hash.
- **Em caso de falha:**
  - Erros HTTP são traduzidos para `ToolError` semântico no formato `<categoria>: <mensagem>` (`nao_encontrado`, `validacao`, `conflito`, `sem_permissao`, `nao_autenticado`, `indisponivel`).

## 5. Fluxo Principal
1. **Conexão Remota (`POST /mcp`):** O cliente MCP envia chamadas `POST` stateless com `Authorization: Bearer agd_pat_...` para `https://<instância>/mcp`.
2. O `AuthMiddleware` valida o token Bearer (recusando cookies de sessão com `401`), o `McpHttpApp` verifica proteção opcional de `Host` (`transport_security`), vincula o token ao `ContextVar` (`current_token`) e executa a tool via `httpx.ASGITransport` em processo contra `/api/v1`.
3. **Execução das 72 Tools:** O assistente descobre o ambiente (`get_current_user`, `list_projects`, `get_project`, `list_project_repositories`, `list_boards`, `get_kanban_board`, `list_epics`, `list_models`, `list_repo_templates`, etc.) — podendo referenciar quadros por UUID ou prefixo (`SPEC`) e cards por UUID ou chave legível (`SPEC-7` + `project_id`).
4. O assistente conduz fluxos de produto (`create_idea`, `send_idea_message`, `answer_idea_questions`, `close_idea`, `confirm_idea` com `board_id` opcional), épicos (`create_epic` com `board_id` opcional criando o card controlador `type = "epic"` no Backlog, `start_technical_refinement`, `close_technical_refinement`, `submit_technical_review`, `approve_epic`, `generate_epic_cards_for_changes`), Kanban (`create_card` com `type` e `board_id`, `update_card`, `move_card`, `archive_card`, `run_card`, `run_card_agent`, `restart_card_agent`, `stop_card_agent`, `update_card_handoff`) ou configuração (`create_project` com `repositories` — ao menos um item com `repo_url`, `alias`, `default_branch`, `worktree_setup_command` e `adr_dir` —, `update_project` somente com `name`/`description`, `add_project_repository`, `update_project_repository`, `unlink_project_repository`, `create_agent` com `is_global` opcional padrão `false`, `update_agent` com promoção unilateral `is_global=true`, `set_pipeline`, `set_column_handoff`). As tools de agentes (`list_agents`, `get_agent`, `create_agent`, `update_agent`, `delete_agent`) continuam exigindo `project_id` na chamada e expõem agentes globais (`is_global=true`, `project_id` nulo) e `usages` entre projetos. No fluxo de templates, `list_repo_templates` expõe nome, descrição, `is_builtin`, `parameters`, `project_defaults` e os caminhos de `files` (sem o conteúdo) e `create_project_from_template` cria repositório privado + projeto novo (devolvendo `project`, `repository`, `warnings` e `runner_setup`) ou vincula o novo repositório a um projeto existente quando `project_id` é informado (com `alias` opcional, devolvendo `repository`, `github` e `warnings`) a partir de `template` (nome ou UUID; omitido usa `"em branco"`), `owner`, `repo_name`, `project_name`, `description`, `gitignore_template`, `license_template` e `parameters`.
5. Para operações destrutivas (`archive_epic`, `delete_agent`, `delete_card`, `discard_idea`), a tool exige parâmetro explícito `confirm=true` antes de efetuar a chamada de escrita.
6. O wrapper `@tool` + `results.py` pagina listas (50 padrão, máximo 200; logs 200 padrão, máximo 2000), trunca textos extensos (`chunk`, `content`, `response`, `prd`, `technical_summary`, `adr`) em 20.000 caracteres e remove quaisquer chaves secretas antes de devolver ao assistente.

## 6. Fluxos Alternativos
- **FA01 - Transporte Local por `stdio` (`agentic-mcp`):**
  1. Clientes que aceitam apenas executáveis locais (ex.: Claude Desktop) iniciam `agentic-mcp` com `AGENTIC_MCP_URL` e `AGENTIC_MCP_TOKEN` (`AGENTIC_MCP_TIMEOUT` padrão 15s), realizando chamadas HTTP de saída para `/api/v1`.
  2. Se `AGENTIC_MCP_URL` ou `AGENTIC_MCP_TOKEN` não estiverem definidos, o servidor inicia normalmente e devolve `nao_autenticado` em todas as tools orientando como configurar.
- **FA02 - Leitura de execuções com veredito (`list_card_runs` / `get_card_chain`):**
  1. As execuções devolvidas por `list_card_runs` e por `get_card_chain` (cada passo em `latest_run`) trazem `outcome` (`success`, `error` ou `null`) e `outcome_reason` (motivo do veredito de erro ou `null`); execuções puladas e as anteriores à migração `0039` têm `outcome = null`.
- **FA03 - Endpoint HTTP desativado:**
  1. Quando `AGENTIC_MCP_HTTP_ENABLED=false`, `AuthMiddleware` responde `404` em `/mcp`.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `401` (`WWW-Authenticate: Bearer`) | Ausência de token Bearer ou tentativa de usar cookie de sessão em `/mcp` | Recusa na borda HTTP sem iniciar sessão MCP. |
| `sem_permissao` (`token_read_only` / `403`) | Token `read` tentando operação de escrita, ou token `runner` | Recusa operação informando falta de permissão. |
| `nao_encontrado` (`404`) | Projeto, quadro, épico, card ou agente inexistente | Retorna erro claro sem inventar IDs. |
| `conflito` (`409`) | Conflito de revisão técnica, `columns_changed`, `job_running`, `epic_card_already_exists`, `epic_card_agent_forbidden`, `epic_completion_blocked`, `epic_state`, exclusão de agente em uso (inclusive em outros projetos, no caso de agente global, retornando `usages`), runner offline, etc. | Orienta o assistente a reler o recurso e respeitar invariantes do épico/card/agente antes de repetir. |
| `conflito` (`409`) — repositórios | `duplicate_repository` (slug já ativo), `duplicate_alias` (rótulo ativo repetido, sem diferenciar maiúsculas), `last_repository` (desvincular o último vínculo ativo), `repository_unlink_blocked` (com `blockers.cards` e `blockers.epics`) e `repository_unlinked` (editar/desvincular vínculo já desvinculado) | Mantém o vínculo intacto; em `repository_unlink_blocked`, orienta a arquivar/concluir os cards e épicos listados; em `repository_unlinked`, orienta a reativar incluindo o mesmo repositório com `add_project_repository`. |
| `sem_permissao` (`403`) — repositórios | `repo_access_denied` ao criar projeto/incluir repositório ou despachar agentes sem acesso a algum vínculo no GitHub App; `github_app_permission_missing` em criação por template | Devolve `repositories` (`repo_url`, `label`) no caso de acesso negado; orienta pedir acesso ao repositório no GitHub ou revisar permissões do App com `install_url`. |
| `conflito` (`409`) — templates | `repo_already_exists` (com `existing_repo` quando visível), `github_pat_required` para dono pessoal sem PAT ou `github_authorization_required` para organização sem autorização | Orienta a escolher outro nome, vincular o repositório existente via `create_project` ou configurar o PAT/reautorizar na interface. |
| `sem_permissao` (`403`) — templates | `github_app_permission_missing` ao criar em organização ou gravar arquivos do template | Informa que a instalação do App precisa das permissões de Administração e Conteúdo, com `install_url`. |
| `validacao` (`422`) | Parâmetro inválido (ex.: `type` desconhecido, falta de `confirm=true`, tentativa de rebaixar agente global via `update_agent` com `is_global=false`) | Retorna detalhe de validação em português. |
| `indisponivel` (`5xx` / rede) | Backend inacessível (modo stdio) ou falha no GitHub | Informa indisponibilidade temporária. |

## 8. Regras de Negócio
- **RN01:** Todas as 72 operações do servidor MCP reutilizam exatamente as mesmas regras de negócio da API REST `/api/v1`, sem acesso direto ao banco de dados.
- **RN02:** O transporte HTTP `/mcp` aceita exclusivamente requisições `POST` stateless com resposta JSON (`GET /mcp` não abre stream SSE permanente).
- **RN03:** Listagens são paginadas e campos textuais longos são limitados a `20.000` caracteres por resposta para preservar o contexto do assistente.
- **RN04:** Operações irreversíveis expostas no MCP (`archive_epic`, `delete_agent`, `delete_card`, `discard_idea`) exigem `confirm=true`.
- **RN05:** Agentes globais no MCP mantêm `project_id` obrigatório nas 5 tools de agentes (`list_agents`, `get_agent`, `create_agent`, `update_agent`, `delete_agent`) e preservam retrocompatibilidade: `create_agent` assume `is_global=false` quando omitido e `update_agent` omite `is_global` do `PATCH` quando não informado, permitindo apenas promoção unilateral (`false -> true`).
- **RN06:** As tools de templates delegam a `GET /api/v1/repo-templates`, `POST /api/v1/projects/from-template` e `POST /api/v1/projects/{project_id}/repositories/from-template`; `list_repo_templates` retorna apenas metadados e os caminhos dos arquivos (nunca o conteúdo) e `create_project_from_template` mantém o PAT pessoal do GitHub fora do contrato MCP, sem expor o segredo e sem oferecer CRUD de templates ou gestão de PAT (D7).
- **RN07:** `create_project_from_template` aceita o template por nome ou UUID (`template_id`), nunca ambos; omitido, usa o template embutido `"em branco"`. Sem `project_id`, o resultado inclui `runner_setup` com instruções para gerar o token de runner na interface; com `project_id`, `project_name` não pode ser informado e `alias` identifica opcionalmente o novo vínculo no projeto existente.
- **RN08:** As tools de vínculos de repositório delegam a `GET/POST /api/v1/projects/{id}/repositories` e `PATCH/DELETE /api/v1/projects/{id}/repositories/{repository_id}`: `create_project` exige ao menos um repositório e valida acesso via GitHub App por vínculo; `update_project` não altera repositórios; `add_project_repository` reativa o mesmo slug quando desvinculado; `update_project_repository` aceita apenas `alias`, `default_branch`, `worktree_setup_command` e `adr_dir` (string vazia limpa campos opcionais; URL é imutável); `unlink_project_repository` faz desvínculo lógico sem confirmação, pois é reversível reativando o mesmo slug.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `POST /mcp`, comando `agentic-mcp`, 72 tools em `read.py` (18), `boards.py` (2), `discover.py` (9), `epics.py` (10), `kanban.py` (14), `config.py` (11), `notes.py` (6), `templates.py` (2).
- **Modelos / Tabelas Principais:** `personal_access_tokens`, `repo_templates`, `user_github_pats` (nunca exposta ao MCP) e todas as entidades de projeto/épico/Kanban/Discover operadas via `/api/v1`.
- **Arquivos de Referência no Código:** `mcp-server/agentic_mcp/server.py`, `mcp-server/agentic_mcp/http.py`, `mcp-server/agentic_mcp/cli.py`, `mcp-server/agentic_mcp/client.py`, `mcp-server/agentic_mcp/results.py`, `mcp-server/agentic_mcp/tools/_common.py`, `mcp-server/agentic_mcp/tools/read.py`, `mcp-server/agentic_mcp/tools/boards.py`, `mcp-server/agentic_mcp/tools/discover.py`, `mcp-server/agentic_mcp/tools/epics.py`, `mcp-server/agentic_mcp/tools/kanban.py`, `mcp-server/agentic_mcp/tools/config.py`, `mcp-server/agentic_mcp/tools/notes.py`, `mcp-server/agentic_mcp/tools/templates.py`, `backend/app/main.py`, `backend/app/services/project_repositories.py`, `backend/app/services/errors.py`.
- **Specs e ADRs Relacionados:** `specs/010-agentic-dev-mcp-server/spec.md`, `specs/010-agentic-dev-mcp-server/adr-0007-personal-access-tokens.md`, `specs/011-remote-mcp-endpoint/spec.md`, `specs/011-remote-mcp-endpoint/adr-0008-remote-mcp-endpoint.md`, `docs/adr/0e59abf6-D4-contrato-mcp-de-criacao-edicao-e-leitura.md`, `docs/adr/dbea89f9-D6-tool-mcp-set-column-handoff-com-aviso-ca.md`, `docs/adr/fefb9785-D1-criacao-atomica-do-card-epico-com-board.md`, `docs/adr/fefb9785-D2-unicidade-do-card-epico-por-epico-e-regr.md`, `docs/adr/fefb9785-D3-bloqueio-total-de-agentes-automatico-e-m.md`, `docs/adr/fefb9785-D5-conclusao-do-epico-na-entrada-do-card-ep.md`, `docs/adr/49b8092f-D8-exposicao-opcional-e-retrocompativel-de.md`, `docs/adr/449a84ee-D7-novas-tools-mcp-list-repo-templates-e-cr.md`.
