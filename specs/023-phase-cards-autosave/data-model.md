# Data Model: Refatoração da tela de fases da entrega

**Feature**: `023-phase-cards-autosave` | **Research**: [research.md](research.md)

## Entidades

### DeliveryPhaseConfig (tabela `delivery_phases`), alterada

| Campo | Tipo | Regras |
|---|---|---|
| `id` | UUID | inalterado |
| `project_id` | UUID FK → `projects.id` | inalterado |
| `key` | `VARCHAR(40)` | imutável; gerado pelo servidor (`p_<hex8>`) para fases novas |
| `name` | `VARCHAR(60)` | obrigatório, trim, único no projeto (casefold) |
| **`description`** | **`VARCHAR(80) NULL`** | **novo.** Opcional; trim; `""` ou só espaços → `NULL` |
| `position` | `INT` | 0..n-1; `task_breakdown` = n-2, `execution` = n-1 |
| `fixed` (property) | bool | `key in (task_breakdown, execution)` |

**Constantes** (`app.models.enums`):

- `PHASE_DESCRIPTION_MAX = 80` (nova).
- `DEFAULT_PHASES` passa a `(key, name, description)` (ver research R4).

**Migração `0012_phase_description`**:

- `upgrade`:
  - `add_column('delivery_phases', description VARCHAR(80) NULL)`;
  - backfill por chave padrão (`WHERE key = :k AND description IS NULL`), com os textos literais.
- `downgrade`: `drop_column`.
- Teste: `backend/tests/test_migration_0012_data.py`, no padrão de `test_migration_0004_data.py`.

### Project (tabela `projects`), sem mudança de esquema

`phases_version` continua incrementando a cada gravação aceita, seja estrutural ou textual.

### PipelineStep, sem mudança

Os passos continuam ligados à fase pela chave (`scope = phase`, `target = key`). Remover a fase apaga seus passos (inalterado). Reordenar fases não toca nos passos.

## Regras de validação (`PUT /phases`)

| # | Regra | Erro |
|---|---|---|
| V1 | 2 ≤ fases ≤ 12 | 422 (schema) |
| V2 | `name`: 1..60 após trim | 422 (schema) |
| V3 | `description`: ≤ 80 após trim | 422 (schema) |
| V4 | `key` conhecida e não repetida | 422 `loc [body, phases, i, key]` |
| V5 | nomes únicos (casefold) | 422 `loc [body, phases, i, name]` |
| V6 | as duas últimas são `task_breakdown`, `execution` | 422 `loc [body, phases]` |
| ~~V7~~ | ~~fases existentes mantêm a ordem relativa~~ | **removida** (R2) |
| L1 | mudança **estrutural** com entregas ativas | 409 `phases_locked` (+ `active_deliveries`) |
| C1 | `version` ≠ `projects.phases_version` | 409 `phases_changed` (+ `version`) |

Ordem das checagens: lock da linha do projeto → L1 → C1 → V4..V6.

**Mudança estrutural**: `[p.key for p in recebidas] != [p.key for p in atuais]`. Uma fase sem `key` também torna a sequência diferente.

## Transições de estado da configuração

```text
                ┌───────────── texto (name/description) ─────────────┐
                │                                                     ▼
 [sem entregas ativas] ── estrutural (add/move/remove) ──▶ version+1, PHASES_UPDATED
                │
 [com entregas ativas] ── texto ──▶ UPDATE in-place, version+1, PHASES_UPDATED
                       └─ estrutural ──▶ 409 phases_locked (nada muda)
```

## Modelo no frontend

### Tipos (`frontend/src/types/api.ts`)

```ts
interface ProjectPhase {
  key: string; name: string; description: string | null;
  position: number; fixed: boolean; agent_count: number;
}
interface PhaseConfigUpdate {
  version: number;
  phases: { key?: string; name: string; description?: string | null }[];
}
```

### Fila de autosave (`usePhaseAutosave`)

```ts
type PhaseIntent =
  | { kind: 'addPhase'; tempId: string; name: string; description: string | null }
  | { kind: 'editPhase'; key: string; name: string; description: string | null }
  | { kind: 'movePhase'; key: string; toIndex: number }   // índice entre as fases livres
  | { kind: 'removePhase'; key: string }
  | { kind: 'setSteps'; phaseKey: string; steps: StepWrite[] };

interface AutosaveState {
  pending: PhaseIntent[];          // em ordem; pending[0] está em voo
  status: 'idle' | 'saving' | 'saved';
  error: string | null;            // última mensagem de erro (role=alert)
  notice: string | null;           // aviso de conflito (phases_changed)
}
```

- **Exibição**: `applyIntents(confirmed.phases, confirmed.pipeline, pending)` → `{ phases, stepsByKey }`.
- **Corpo de `PUT /phases`**: `applyIntents(confirmed, [intent])` serializado com `key`, `name` e `description` explícitos para cada fase.
- **Corpo de `PUT /pipeline`**: `{ phases: { [phaseKey]: steps } }`.
- **`tempId` → `key`**: depois do `addPhase`, a chave nova é a diferença entre as chaves da resposta e as anteriores. As intenções pendentes com `tempId` são reescritas.
- **Uids de passos**: um `Map<agentRowKey, uid>` local mantém os uids estáveis entre respostas, para que o dnd-kit não remonte os itens. É detalhe de implementação.
