# Contract: Cards API (REST + WebSocket)

Prefixo `/api/v1`. Autenticação como hoje (sessão ou token). Tokens `read` recebem `403 token_read_only` em todo método que não seja `GET/HEAD/OPTIONS` (middleware existente). Erros no formato atual `{detail, code, ...}`.

`TaskCardRead` (inalterado, exceto `delivery_id` anulável):

```json
{
  "id": "uuid", "project_id": "uuid", "delivery_id": "uuid | null",
  "title": "string", "description": "string", "column": "backlog", "position": 0,
  "status": "idle", "branch_name": null, "commit_hash": null, "last_summary": null,
  "last_error": null, "current_job_id": null, "is_archived": false, "archived_at": null,
  "created_at": "...", "updated_at": "..."
}
```

---

## POST `/projects/{project_id}/cards` — **novo**

Cria um card no Backlog do projeto (FR-003, FR-017).

Request:
```json
{ "title": "Corrigir typo no README", "description": "", "delivery_id": null }
```
- `title`: obrigatório, 1–300, não vazio após `strip`.
- `description`: opcional, padrão `""`.
- `delivery_id`: opcional, padrão `null` (avulso).
- campos extras → `422` (`extra="forbid"`).

Responses:
| Status | Quando |
|---|---|
| `201` + `TaskCardRead` | criado em `backlog`, `position` = fim da coluna no projeto; colunas com agentes no Backlog disparam como hoje |
| `404 not_found` | projeto inexistente; `delivery_id` inexistente ou de outro projeto ("Delivery not found") |
| `409 delivery_archived` | Entrega informada arquivada |
| `422 validation_error` | título inválido / campos extras |

Efeito colateral: `CARD_UPDATED` para o projeto.

## POST `/deliveries/{delivery_id}/cards` — mantido

Mesmo comportamento atual; passa a delegar a `services.cards.create_card(project_id=delivery.project_id, delivery_id=delivery_id)`, ganhando a validação de título com `strip` e a posição por projeto.

## PATCH `/cards/{card_id}` — **novo**

Edita título/descrição e cria, troca ou remove o vínculo (FR-005, FR-018).

Request (todos opcionais, ao menos um):
```json
{ "title": "Novo título", "description": "…", "delivery_id": "uuid" }
```
- `delivery_id: null` **explícito** → desvincula; campo ausente → mantém.
- corpo vazio `{}` → `422`.

Responses:
| Status | Quando |
|---|---|
| `200` + `TaskCardRead` | aplicado; `column` e `position` inalterados |
| `404 not_found` | card inexistente; Entrega inexistente/de outro projeto |
| `409 delivery_archived` | card vinculado a Entrega arquivada; ou Entrega de destino arquivada |
| `409 card_not_editable` | card arquivado, fora do Backlog, ou `status` `running`/`queued` (mensagem diz qual) |
| `422 validation_error` | título inválido, corpo vazio, campos extras |

Efeito colateral: `CARD_UPDATED`.

## DELETE `/cards/{card_id}` — **novo**

Exclusão definitiva (FR-006). Sem corpo.

| Status | Quando |
|---|---|
| `204` | card, `agent_runs` e `agent_run_logs` dele apagados |
| `404 not_found` | card inexistente (inclusive já excluído) |
| `409 delivery_archived` | card vinculado a Entrega arquivada |
| `409 card_not_editable` | mesmas condições do PATCH |

Efeito colateral: `CARD_DELETED`.

## GET `/projects/{project_id}/board` — alterado

Query params:
| Param | Padrão | Efeito |
|---|---|---|
| `delivery_id` | — | só cards desta Entrega (como hoje) |
| `standalone` | `false` | **novo**: só cards sem Entrega; com `delivery_id` junto → `422` |
| `include_archived` | `false` | **novo**: inclui cards arquivados (ainda exclui cards de Entregas arquivadas) |

Sem filtros: cards não arquivados do projeto que são avulsos **ou** de Entregas ativas (FR-010). Ordem: `column`, `position`.

## Rotas existentes de card — comportamento estendido

`POST /cards/{id}/move|retry|cancel|archive` e `GET /cards/{id}`, `/logs`, `/runs` passam a aceitar cards avulsos. Para cards vinculados, continua valendo `409 delivery_archived` quando a Entrega está arquivada.

---

## WebSocket

### Cloud → Runner: `JOB_DISPATCH`

```json
{ "type": "JOB_DISPATCH", "task_id": "uuid", "job_id": "uuid", "delivery_id": null,
  "column": "todo", "branch_name": "feature/1a2b3c4d-corrigir-typo", "base_branch": "main",
  "title": "...", "description": "...", "steps": [], "actions": [] }
```
`delivery_id` agora `UUID | null`. Compatível com runners existentes (não leem o campo em jobs de card).

### Cloud → Browser: `CARD_DELETED` (novo)

```json
{ "type": "CARD_DELETED", "card_id": "uuid", "delivery_id": "uuid | null" }
```

Cliente: remove o card de todas as queries `board`, `deliveryCards`, `delivery`; descarta `cardLogs`/`cardRuns` do card; fecha o detalhe se aberto.

### Cloud → Browser: `CARD_UPDATED` (forma inalterada)

Cliente: além do upsert atual, remove o card das queries `deliveryCards`/`delivery` de **outras** Entregas (troca de vínculo) e não toca nessas queries quando `delivery_id` é `null`.
