# Contrato: operações do servidor MCP (`agentic-mcp`)

**Transporte**: stdio | **SDK**: `mcp` (FastMCP) | **Nome do servidor**: `agentic-dev`

Convenções comuns (research R7, R9, R10):

- IDs são UUID em texto. Parâmetros opcionais omitidos não são enviados à API.
- Listas devolvem o **Resultado paginado** (`items, total, offset, limit, next_offset`); parâmetros
  `limit` (padrão 50, máx. 200) e `offset` (padrão 0).
- Textos longos são cortados em 20.000 caracteres, com `truncated: true`.
- Toda resposta passa pelo sanitizador de segredos (`runner_token`, `runner_token_prefix`, `token`, `token_hash`).
- Erros: `isError: true`, texto `"<categoria>: <mensagem>"` + JSON (ver [data-model.md](../data-model.md#erro-de-operação)).
- **RO** = `readOnlyHint: true`; **D** = `destructiveHint: true`. As operações sem RO são recusadas com token
  `read` (`sem_permissao`, `code=token_read_only`).

`instructions` do servidor (resumo): "O Agentic Dev organiza o trabalho em projetos. Cada entrega percorre as
fases do projeto (aprovar antes de avançar). Ao avançar da Lista de Tarefas, as tarefas viram cards no
Backlog do Kanban, e mover um card de coluna dispara os agentes daquela coluna no runner local. Comece por
`list_projects` para obter IDs."

---

## 1. Leitura (US1, FR-003)

| Operação | Parâmetros | API | Devolve |
|---|---|---|---|
| `get_current_user` RO | — | `GET /me` | `username, is_admin, permissions, auth_method, token_scope` |
| `list_projects` RO | `limit?, offset?` | `GET /projects` | página de projetos (`id, name, description, repo_url, default_branch, runner_online`) |
| `get_project` RO | `project_id` | `GET /projects/{id}` | projeto |
| `list_deliveries` RO | `project_id, archived?=false, limit?, offset?` | `GET /projects/{id}/deliveries[/archived]` | página de entregas (`id, title, phase, phase_name, …`) |
| `get_delivery` RO | `project_id, delivery_id` | `GET /projects/{p}/deliveries/{d}` | entrega com fases (conteúdo, status) e cards |
| `get_delivery_report` RO | `project_id, delivery_id` | `GET …/report` | relatório da entrega (snapshot quando arquivada) |
| `list_phase_runs` RO | `project_id, delivery_id, phase, limit?, offset?` | `GET …/stages/{phase}/runs` | página de execuções do pipeline da fase |
| `get_kanban_board` RO | `project_id, delivery_id?, column?, limit?, offset?` | `GET /projects/{id}/board[?delivery_id=]` | página de cards ativos, ordenados por coluna e posição; `column` filtra no MCP |
| `list_delivery_cards` RO | `delivery_id, include_archived?=true, limit?, offset?` | `GET /deliveries/{id}/cards` | página de cards da entrega |
| `get_card` RO | `card_id` | `GET /cards/{id}` | card |
| `list_card_runs` RO | `card_id, limit?, offset?` | `GET /cards/{id}/runs` | página de execuções: `agent, status, response, warnings, job_id, step_index, created_at`, em ordem cronológica (o MCP inverte a ordem "job mais recente primeiro" da API, conforme US1-3) |
| `get_card_logs` RO | `card_id, job_id?, limit?=200 (máx. 2000), offset?` | `GET /cards/{id}/logs?limit=2000[&job_id=]` | página de linhas `{job_id, column, seq, stream, chunk, created_at}`; com 2000 linhas, `older_available: true` |
| `list_agents` RO | `project_id, limit?, offset?` | `GET /projects/{id}/agents` | página do catálogo de agentes |
| `get_agent` RO | `project_id, agent_id` | `GET /projects/{p}/agents/{a}` | agente com `prompt` e onde é usado |
| `get_pipeline` RO | `project_id` | `GET /projects/{id}/pipeline` | pipelines de fases e colunas + `auto_advance` por coluna |
| `get_phases` RO | `project_id` | `GET /projects/{id}/phases` | `version, editable, active_deliveries, phases[]` |
| `get_global_settings` RO | — | `GET /settings` | `instance_name, new_project_auto_advance` |

## 2. Condução da entrega (US2, FR-004)

| Operação | Parâmetros | API | Observações |
|---|---|---|---|
| `create_delivery` | `project_id, title (1–300), objective?` | `POST /projects/{id}/deliveries` | Nasce na primeira fase do projeto. |
| `update_phase_content` | `project_id, delivery_id, phase, content` | `PUT …/stages/{phase}` | `phase` = chave da fase (ver `get_phases`). Na Lista de Tarefas, o conteúdo é a lista de tarefas que vira cards ao avançar. |
| `approve_phase` | `project_id, delivery_id, phase` | `POST …/stages/{phase}/approve` | |
| `advance_delivery` | `project_id, delivery_id` | `POST …/advance` | Exige a fase atual aprovada. Ao sair da Lista de Tarefas, cria um card no Backlog para cada tarefa. |
| `run_phase_pipeline` | `project_id, delivery_id, phase` | `POST …/stages/{phase}/run` | Dispara os agentes da fase no runner (`conflito/runner_offline` sem runner). |
| `archive_delivery` **D** | `project_id, delivery_id, reason, confirm: bool = false` | `POST …/archive` | **Permanente**: não existe desarquivar (research R8). Sem `confirm=true`, o MCP recusa com `validacao` ("arquivar é permanente; confirme com confirm=true após verificar com o usuário") e não chama a API. |
| `create_card` | `delivery_id, title (1–300), description?` | `POST /deliveries/{id}/cards` | Card avulso no Backlog. |

Não existem `delete_delivery` nem `unarchive_delivery` (FR-010, research R8).

## 3. Kanban (US3, FR-005)

| Operação | Parâmetros | API | Observações |
|---|---|---|---|
| `move_card` | `card_id, column (backlog\|todo\|doing\|review\|staging\|production), position?, force?=false` | `POST /cards/{id}/move` | Dispara os agentes da coluna. `conflito/job_running` quando há execução em andamento; repetir com `force=true` interrompe essa execução. |
| `retry_card` | `card_id` | `POST /cards/{id}/retry` | |
| `cancel_card` | `card_id` | `POST /cards/{id}/cancel` | |
| `archive_card` | `card_id` | `POST /cards/{id}/archive` | Só para cards em Production. |

## 4. Configuração (US4, FR-006)

| Operação | Parâmetros | API | Observações |
|---|---|---|---|
| `create_project` | `name, repo_url (GitHub), description?, default_branch?="main"` | `POST /projects` | O `runner_token` da resposta é removido. A mensagem orienta a gerar o token na aba Runner da interface. |
| `update_project` | `project_id, name?, description?, repo_url?, default_branch?` | `PATCH /projects/{id}` | |
| `create_agent` | `project_id, name, prompt, description?, model?, skills?, command?, can_write?=false` | `POST /projects/{id}/agents` | |
| `update_agent` | `project_id, agent_id, <mesmos campos, opcionais>` | `PATCH /projects/{p}/agents/{a}` | |
| `delete_agent` **D** | `project_id, agent_id, confirm: bool = false` | `DELETE /projects/{p}/agents/{a}` | Sem `confirm=true`, o MCP recusa com `validacao` ("confirme com confirm=true após verificar com o usuário") e não chama a API. Se o agente está em uso: `conflito`, com a lista de `usages`. |
| `set_pipeline` | `project_id, phases?: {phase_key: [ {agent_id, chain_previous?} ]}, columns?: {column: {steps: [...], auto_advance?}}` | `PUT /projects/{id}/pipeline` | Substitui só as fases e colunas enviadas. |
| `set_column_auto_advance` | `project_id, column, auto_advance: bool` | `PUT /projects/{id}/columns/{c}/auto-advance` | |
| `update_phases` | `project_id, version, phases: [ {key?, name (1–60)} ]` | `PUT /projects/{id}/phases` | Lista completa e ordenada. `version` vem de `get_phases`. Erros: `conflito/phases_locked` (há entregas ativas) e `conflito/phases_changed` (versão desatualizada; ler de novo). |

---

## Testes de contrato (`mcp-server/tests/contract/test_tools.py`)

1. `list_tools` devolve exatamente as 36 operações acima, com as anotações RO/D indicadas.
2. Toda operação tem `description` não vazia em português, e todo parâmetro tem `description`.
3. Nenhuma operação se chama `delete_delivery`, `unarchive_delivery`, `rotate_runner_token` nem
   `delete_project` (escopo fora da v1).
4. Cada linha das tabelas: a chamada gera o método, o caminho e o corpo HTTP esperados (`httpx.MockTransport`).
5. Mapeamento de erros: 401/403/404/409/422/5xx/timeout → categoria correspondente.
6. Sanitizador: a resposta de `create_project` não contém `runner_token`.
