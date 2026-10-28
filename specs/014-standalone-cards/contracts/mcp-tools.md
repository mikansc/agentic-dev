# Contract: MCP tools (cards)

Servidor `mcp-server/agentic_mcp`. As tools abaixo são `annotations=WRITE`, exceto `get_kanban_board` (READ) e `delete_card` (DESTRUCTIVE, como `delete_agent`). Erros no formato atual `"<categoria>: <mensagem>"`.

| Tool | Parâmetros | Chamada HTTP | Notas |
|---|---|---|---|
| `create_card` (**alterada**, movida para `tools/kanban.py`) | `project_id` (obrig.), `title` (obrig.), `description?`, `delivery_id?` | `POST /projects/{project_id}/cards` `{title, description, delivery_id}` | sem `delivery_id` → card avulso. Antes: só `delivery_id` |
| `update_card` (**nova**) | `card_id`, `title?`, `description?`, `delivery_id?`, `unlink: bool = false` | `PATCH /cards/{card_id}` com só os campos informados; `unlink=true` → `{"delivery_id": null}` | `unlink=true` + `delivery_id` → `validacao`; nada informado → `validacao` (sem chamada HTTP) |
| `delete_card` (**nova**) | `card_id`, `confirm: bool = false` | `DELETE /cards/{card_id}` | sem `confirm=true` → `validacao` "excluir é definitivo; confirme com confirm=true após verificar com o usuário" (sem chamada HTTP) |
| `get_kanban_board` (**alterada**) | `project_id`, `delivery_id?`, `column?`, `standalone: bool = false`, `include_archived: bool = false`, paginação | `GET /projects/{project_id}/board?delivery_id&standalone&include_archived` | |

Descrições (pt-BR) devem dizer:
- `create_card`: "Cria um card no Backlog do Kanban do projeto. Informe delivery_id para vinculá-lo a uma entrega ativa; sem ele, o card é avulso. Para gerar cards a partir da Lista de Tarefas, use update_phase_content + approve_phase + advance_delivery."
- `update_card`: só cards no Backlog, sem execução em andamento ou em fila; caso contrário `conflito/card_not_editable`.
- `delete_card`: definitivo (card, execuções e logs); mesmas condições do `update_card`; confirmar com o usuário.

Instruções do servidor (`instructions`): acrescentar que cards também podem ser criados avulsos com `create_card`, sem Entrega.

Testes:
- `tests/contract/test_tools.py`: tabela de rota/corpo por tool atualizada (`create_card` agora `/projects/p1/cards` com `['delivery_id', 'description', 'title']`; `update_card`; `delete_card` com `confirm=true`); recusas sem chamada HTTP (`delete_card` sem confirm; `update_card` vazio; `unlink` + `delivery_id`).
- `tests/integration/test_flows.py`: o fluxo "Avulso" existente passa a usar `project_id`; novo fluxo cria avulso → atualiza → vincula → desvincula → exclui.
