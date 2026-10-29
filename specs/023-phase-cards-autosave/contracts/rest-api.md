# Contract: REST API — fases do projeto

Mudanças sobre o contrato da feature 007 (`specs/007-editable-delivery-phases/contracts/rest-api.md`). `GET`/`PUT /projects/{project_id}/pipeline` não mudam.

## GET `/api/v1/projects/{project_id}/phases`

**200**: cada fase ganha `description`, sempre presente.

```json
{
  "version": 7,
  "editable": false,
  "active_deliveries": 1,
  "phases": [
    { "key": "discovery", "name": "Discovery", "description": "Requisitos, escopo e critérios de aceite",
      "position": 0, "fixed": false, "agent_count": 2 },
    { "key": "p_3fa1b2c4", "name": "Revisão de Segurança", "description": null,
      "position": 1, "fixed": false, "agent_count": 0 },
    { "key": "task_breakdown", "name": "Lista de Tarefas", "description": "Quebra em tarefas que viram cards no Kanban",
      "position": 2, "fixed": true, "agent_count": 1 },
    { "key": "execution", "name": "Execução", "description": "Implementação das tarefas no Kanban",
      "position": 3, "fixed": true, "agent_count": 0 }
  ]
}
```

- `editable` mantém o significado de **estrutura editável** (`active_deliveries == 0`). Título e descrição podem ser editados sempre.

## PUT `/api/v1/projects/{project_id}/phases`

**Body**:

```json
{
  "version": 7,
  "phases": [
    { "key": "p_3fa1b2c4", "name": "Revisão de Segurança", "description": "Checklist OWASP" },
    { "key": "discovery", "name": "Discovery" },
    { "name": "Nova fase", "description": null },
    { "key": "task_breakdown", "name": "Lista de Tarefas" },
    { "key": "execution", "name": "Execução" }
  ]
}
```

| Campo | Regra |
|---|---|
| `phases[].key` | Opcional. Omitida, a fase é nova. |
| `phases[].name` | 1..60 após trim; único (casefold). |
| `phases[].description` | Opcional, `string \| null`, ≤ 80 após trim; `""` → `null`. **Omitida numa fase existente: mantém a atual.** Omitida numa fase nova: `null`. `null` explícito: limpa. |

**Ordem**: livre entre as fases de refinamento (**novo**). As duas últimas continuam sendo `task_breakdown`, `execution`.

**Respostas**:

| Status | Quando | Corpo |
|---|---|---|
| 200 | aceito | `PhaseConfigRead` (como no GET), `version` + 1 |
| 409 `phases_locked` | entregas ativas **e** mudança estrutural (sequência de chaves diferente: adicionar, remover, reordenar) | `{ "code": "phases_locked", "detail": "...", "active_deliveries": n }` |
| 409 `phases_changed` | `version` desatualizada | `{ "code": "phases_changed", "detail": "...", "version": n }` |
| 422 | validação (V1–V6 do [data-model](../data-model.md)) | `{ "detail": [...] }` ou `{ "errors": [...] }` (inalterado) |

**Com entregas ativas** (**novo**): a mesma sequência de chaves com `name`/`description` alterados é aceita (200). Os registros são atualizados no lugar, as entregas continuam na mesma fase, e saem broadcast de `PHASES_UPDATED` e auditoria como em qualquer gravação.

## WebSocket

`PHASES_UPDATED { project_id, version }`, sem mudança. Agora também sai em gravações só de texto.

## Testes (pytest, `backend/tests/test_delivery_phases.py`)

- `description` em `GET` (padrões semeados; fase nova sem descrição → `null`).
- `PUT` com `description` > 80 → 422; `"  "` → `null`; omitida numa fase existente → preservada; `null` → limpa.
- Reordenar fases livres sem entregas ativas → 200, e os pipelines seguem as chaves.
- Fase livre depois de `task_breakdown` → 422 (inalterado).
- Com entrega ativa:
  - renomear e descrever (inclusive fixas) → 200, e a entrega fica na mesma `phase`;
  - adicionar, remover ou reordenar → 409 `phases_locked`.
- Com entrega ativa e `version` velha:
  - mudança estrutural → `phases_locked` (ordem mantida);
  - mudança textual → `phases_changed`.
- `test_migration_0012_data.py`: o backfill preenche só as chaves padrão com `description IS NULL`.
