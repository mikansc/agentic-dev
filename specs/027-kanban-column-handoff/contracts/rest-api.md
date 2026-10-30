# Contract: REST API e eventos

Base: `/api/v1`. A autenticação e a permissão são as mesmas dos endpoints de `/cards/{card_id}`. Os códigos de erro estão em [data-model.md](../data-model.md#mapa-de-validação--erro).

## Colunas (alterado)

`BoardColumnRead` e `BoardColumnWrite` (em `GET` e `PUT /boards/{board_id}/columns`) ganham:

```jsonc
{
  "key": "doing",
  "name": "Doing",
  …,
  "auto_advance": true,
  "handoff_produces": true,     // default false
  "handoff_consumes": false     // default false
}
```

Validação em `PUT /boards/{board_id}/columns`: 422 `columns_invalid`, com um item por coluna em `errors[]` (formato atual de `_column_errors`):

- coluna `initial` com algum flag → `msg: "column_handoff_initial"`;
- `handoff_produces` em coluna sem agentes → `msg: "column_handoff_requires_agents"`. Isso inclui colunas novas, que ainda não têm passos.

`PUT /boards/{board_id}/pipeline` passa a recusar (422 `validation_error`, `msg: "column_handoff_requires_agents"` em `errors[]`) uma lista vazia para uma coluna com `handoff_produces`.

## Handoffs do card (novo)

### `GET /cards/{card_id}/handoffs` → `CardHandoffsRead`

```jsonc
{
  "producers": [                     // colunas ativas do quadro com handoff_produces (para "Criar handoff")
    { "key": "doing", "name": "Doing" }
  ],
  "columns": [                       // uma entrada por coluna que tem versão; ordem: mais recente primeiro
    {
      "column_key": "doing",
      "column_name": "Doing",
      "latest": CardHandoffRead,
      "versions": [ { "version": 2, "origin": "human", "created_at": "…" }, { "version": 1, … } ]
    }
  ]
}
```

### `GET /cards/{card_id}/handoffs/{column_key}/{version}` → `CardHandoffRead` | 404 `handoff_not_found`

```jsonc
// CardHandoffRead
{
  "id": "uuid",
  "column_key": "doing",
  "column_name": "Doing",
  "version": 2,
  "origin": "agent" | "human",
  "agent_run_id": "uuid" | null,
  "edited_by": { "id": "uuid", "name": "…" } | null,
  "created_at": "…",
  "content": { "summary": "…", "decisions": ["…"], "pending": [], "risks": ["…"] }
}
```

### `POST /cards/{card_id}/handoffs` → 201 `CardHandoffRead`

```json
{ "column_key": "doing", "content": { "summary": "…", "decisions": [], "pending": ["…"], "risks": [] } }
```

| Situação | Resposta |
|---|---|
| Card em execução (`running`, ou `current_job_id` não nulo) | 409 `card_running` |
| Coluna inativa ou sem `handoff_produces` | 422 `handoff_column_not_producer` |
| Conteúdo inválido | 422 de validação |

Cria a versão `max + 1` com `origin = human` e `edited_by` = o usuário autenticado.

## Agente PR writer (novo)

### `POST /projects/{project_id}/agents/presets/pr-writer` → 200 `AgentDetail`

É idempotente: devolve o agente "PR writer" do projeto, se existir, ou o cria a partir do preset ([R12](../research.md#r12--agente-pr-writer)). Não altera pipelines.

## Runs (alterado)

`AgentRunRead` ganha `consumed_handoff: { "id", "column_key", "version" } | null`, preenchido em `GET /cards/{id}/runs`. A UI mostra o nome da coluna com `columnLabel`.

## Evento WebSocket (novo)

```jsonc
{ "type": "CARD_HANDOFF", "card_id": "uuid", "column_key": "doing", "version": 3 }
```

É transmitido aos clientes do projeto sempre que uma versão é criada, por agente ou por humano.
