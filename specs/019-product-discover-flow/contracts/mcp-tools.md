# Contract: MCP tools de Discover

O arquivo novo é `mcp-server/agentic_mcp/tools/discover.py`, registrado em `server.py`. Todas as tools chamam a API REST por meio do `ApiClient`, e os erros seguem o formato `"<categoria>: <mensagem>"`.

| Tool | Parâmetros | Chama |
|---|---|---|
| `list_ideas` | `project_id`, `status?`, `limit?`, `offset?` | `GET /projects/{pid}/ideas` |
| `get_idea` | `idea_id` | `GET /ideas/{id}` |
| `create_idea` | `project_id`, `text` | `POST /projects/{pid}/ideas` |
| `send_idea_message` | `idea_id`, `text` | `POST /ideas/{id}/messages` |
| `answer_idea_questions` | `idea_id`, `question_message_id`, `answers: [{index, selected[], other?}]` | `POST /ideas/{id}/answers` |
| `cancel_idea_turn` | `idea_id`, `turn_id` | `POST /ideas/{id}/turns/{tid}/cancel` |
| `close_idea` | `idea_id` | `POST /ideas/{id}/close` |
| `confirm_idea` | `idea_id`, `title`, `objective`, `prd` | `POST /ideas/{id}/confirm` |
| `discard_idea` | `idea_id`, `confirm: bool` | `POST /ideas/{id}/discard`; exige `confirm=true` |

- **Respostas assíncronas.** As tools que iniciam turno devolvem a ideia com `active_turn`. O cliente consulta `get_idea` até `active_turn` ficar nulo para ler a resposta do agente.
- **Ajuste nas instruções do servidor.** A instrução do servidor ganha uma frase sobre o fluxo ideia → PRD → Entrega.
- **Bloqueio no runner.** O runner bloqueia `mcp__agentic-dev__*idea*` nos turnos de discover.
- **Testes.** Os testes de contrato e de integração ficam em `mcp-server/tests/`.
