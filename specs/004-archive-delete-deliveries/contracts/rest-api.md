# REST Contract: Arquivamento, Exclusão e Permissões

Base: `/api/v1`, com a mesma autenticação de hoje. Corpos em JSON. IDs são UUID. Os erros seguem o formato atual: `{"detail": str, "code": str, ...}`.

## Códigos de erro novos

| HTTP | `code` | Quando |
|---|---|---|
| 409 | `delivery_archived` | Qualquer mutação em entrega arquivada, incluindo arquivar de novo |
| 409 | `delivery_busy` | Arquivar ou excluir com trabalho ativo ([research](../research.md) R4); o corpo traz `active: {"stages": [phase], "cards": [card_id]}` |
| 403 | `forbidden` | Falta a permissão exigida; o corpo traz `permission: "delivery.delete" \| "delivery.unarchive"` |

## Usuário atual

### `GET /me` → 200

```json
{ "username": "michael", "is_admin": true, "permissions": ["delivery.delete", "delivery.unarchive"] }
```

- `permissions` é a **única** fonte que o frontend usa para mostrar ou esconder ações restritas (FR-026).
- `is_admin` serve só para exibição.
- Com basic auth desligada, `username` é `AGENTIC_LOCAL_USERNAME`.

## Entregas

### `GET /projects/{project_id}/deliveries` → 200 `DeliverySummary[]` (alterado)

Só as entregas **ativas** (`archived_at IS NULL`), da mais recente para a mais antiga.

`DeliverySummary` ganha `archived_at`, `archived_by` e `archive_reason`, que são sempre `null` nesta rota.

### `GET /projects/{project_id}/deliveries/archived` → 200 `DeliverySummary[]` (novo)

Só as arquivadas, ordenadas por `archived_at` decrescente (FR-004). Os campos `archived_*` vêm preenchidos.

### `GET /projects/{project_id}/deliveries/{delivery_id}` → 200 `DeliveryRead` (alterado)

Funciona para entregas ativas e arquivadas. Ganha os campos `archived_*`.

### `POST /projects/{project_id}/deliveries/{delivery_id}/archive` → 200 `DeliveryRead` (novo)

```json
{ "reason": "Substituída pela entrega 'Login via SSO'" }
```

- `reason`: obrigatório. Depois de `strip()`, precisa ter de 1 a 1.000 caracteres. Fora disso → 422.
- 409 `delivery_archived`: a entrega já está arquivada. Isso cobre também o arquivamento concorrente: a segunda requisição vê o estado já gravado.
- 409 `delivery_busy`: há trabalho ativo.
- Efeitos:
  - preenche os campos `archived_*`;
  - cria um evento `archive`;
  - faz broadcast de `DELIVERY_UPDATED{archived: true}`.

### `POST /projects/{project_id}/deliveries/{delivery_id}/unarchive` → 200 `DeliveryRead` (novo)

Sem corpo. Exige `delivery.unarchive`.

- 403 `forbidden`: o usuário não tem a permissão.
- 409 `conflict`: a entrega não está arquivada.
- Efeitos:
  - limpa os campos `archived_*`;
  - cria um evento `unarchive`;
  - faz broadcast de `DELIVERY_UPDATED{archived: false}`.

### `DELETE /projects/{project_id}/deliveries/{delivery_id}` → 204 (novo)

Exige `delivery.delete`. Vale para entregas ativas e arquivadas.

```json
{ "confirm_title": "Autenticação via GitHub" }
```

- `confirm_title` precisa ser igual a `delivery.title`, comparado exatamente depois de `strip()` dos dois lados. Se não for → 422.
  - A interface também bloqueia isso (FR-018).
  - O servidor confere de novo, para que um cliente direto não apague por engano.
- 403 `forbidden`: o usuário não tem a permissão.
- 409 `delivery_busy`: há trabalho ativo.
- Efeitos:
  - cria `DeliveryDeletion`;
  - remove a entrega e todos os dependentes ([research](../research.md) R7);
  - faz broadcast de `DELIVERY_DELETED`.

<a id="get-report"></a>

### `GET /projects/{project_id}/deliveries/{delivery_id}/report` → 200 `DeliveryReport` (novo)

Só leitura. Funciona para qualquer entrega, mas a interface só usa para as arquivadas.

```jsonc
{
  "delivery": { /* DeliverySummary, com archived_* */ },
  "project": { "id": "…", "name": "agentic-dev" },
  "archive": {                      // último evento archive; null se a entrega nunca foi arquivada
    "reason": "…", "actor": "michael", "phase": "execution", "created_at": "…"
  },
  "archive_history": [              // todos os eventos, do mais antigo para o mais recente
    { "action": "archive", "reason": "…", "actor": "…", "phase": "…", "created_at": "…" },
    { "action": "unarchive", "reason": null, "actor": "…", "phase": "…", "created_at": "…" }
  ],
  "stages": [                       // sempre as 5 fases, em ordem
    {
      "phase": "discovery",
      "status": "approved",         // StageStatus | "not_started"
      "content": "…", "artifacts": { },
      "latest_runs": [ RunResult ]  // última execução de cada agente da fase
    }
  ],
  "run_summary": [                  // um item por (scope, target) que teve alguma execução
    {
      "scope": "phase", "target": "discovery",
      "total": 4, "success": 2, "failed": 1, "cancelled": 1, "skipped": 0,
      "duration_seconds": 312.5
    }
  ],
  "cards": [
    {
      "id": "…", "title": "…", "column": "production", "status": "success",
      "branch_name": "…", "commit_hash": "…", "archived_at": "…",
      "latest_runs": [ RunResult ]
    }
  ]
}
```

`RunResult`:

```json
{
  "agent_id": "… | null", "agent_name": "Code Reviewer",
  "scope": "column", "target": "review", "step_index": 0,
  "status": "failed", "output": "…", "error": "…",
  "warnings": [ { "code": "permission_denied", "detail": "…" } ],
  "skills_called": ["review"],
  "started_at": "…", "finished_at": "…"
}
```

Regras ([research](../research.md) R8):
- `agent_name` vem de `agent_snapshot.name`.
- `latest_runs` traz uma run por agente, identificado por `agent_id`, ou pelo nome se `agent_id` for nulo. É a de maior `started_at` entre as que têm status `success`, `failed` ou `cancelled`.
- `duration_seconds` soma só as runs com `started_at` e `finished_at`.

## Mutações existentes que passam a recusar entregas arquivadas (409 `delivery_archived`)

- `PUT …/deliveries/{id}/stages/{phase}`
- `POST …/stages/{phase}/approve`
- `POST …/stages/{phase}/run`
- `POST …/advance`
- `POST /deliveries/{id}/cards`
- `POST /cards/{id}/move`, `/retry`, `/cancel`, `/archive`

As leituras continuam funcionando:
- `GET …/stages/{phase}/runs`
- `GET /deliveries/{id}/cards`
- `GET /cards/{id}`, `/logs`, `/runs`

## Board

### `GET /projects/{project_id}/board` (alterado)

Exclui os cards de entregas arquivadas, além dos cards com `is_archived` (FR-007).
