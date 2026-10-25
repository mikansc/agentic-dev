# Data Model: Fases de Entrega Editáveis

**Feature**: [spec.md](spec.md) | **Research**: [research.md](research.md) | **Migração**: `0004_editable_delivery_phases`

## Tabela nova: `delivery_phases`

| Coluna | Tipo | Regras |
|--------|------|--------|
| `id` | UUID PK | `UUIDPrimaryKey` |
| `project_id` | UUID FK → `projects.id` `ON DELETE CASCADE` | indexada |
| `key` | `VARCHAR(40)` | imutável. Padrões: `discovery`, `technical_studies`, `technical_decisions`, `task_breakdown`, `execution`. Novas: `p_<8 hex>` |
| `name` | `VARCHAR(60)` | `strip()`, de 1 a 60 caracteres, único por projeto via `casefold()` (validado no serviço sob o lock do projeto) |
| `position` | `INTEGER` | de 0 a N-1, contínuo |
| `created_at`, `updated_at` | timestamptz | `Timestamps` |

**Constraints**: `UNIQUE (project_id, key)` e `UNIQUE (project_id, position)`. A substituição apaga e reinsere as linhas com `flush` entre as duas operações, como `_replace_steps`.

**Invariantes (serviço)**:
- 2 ≤ N ≤ 12;
- `task_breakdown` está em `position = N-2` e `execution` em `position = N-1`;
- keys existentes mantêm a ordem relativa entre si.

**Seed**:
- A migração insere as 5 fases padrão para cada projeto existente: Discovery, Estudos Técnicos, Decisões Técnicas, Lista de Tarefas e Execução, em `position` 0 a 4.
- `create_project` insere as mesmas 5 fases (FR-002).

## Alterações em tabelas existentes

| Tabela | Mudança |
|--------|---------|
| `projects` | `+ phases_version INTEGER NOT NULL DEFAULT 0`, incrementado a cada `PUT /phases` |
| `deliveries` | `+ report_snapshot JSON/JSONB NULL`, nulo enquanto ativa e preenchido no arquivamento ou no backfill. `phase` continua `VARCHAR(32)` e passa a guardar o `key`. O tipo Python muda de `DeliveryPhase` para `str` |
| `delivery_stage_data` | `phase` continua `VARCHAR` (key), com tipo Python `str`. Linhas de fases removidas permanecem |
| `delivery_archive_events` | `phase` continua `VARCHAR` (key). Nenhum evento `unarchive` novo é criado |
| `pipeline_steps` | sem mudança de schema. Linhas `scope=phase, target=<key removido>` são apagadas na remoção da fase |
| `agent_runs` | sem mudança. `target` de fase removida fica "órfão" e só é lido via snapshot |

Sem novas FKs para `delivery_phases`, por desenho (research R1/R5): o histórico precisa sobreviver à remoção da fase.

## Envelope `report_snapshot`

```text
{
  schema_version: 1,
  generated_at:   ISO-8601 UTC,
  backfilled:     bool,                # true para entregas arquivadas antes desta feature
  report:         DeliveryReport (JSON) # conteúdo completo, sem truncamento
}
```

`DeliveryReport` passa a carregar os nomes, para não depender da configuração:

| Schema | Campo novo / alterado |
|--------|----------------------|
| `StageReport` | `phase: str` (key), `+ name: str`, `+ position: int` |
| `RunResult` | `+ target_name: str` (nome da fase ou rótulo da coluna) |
| `RunSummaryItem` | `+ target_name: str` |
| `ArchiveEventRead` | `phase: str`, `+ phase_name: str` |
| `DeliverySummary` (dentro do report) | `phase: str`, `+ phase_name: str` |

**Imutável**: gravado apenas com `UPDATE … WHERE report_snapshot IS NULL` e nunca exposto para escrita.

## Remoções de código

- `DeliveryPhase` (enum) e `REFINEMENT_PHASES` saem de `models/enums.py`. Entram as constantes `TASK_BREAKDOWN`, `EXECUTION` e `DEFAULT_PHASES: tuple[tuple[str, str], ...]` (key, nome).
- `Permission.DELIVERY_UNARCHIVE` sai de `core/permissions.py`.
- `DeliveryArchiveAction.UNARCHIVE` **fica**, porque é usado para ler o histórico.

## Transições

**Entrega**:

```text
criada ──► fase[0] ──advance──► fase[1] … ──► task_breakdown ──advance──► execution
   │                                                                        │
   └────────────────────── archive (permanente, grava snapshot) ◄───────────┘
                                   ✗ unarchive (409 delivery_archive_permanent)
```

- `advance` usa a próxima `position` na configuração atual do projeto.
- Sair de `task_breakdown` gera os cards, como hoje.

**Configuração de fases do projeto**:

```text
editable  ⇔  count(deliveries WHERE project_id = :p AND archived_at IS NULL) = 0
PUT /phases: lock(projects row) → check editable → check version → validate → replace rows
             → delete pipeline_steps of removed keys → phases_version += 1 → commit → PHASES_UPDATED
```

## Consultas afetadas

| Onde | Antes | Depois |
|------|-------|--------|
| `deliveries.create_delivery` | `DeliveryPhase.DISCOVERY` | lock do projeto + fase `position = 0` |
| `deliveries.advance_delivery` | `delivery.phase.next()` | próxima fase da configuração do projeto |
| `projects.get_pipeline` | itera `DeliveryPhase` | itera `delivery_phases` ordenadas, excluindo `execution` |
| `projects.update_pipeline` | chaves validadas pelo enum | chaves validadas contra os keys do projeto (`422 unknown_phase`) |
| `agents.usages_for` | `_TARGET_ORDER` do enum | ordem e nome das fases do projeto (`+ target_name` em `Usage`) |
| `delivery_report.build_report` | itera `DeliveryPhase` | itera as fases do projeto e acrescenta etapas órfãs no fim |
| rotas `…/stages/{phase}` | path param `DeliveryPhase` | `str`. 404 se a fase não existe no projeto nem como etapa da entrega |
