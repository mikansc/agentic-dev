# Contrato — REST, MCP e eventos do navegador

## REST

### `GET /api/v1/projects/{id}` → `ProjectRead` (campos novos)

```json
{ "…": "…", "max_parallel": 2, "worktree_setup_command": "uv sync && npm ci" }
```

### `PATCH /api/v1/projects/{id}` → `ProjectUpdate` (campos novos, opcionais)

| Campo | Validação | Erro |
|---|---|---|
| `max_parallel` | `int`, `1 ≤ n ≤ 8`; `null` explícito não é aceito | 422 (FR-013) |
| `worktree_setup_command` | `str ≤ 2000`; vazio ou só espaços → `null` | 422 |

Efeitos depois do commit:

- `max_parallel` mudou → `RUNNER_CONFIG` aos runners do projeto e `orchestrator.drain_queue(project_id)` (limite maior abre vagas na hora);
- `worktree_setup_command` não dispara nada; vale no próximo dispatch (research R1).

### `TaskCardRead.status` / `StageRead.status`

Ganham o valor `"waiting_slot"`. Nada mais muda.

### `GET /api/v1/projects/{id}/slot-queue` (novo)

Estado inicial da fila; depois o evento `SLOT_QUEUE` mantém a UI atualizada. Mesma permissão de leitura do projeto.

```json
{ "items": [
  { "kind": "card",  "card_id": "…", "board_id": "…", "position": 1 },
  { "kind": "stage", "delivery_id": "…", "phase": "discovery", "position": 2 }
] }
```

- Só itens `waiting_slot`, em ordem; `position` começa em 1 e é global ao projeto (research R24).
- Cards `queued` (sem runner) não aparecem.

### Erros novos

| Operação | Situação | Resposta |
|---|---|---|
| `POST …/stages/{phase}/run` | fase em `waiting_slot` | 409 `conflito`, "Phase is waiting for a free slot" |
| `POST /cards/{id}/retry` | card em `waiting_slot` | 409 `conflito` (não está em `RETRYABLE`) |
| `PATCH` / `DELETE` de card | card em `waiting_slot` | 409, como para `running`/`queued` (`ACTIVE_CARD_STATUSES`) |
| arquivar / excluir entrega | card ou fase em `waiting_slot` | 409 com o item listado em `active_work` |

## MCP (`mcp-server/agentic_mcp`)

- `tools/config.py` → `update_project` ganha dois parâmetros opcionais:
  - `max_parallel: int | None` — "Quantos jobs de card e de fase cada runner executa ao mesmo tempo (1 a 8).";
  - `worktree_setup_command: str | None` — "Comando executado dentro de cada worktree nova, antes dos agentes (texto vazio remove).".
- `tools/read.py` → `PROJECT_FIELDS` inclui `max_parallel` e `worktree_setup_command`, para o `get_project` devolver os dois.
- `server.py` → as instruções dizem que um card ou fase pode ficar em `waiting_slot` ("aguardando vaga") quando os runners estão cheios e que começa sozinho; `queued` continua "sem runner online".

## Eventos WebSocket do navegador (`/ws/clients`)

### `SLOT_QUEUE` (novo)

Mesmo payload de `GET /slot-queue`, por broadcast ao projeto sempre que a fila muda (item entra, sai ou é despachado).

```json
{ "type": "SLOT_QUEUE", "project_id": "…", "items": [ … ] }
```

`CARD_UPDATED` e `DELIVERY_UPDATED` continuam saindo quando o status muda; o `SLOT_QUEUE` só carrega as posições.
