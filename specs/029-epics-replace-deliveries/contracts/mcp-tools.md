# Contract: Tools MCP

## Removidas

`create_delivery`, `get_delivery`, `list_deliveries`, `archive_delivery`, `get_delivery_report`, `list_delivery_cards`, `advance_delivery`, `approve_phase`, `get_phases`, `update_phases`, `update_phase_content`, `run_phase_pipeline`, `list_phase_runs`.

## Novas

| Tool | Parâmetros | Observação |
|---|---|---|
| `list_epics` | `project_id, archived?, limit, offset` | paginada |
| `get_epic` | `project_id, epic_id` | inclui decisões atuais e rodada aberta |
| `create_epic` | `project_id, title, objective, prd` | |
| `archive_epic` | `project_id, epic_id, reason?, confirm` | irreversível como hoje: `confirm=true` |
| `get_epic_report` | `project_id, epic_id` | |
| `list_epic_cards` | `project_id, epic_id, limit, offset` | com refs e PR |
| `start_technical_refinement` | `project_id, epic_id` | devolve `conversation_id` |
| `send_technical_message` | `project_id, epic_id, text` | usa a conversa técnica |
| `answer_technical_questions` | `project_id, epic_id, answers` | formato de `answer_idea_questions` |
| `close_technical_refinement` | `project_id, epic_id` | consultar `get_epic` até `open_round` fechar |
| `submit_technical_review` | `project_id, epic_id, revision, items: [{key, comment?}]` | ≥ 1 item |
| `approve_epic` | `project_id, epic_id, revision, board_id?` | `board_id` aceita UUID ou prefixo; padrão = quadro padrão |
| `retry_epic_preparation` | `project_id, epic_id` | |
| `generate_epic_cards_for_changes` | `project_id, epic_id` | |

## Alteradas

- `create_card`: `delivery_id` → `epic_id`, em qualquer quadro.
- `get_card`, `get_kanban_board`: cards trazem `epic_id`, `requirement_refs`, `decision_keys`, `pr_url`; `get_kanban_board` aceita `epic_id`.
- `confirm_idea`: devolve `epic_id`.
- `get_pipeline` / `set_pipeline`: escopos `discover`, `technical`, `card_generation`.
- Instruções do servidor MCP: descrevem o fluxo ideia → PRD → épico → refinamento técnico → aprovação → cards.
