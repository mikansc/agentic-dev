# REST Contract: Fases de Entrega Editáveis

Base: `/api/v1`, com a mesma autenticação de hoje. Erros no formato atual: `{"detail": str, "code": str, ...}`.

## Códigos de erro novos

| HTTP | `code` | Quando |
|---|---|---|
| 409 | `phases_locked` | `PUT /phases` com entregas ativas no projeto. O corpo traz `active_deliveries: int` |
| 409 | `phases_changed` | `PUT /phases` com `version` diferente de `projects.phases_version`. O corpo traz `version: int` (a atual) |
| 409 | `delivery_archive_permanent` | `POST …/unarchive`, sempre |
| 422 | `validation_failed` | Regras da lista de fases (abaixo). `errors[].loc` aponta para `["body", "phases", i, "name"]` ou `["body", "phases"]` |
| 422 | `unknown_phase` | `PUT /pipeline` com uma chave de fase que não existe no projeto |

## Fases do projeto

### `GET /projects/{project_id}/phases` → 200 `PhaseConfigRead` (novo)

```json
{
  "version": 3,
  "editable": false,
  "active_deliveries": 2,
  "phases": [
    { "key": "discovery",       "name": "Discovery",          "position": 0, "fixed": false, "agent_count": 2 },
    { "key": "p_9f3a1c20",      "name": "Revisão de Segurança","position": 1, "fixed": false, "agent_count": 0 },
    { "key": "task_breakdown",  "name": "Lista de Tarefas",   "position": 2, "fixed": true,  "agent_count": 1 },
    { "key": "execution",       "name": "Execução",           "position": 3, "fixed": true,  "agent_count": 0 }
  ]
}
```

- `fixed`: `true` para `task_breakdown` e `execution`, que podem ser renomeadas, mas não removidas nem movidas.
- `agent_count`: número de passos no pipeline da fase. Para `execution`, é sempre 0, porque os agentes ficam nas colunas.
- `editable` e `active_deliveries` são informativos. A decisão é do PUT.

### `PUT /projects/{project_id}/phases` → 200 `PhaseConfigRead` (novo)

```json
{
  "version": 3,
  "phases": [
    { "key": "discovery", "name": "Descoberta" },
    { "name": "Revisão de Segurança" },
    { "key": "task_breakdown", "name": "Lista de Tarefas" },
    { "key": "execution", "name": "Execução" }
  ]
}
```

Substitui a lista inteira, de forma atômica (FR-007). Interpretação de cada item:

- **Com `key`**: fase existente, renomeada se o nome mudou.
- **Sem `key`**: fase nova. O servidor gera `p_<8 hex>`.
- **Key existente ausente da lista**: fase removida. Os `pipeline_steps` dela são apagados.

Validações (422 `validation_failed`):

| Regra | FR |
|---|---|
| De 2 a 12 itens | FR-006 |
| `name` com `strip()`, de 1 a 60 caracteres | FR-004 |
| Nomes únicos por `casefold()` | FR-004 |
| `task_breakdown` e `execution` presentes, nessa ordem, nas duas últimas posições | FR-010a |
| Keys desconhecidos ou repetidos são rejeitados | — |
| Fases existentes mantêm a ordem relativa entre si (sem reordenação) | Assumptions |
| `extra="forbid"` | — |

Ordem de verificação, depois do lock da linha do projeto:

1. 409 `phases_locked`;
2. 409 `phases_changed`;
3. 422.

Efeitos:
- `phases_version += 1`;
- broadcast de `PHASES_UPDATED` (ver [ws-protocol.md](ws-protocol.md)).

Não exige permissão nomeada, porque a tela de pipelines é aberta a qualquer usuário autenticado (Assumptions).

## Pipeline (alterado)

### `GET /projects/{project_id}/pipeline` → 200 `PipelineRead`

`phases` passa de objeto indexado pelo enum a lista ordenada, sem `execution`:

```json
{
  "phases": [
    { "key": "discovery", "name": "Discovery", "steps": [ /* StepRead */ ] },
    { "key": "task_breakdown", "name": "Lista de Tarefas", "steps": [] }
  ],
  "columns": { "backlog": { "steps": [], "auto_advance": false } }
}
```

### `PUT /projects/{project_id}/pipeline`

O corpo **não muda**: `phases: { [key]: StepWrite[] }`. As chaves passam a ser validadas contra os keys do projeto, e uma chave inexistente ou `execution` resulta em 422 `unknown_phase`. O PUT continua permitido com entregas ativas (FR-011).

## Agentes (alterado)

`Usage` (em `GET /agents/{id}` e nas respostas do catálogo) ganha `target_name: str`. As usages são ordenadas pela posição da fase no projeto e depois pelas colunas.

## Entregas (alterado)

- **`phase`**: em `DeliverySummary`, `DeliveryRead`, `StageRead` e nos eventos, vira `string` (o key). `DeliverySummary` e `DeliveryRead` ganham `phase_name`.
- **Rotas `…/stages/{phase}`** (PUT, approve, runs, run): `{phase}` é o key. Respondem 404 `not_found` se o key não existir no projeto.
- **`POST …/deliveries`** (criar): começa na fase `position = 0` e serializa com `PUT /phases` (lock do projeto).
- **`POST …/advance`**: segue para a próxima `position`. Sair de `task_breakdown` gera os cards, como hoje.

### `POST …/archive` (alterado)

O mesmo contrato da feature 004. Agora grava `report_snapshot` na mesma transação. Se a montagem do relatório falhar, o arquivamento inteiro falha com 500 e nada muda.

### `POST …/unarchive` (alterado)

Sempre responde **409 `delivery_archive_permanent`**: `"Archived deliveries are permanent"`. Nada muda. Vale para qualquer usuário, inclusive administradores.

### `GET …/report` (alterado)

- **Entrega arquivada**: devolve `snapshot.report`, validado por `DeliveryReport` (`schema_version: 1`). Se não houver snapshot (caso residual do backfill), ele é gerado e gravado com `backfilled: true` antes de responder.
- **Entrega ativa**: devolve o relatório montado na hora (inalterado).
- **Campos novos** em `DeliveryReport` (ver [data-model.md](../data-model.md#envelope-report_snapshot)): `stages[].name`, `stages[].position`, `*.target_name`, `archive_history[].phase_name` e `delivery.phase_name`.

O envelope (`schema_version`, `generated_at`, `backfilled`) **não** é exposto nesta versão. Ele fica só no banco, para auditoria.

## Usuário atual (alterado)

`GET /me`: `permissions` nunca contém `delivery.unarchive`. Para administradores, o valor é `["delivery.delete"]`.
