# Contract: REST API — quadros, colunas e cards

Base: `/api/v1`. Autenticação igual à atual, sem permissão nova (R21). Os erros seguem o formato atual de `errors.py`, com os códigos de [data-model.md](../data-model.md#mapa-de-validação--erro).

## Quadros

### `GET /projects/{project_id}/boards` → `BoardRead[]`

Ordem: o padrão primeiro, depois por `created_at`.

```jsonc
// BoardRead
{
  "id": "uuid",
  "prefix": "SPEC",
  "name": "Speckit",
  "description": "Fluxo executado por speckit" | null,
  "is_default": false,
  "active_cards": 3,          // para a UI explicar o bloqueio de exclusão
  "created_at": "…"
}
```

### `GET /projects/{project_id}/boards/by-prefix/{prefix}` → `BoardRead`

Compara o prefixo após `upper()`. Responde 404 `board_not_found` se não existir.

### `POST /projects/{project_id}/boards` → 201 `BoardRead`

```json
{ "name": "Speckit", "prefix": "spec", "description": null }
```

Cria o quadro com as 6 colunas padrão, sem agentes, com o auto-avanço do mapa global (R17). Emite `BOARDS_UPDATED`.

### `PATCH /boards/{board_id}` → `BoardRead`

```json
{ "name": "…", "description": "…", "is_default": true }
```

Todos os campos são opcionais. O prefixo não é aceito (`extra="forbid"`). `is_default: false` é rejeitado com 422, porque o padrão só muda quando outro quadro é marcado. Emite `BOARDS_UPDATED`.

### `DELETE /boards/{board_id}` → 204

Responde 409 `board_is_default` ou `board_has_cards` (com `active_cards`). Apaga as colunas, os passos, os cards arquivados e os logs em cascata. Emite `BOARDS_UPDATED`.

## Colunas

### `GET /boards/{board_id}/columns` → `BoardColumnsRead`

```jsonc
{
  "columns_version": 4,
  "columns": [
    { "key": "backlog", "name": "Backlog", "description": null, "role": "initial", "auto_advance": false, "active_cards": 2 },
    { "key": "c_1a2b3c4d", "name": "Spec review", "description": "…", "role": "free", "auto_advance": true, "active_cards": 0 },
    { "key": "production", "name": "Production", "description": null, "role": "final", "auto_advance": false, "active_cards": 0 }
  ]
}
```

### `PUT /boards/{board_id}/columns` → `BoardColumnsRead`

```jsonc
{
  "expected_version": 4,
  "columns": [
    { "key": "backlog", "name": "Backlog", "description": null, "auto_advance": false },
    { "key": null, "name": "Nova", "description": null, "auto_advance": false },   // key null = nova (c_<hex>)
    { "key": "production", "name": "Prod", "description": null, "auto_advance": false }
  ]
}
```

A lista substitui todas as colunas ativas, em ordem. Uma chave ausente da lista equivale a remover a coluna. O servidor valida:

- `initial` em primeiro e `final` por último, as duas presentes;
- entre 2 e 12 colunas;
- nomes únicos;
- coluna removida sem cards ativos.

Se tudo passar, incrementa `columns_version` e emite `BOARDS_UPDATED`.

### `GET /boards/{board_id}/pipeline` → `{ "columns": { "<key>": StepRead[] } }`

### `PUT /boards/{board_id}/pipeline` → idem

```json
{ "columns": { "<key>": [StepWrite, …] } }
```

Atualização parcial por coluna, com a mesma validação de passos de hoje (o primeiro passo não pode ser encadeado, os agentes têm de ser do projeto). Emite `AgentsChanged`.

### `PUT /boards/{board_id}/columns/{key}/auto-advance` → `BoardColumnsRead`

```json
{ "auto_advance": true }
```

Atalho usado pelo MCP. Também incrementa `columns_version`.

## Endpoints existentes alterados

| Endpoint | Mudança |
|---|---|
| `GET /projects/{id}/board` | aceita a query `board_id` (UUID); sem ela, usa o padrão. Cada card traz `board_id`, `number` e `key` |
| `GET /boards/{board_id}` | **novo**: `BoardRead` de um quadro |
| `POST /projects/{id}/cards` | aceita `board_id` no corpo; sem ele, usa o padrão. O card nasce na coluna `initial` |
| `POST /deliveries/{id}/cards` | usa sempre o quadro padrão |
| `POST /cards/{id}/move` | `column` passa a ser `str`; 422 `column_not_in_board` |
| `POST /cards/{id}/archive` | exige `role == final` (antes, `PRODUCTION`) |
| `GET /cards/{id}`, logs, runs, chain | `TaskCardRead` ganha `board_id`, `number` e `key`; `CardChainRead.column` vira `str` e ganha `column_name` |
| `GET /projects/{id}/cards/by-key/{key}` | **novo**: resolve `PREFIXO-N` → `TaskCardRead`, ou 404 `card_not_found` |
| `POST /projects/{pid}/deliveries/{id}/advance` | ao entrar em Execução, a resposta inclui `execution_board: {id, prefix, name}` |
| `GET /projects/{pid}/deliveries/{id}/execution-preview` | **novo**: `{board: {id, prefix, name}, card_count}`; 409 se a entrega não estiver em `task_breakdown` aprovado |
| `GET/PUT /projects/{id}/pipeline` | `columns` **sai** do read e do write: o pipeline do projeto passa a ter só `phases` e `discover` |
| `PUT /projects/{id}/columns/{column}/auto-advance` | **removido** (substituído pelo endpoint por quadro) |
| `GET /agents/{id}` (usages) | os usos de coluna trazem `board_id`, `board_prefix`, `board_name` e `column_name` |

## WebSocket

| Evento | Payload |
|---|---|
| `BOARDS_UPDATED` (novo) | `{ "project_id": "uuid" }` |
| eventos de card existentes | `TaskCardRead` com `board_id`, `number` e `key` |
