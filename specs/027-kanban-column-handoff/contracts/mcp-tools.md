# Contract: MCP tools

As tools ficam em `mcp-server/agentic_mcp/tools/kanban.py`. Elas aceitam a chave legível do card (`SPEC-7`) com `project_id`, como as outras tools de card (`resolve_card`). Os erros seguem o formato `"<categoria>: <mensagem>"`.

## `get_card_handoff`

| Parâmetro | Tipo | Notas |
|---|---|---|
| `card_id` | str | UUID ou chave legível |
| `project_id` | str? | obrigatório com chave legível |
| `column_key` | str? | sem ele, devolve a mais recente de cada coluna |
| `version` | int? | exige `column_key` |

Retorno:

- sem `column_key`: a forma de `GET /cards/{id}/handoffs`;
- com `column_key`: um `CardHandoffRead`.

A versão ausente retorna `nao_encontrado`.

Descrição da tool: "Lê o handoff (resumo, decisões, pendências e riscos) que as colunas deixaram para um card."

## `update_card_handoff`

| Parâmetro | Tipo | Notas |
|---|---|---|
| `card_id` | str | |
| `project_id` | str? | |
| `column_key` | str | coluna produtora do quadro do card |
| `summary` | str | não vazio |
| `decisions`, `pending`, `risks` | list[str] | obrigatórios; podem ser vazios |

Grava uma nova versão humana (`POST /cards/{id}/handoffs`). Os erros são mapeados assim:

- card em execução → `conflito`;
- coluna inválida ou conteúdo inválido → `validacao`.

Descrição da tool: "Grava uma nova versão do handoff de uma coluna do card (o card não pode estar em execução). A próxima coluna que consome handoff recebe a versão mais recente."

As instruções do servidor MCP (`server.py`) ganham uma frase: "Colunas podem produzir e consumir handoff; veja `get_card_handoff`."
