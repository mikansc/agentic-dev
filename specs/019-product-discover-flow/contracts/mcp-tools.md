# Contract: MCP tools de Discover

O arquivo novo é `mcp-server/agentic_mcp/tools/discover.py`, registrado em `server.py`. Todas as tools chamam a API REST por meio do `ApiClient`, e os erros seguem o formato `"<categoria>: <mensagem>"`.

| Tool | Parâmetros | Chama |
|---|---|---|
| `list_ideas` | `project_id`, `status?`, `limit?`, `offset?` | `GET /projects/{pid}/ideas` |
| `get_idea` | `idea_id` | `GET /ideas/{id}` |
| `create_idea` | `project_id`, `text` | `POST /projects/{pid}/ideas`; registra a ideia `awaiting`, sem acionar o agente |
| `update_idea_text` | `idea_id`, `text`, `expected_revision` | `PATCH /ideas/{id}`; só em `awaiting`; edita só o texto, o título não muda |
| `update_idea_title` | `idea_id`, `title`, `expected_title` | `PUT /ideas/{id}/title`; em `awaiting` e `refining`; `expected_title` é o `title` lido em `get_idea`; recusas `idea_not_refining`, `technical_conversation`, `idea_title_invalid` e `idea_title_changed` (com `current_title`); não aciona o agente |
| `add_idea_files` | `idea_id`, `files: [{name, content}]` | `POST /ideas/{id}/files`; devolve `{idea, rejected}` |
| `get_idea_file` | `idea_id`, `file_id` | `GET /ideas/{id}/files/{file_id}`; devolve o conteúdo inteiro |
| `delete_idea_file` | `idea_id`, `file_id` | `DELETE /ideas/{id}/files/{file_id}`; destrutiva |
| `add_idea_link` | `idea_id`, `url`, `title?`, `description?` | `POST /ideas/{id}/links` |
| `delete_idea_link` | `idea_id`, `link_id` | `DELETE /ideas/{id}/links/{link_id}`; destrutiva |
| `start_idea_refinement` | `idea_id`, `expected_revision`, `confirm: bool` | `POST /ideas/{id}/start` com `{expected_revision}`; exige `confirm=true` |
| `send_idea_message` | `idea_id`, `text` | `POST /ideas/{id}/messages` |
| `answer_idea_questions` | `idea_id`, `question_message_id`, `answers: [{index, selected[], other?}]` | `POST /ideas/{id}/answers` |
| `cancel_idea_turn` | `idea_id`, `turn_id` | `POST /ideas/{id}/turns/{tid}/cancel` |
| `close_idea` | `idea_id` | `POST /ideas/{id}/close` |
| `confirm_idea` | `idea_id`, `title`, `objective`, `prd` | `POST /ideas/{id}/confirm` |
| `discard_idea` | `idea_id`, `confirm: bool` | `POST /ideas/{id}/discard`; exige `confirm=true` |

- **Respostas assíncronas.** As tools que iniciam turno devolvem a ideia com `active_turn`. O cliente consulta `get_idea` até `active_turn` ficar nulo para ler a resposta do agente.
- **Ajuste nas instruções do servidor.** A instrução do servidor descreve o fluxo ideia → preparar → iniciar → conversar → PRD → épico.
- **Início com confirmação.** `start_idea_refinement` recusa `confirm` diferente de `true` sem chamar a API (`validacao`), no padrão de `discard_idea`; a descrição manda apresentar o resumo de `get_idea` e só confirmar após o ok explícito do usuário. `expected_revision` desatualizada volta como `conflito` `idea_changed`, e o assistente apresenta o resumo de novo.
- **Mesmas regras da web.** As tools de preparação repassam as rotas sem pré-validar: limites, validações por arquivo e link, recusas por estágio (`idea_already_started`, `idea_not_refining`) e `idea_changed` são os do backend.
- **Bloqueio no runner.** O runner bloqueia `mcp__agentic-dev__*idea*` nos turnos de discover.
- **Testes.** Os testes de contrato e de integração ficam em `mcp-server/tests/`.
