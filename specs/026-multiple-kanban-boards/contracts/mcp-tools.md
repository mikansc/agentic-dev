# Contract: MCP tools

O servidor MCP é um cliente da API REST. A resolução de prefixo e de chave acontece nos helpers `resolve_board` e `resolve_card` (research R11). Os erros seguem o formato `<categoria>: <mensagem>`.

## Parâmetros compartilhados (`tools/_common.py`)

```python
BoardRef = Annotated[str | None, Field(description=
    "Quadro: ID (UUID) ou prefixo (ex.: SPEC). Omitido = quadro padrão. Use list_boards para descobrir.")]
CardRef = Annotated[str, Field(description=
    "Card: ID (UUID) ou chave legível (ex.: SPEC-7). Com a chave, informe também project_id.")]
ColumnParam = Annotated[str, Field(description=
    "Chave da coluna no quadro do card (ex.: backlog, doing, c_1a2b3c4d). Veja as colunas em list_boards/get_kanban_board.")]
```

O `Literal` de 6 colunas deixa de existir. A validação passa a ser do servidor.

## Tool nova

### `list_boards(project_id)` — READ_ONLY

```jsonc
{
  // Um objeto, não uma lista: o MCP quebraria uma lista em um bloco de conteúdo por item.
  "boards": [
    { "id": "uuid", "prefix": "AD", "name": "Kanban - agentic-dev", "description": null, "is_default": true,
      "columns": [{ "key": "backlog", "name": "Backlog", "role": "initial" }, …] }
  ]
}
```

`resolve_board`/`resolve_card` tratam como prefixo só o que casa com `^[A-Za-z]{2,10}$` e como chave só
`^[A-Za-z]{2,10}-[0-9]+$`; qualquer outro valor é usado como ID.

## Tools alteradas

| Tool | Mudança |
|---|---|
| `get_kanban_board` | `board_id: BoardRef` opcional; filtra `column` por chave; a ordenação usa a posição da coluna no quadro (não mais `COLUMN_ORDER` fixo) |
| `create_card` | `board_id: BoardRef` opcional. Com `delivery_id` num quadro não padrão → `validacao: cards vinculados a entregas só existem no quadro padrão` |
| `set_column_auto_advance` | `board_id: BoardRef` opcional; `column: str` |
| `set_pipeline` | `columns` passa a usar o quadro de `board_id: BoardRef` (opcional, padrão); `phases`/`discover` não mudam |
| `get_pipeline` | `columns` vem do quadro padrão, ou do `board_id` quando informado |
| `move_card` | `card_id: CardRef`, `project_id` opcional; `column: str` |
| `get_card`, `update_card`, `delete_card`, `retry_card`, `cancel_card`, `archive_card`, `get_card_logs`, `list_card_runs`, `get_card_chain`, `restart_card_agent`, `stop_card_agent` | `card_id: CardRef`, `project_id` opcional (obrigatório com chave → `validacao: informe project_id para usar a chave do card`) |
| `advance_delivery` | ao entrar em Execução, a resposta inclui `execution_board {id, prefix, name}`, sem confirmação extra |
| todas as respostas com cards | incluem `key`, `number` e `board_id` |

## Fora do escopo

Não há tools para criar, editar ou excluir quadros e colunas (FR-042).

## Instruções do servidor

O texto de instruções do MCP deve mencionar que um projeto pode ter vários quadros, que `list_boards` lista os quadros, que o padrão é usado quando `board_id` é omitido e que os cards podem ser referenciados pela chave legível.
