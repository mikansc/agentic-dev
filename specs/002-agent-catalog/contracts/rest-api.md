# REST Contract: Agentes, Pipelines e Execuções

Base: `/api/v1`, a mesma autenticação de hoje. Todos os corpos são JSON. IDs são UUID.

## Agentes

### `GET /projects/{project_id}/agents` → 200 `AgentRead[]`

Ordenado por `name`.

```json
{
  "id": "…", "project_id": "…",
  "name": "Code Reviewer", "description": "Revisa o diff da tarefa",
  "model": "claude-sonnet-5-5", "prompt": "…", "skills": ["review"],
  "command": null, "can_write": false, "version": 3,
  "usage_count": 2,
  "created_at": "…", "updated_at": "…"
}
```

### `POST /projects/{project_id}/agents` → 201 `AgentRead`

Corpo `AgentCreate`: `name`*, `prompt`*, `description`, `model`, `skills`, `command`, `can_write` (padrão `false`).

- 409: nome já usado no projeto.
- 422: validação.

### `GET /projects/{project_id}/agents/{agent_id}` → 200 `AgentRead & {usages: Usage[]}`

`Usage = {"scope": "phase" | "column", "target": "discovery" | "doing" | …, "position": 0}`

### `PATCH /projects/{project_id}/agents/{agent_id}` → 200 `AgentRead`

Corpo parcial (`AgentUpdate`). Sobe `version` quando muda campo de execução.

- 409: nome já usado.
- 404: agente de outro projeto.

### `DELETE /projects/{project_id}/agents/{agent_id}` → 204

- 409 quando o agente está em uso: `{"detail": "Agent is used by pipelines", "usages": Usage[]}`.

## Pipelines (shape alterado)

### `GET /projects/{project_id}/pipeline` → 200 `PipelineRead`

```json
{
  "phases": {
    "discovery": [
      {"agent_id": "…", "chain_previous": false,
       "agent": {"name": "Analista", "model": "…", "skills": [], "can_write": false}}
    ],
    "technical_studies": [], "technical_decisions": [], "task_breakdown": [], "execution": []
  },
  "columns": {
    "doing": {"steps": [{"agent_id": "…", "chain_previous": false, "agent": {…}}], "auto_advance": true},
    "backlog": {"steps": [], "auto_advance": false}
  }
}
```

### `PUT /projects/{project_id}/pipeline` → 200 `PipelineRead`

É uma atualização parcial: só as fases e colunas presentes são substituídas. Nos passos, `agent` é ignorado se for enviado.

```json
{
  "phases": {"discovery": [{"agent_id": "A"}, {"agent_id": "B", "chain_previous": true}]},
  "columns": {"doing": {"steps": [{"agent_id": "C"}], "auto_advance": true}}
}
```

- 422 `{"detail": "Pipeline references unknown agents", "code": "validation_error", "errors": [{"loc": ["phases", "discovery", 1, "agent_id"], "msg": "Agent not found in project"}]}` (FR-010). Para colunas, `loc` é `["columns", "<coluna>", "steps", <i>, "agent_id"]`.
- 422 quando `chain_previous=true` no primeiro passo.

### `PUT /projects/{project_id}/columns/{column}/auto-advance`

Sem mudança.

## Execuções

### `GET /cards/{card_id}/runs` → 200 `AgentRunRead[]`

### `GET /projects/{project_id}/deliveries/{delivery_id}/stages/{phase}/runs` → 200 `AgentRunRead[]`

As duas rotas ordenam por `started_at desc, step_index asc`, agrupáveis por `job_id`.

```json
{
  "id": "…", "job_id": "…", "card_id": "…", "delivery_id": null,
  "scope": "column", "target": "review", "step_index": 1,
  "agent_id": "…",
  "agent_snapshot": {"name": "Code Reviewer", "model": "…", "prompt": "…", "skills": ["review"], "command": null, "can_write": false, "version": 3},
  "chained_input": "…", "output": "…",
  "skills_called": ["review"],
  "warnings": [{"code": "write_attempt", "detail": "Reverted: src/app.py, notes.md"}],
  "status": "success", "error": null,
  "started_at": "…", "finished_at": "…"
}
```

`GET /cards/{card_id}/logs` continua igual (streaming bruto).
