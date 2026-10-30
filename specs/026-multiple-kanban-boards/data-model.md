# Data Model: Múltiplos quadros Kanban

**Feature**: [spec.md](spec.md) | **Research**: [research.md](research.md) | **Migração**: `0013_kanban_boards` (R19)

## Entidades novas

### KanbanBoard (`kanban_boards`)

| Campo | Tipo | Regras |
|---|---|---|
| `id` | UUID PK | `UUIDPrimaryKey` |
| `project_id` | UUID FK → projects (CASCADE) | indexado |
| `prefix` | VARCHAR(10) | `^[A-Z]{2,10}$`, imutável; UNIQUE `(project_id, prefix)` |
| `name` | VARCHAR(60) | obrigatório, trim; único no projeto, sem diferenciar maiúsculas (validado no serviço) |
| `description` | VARCHAR(160) NULL | vazio/espaços → NULL |
| `is_default` | BOOL | índice único parcial `(project_id) WHERE is_default` (R6) |
| `next_card_number` | INT, default 1 | só cresce; alocado com lock de linha (R5) |
| `columns_version` | INT, default 0 | +1 a cada `PUT /columns` (R9) |
| `created_at` / `updated_at` | `Timestamps` | a lista ordena por `is_default DESC, created_at ASC` |

**Relações**: `columns` (BoardColumn, ordenada por `position`, apenas `removed_at IS NULL`) e `cards` (TaskCard). Ambas com cascade delete.

**Invariantes**:

- Cada projeto tem ≥ 1 quadro e exatamente 1 com `is_default`.
- O quadro padrão não pode ser excluído (`409 board_is_default`).
- Um quadro com cards ativos (`is_archived = false`) não pode ser excluído (`409 board_has_cards`, com `active_cards`).

### BoardColumn (`board_columns`) — substitui `column_configs`

| Campo | Tipo | Regras |
|---|---|---|
| `id` | UUID PK | |
| `board_id` | UUID FK → kanban_boards (CASCADE) | |
| `key` | VARCHAR(40) | imutável; padrão (`backlog`…`production`) ou `c_<8hex>`; UNIQUE `(board_id, key)`, incluindo removidas |
| `name` | VARCHAR(60) | obrigatório; único no quadro entre as não removidas, sem diferenciar maiúsculas |
| `description` | VARCHAR(80) NULL | mesmo limite das fases (`MAX_PHASE_DESCRIPTION`) |
| `position` | INT | 0..n-1 entre as não removidas; `initial` = 0, `final` = n-1 |
| `role` | VARCHAR(8) | `initial` \| `final` \| `free` |
| `auto_advance` | BOOL | ignorado na `final`, que não tem próxima coluna |
| `removed_at` | TIMESTAMPTZ NULL | remoção lógica (R10) |

**Invariantes**:

- Exatamente uma `initial` e uma `final` por quadro. Nenhuma das duas pode ser removida ou movida.
- Entre 2 e 12 colunas ativas por quadro (`MAX_COLUMNS = 12`).
- Uma coluna `free` só pode ser removida sem cards ativos (`409 column_has_cards`, com `active_cards`).

## Entidades alteradas

### TaskCard (`task_cards`)

| Campo | Mudança |
|---|---|
| `board_id` | **novo**: UUID FK → kanban_boards (CASCADE), NOT NULL, indexado |
| `number` | **novo**: INT NOT NULL; UNIQUE `(board_id, number)` |
| `column` | `str_enum(KanbanColumn)` → VARCHAR(40), com a chave de uma coluna do mesmo quadro |
| `key` (derivado) | `f"{board.prefix}-{number}"`, exposto em `TaskCardRead.key`, não armazenado |

**Regras**:

- Cards nascem na coluna `initial` do quadro.
- `delivery_id` não nulo exige `board.is_default` no momento da criação (`422 delivery_card_board`).
- Mover um card valida a coluna de destino contra as colunas ativas do próprio quadro.
- Não há troca de quadro.

### PipelineStep (`pipeline_steps`)

- **novo**: `board_id` UUID FK → kanban_boards (CASCADE), NULL. CHECK: `(scope = 'column') = (board_id IS NOT NULL)`.
- `target` continua sendo a chave da coluna, única por `(board_id, target, position)`.

### AgentRun (`agent_runs`)

- **novo**: `board_id` UUID FK (SET NULL), NULL. É preenchido nas execuções de card, e `target` continua sendo a chave.

### AgentRunLog (`agent_run_logs`)

- **novo**: `board_id` UUID FK (CASCADE), NOT NULL.
- `column` passa de enum para VARCHAR(40).

### Project (`projects`)

- A relação `column_configs` sai e entra `boards`.
- `create_project` passa a criar o quadro padrão (R17, FR-044).

### Removidas

- A tabela `column_configs` e o modelo `ColumnConfig`.
- O enum `KanbanColumn` é substituído por `DEFAULT_COLUMNS: tuple[tuple[str, str], ...]` e pelas constantes `INITIAL_KEY = "backlog"` e `FINAL_KEY = "production"`, usadas apenas em seeds e cópias.

## Transições

**Card** (por quadro):

```text
criado → [initial] ──move/auto-advance──▶ próxima por position ──…──▶ [final]
                                                                       │ sucesso (ou sem agentes)
                                                                       ▼
                                                                  arquivado
```

**Quadro**:

```text
criado (is_default=false) ──tornar padrão──▶ padrão ──(outro vira padrão)──▶ não padrão ──excluir (sem cards ativos)──▶ ∅
```

## Mapa de validação → erro

| Regra | HTTP / código |
|---|---|
| nome vazio, > 60 caracteres ou duplicado | 422 `board_name_invalid` / `board_name_taken` |
| prefixo inválido ou duplicado | 422 `prefix_invalid` / `prefix_taken` |
| descrição > 160 caracteres | 422 `board_description_too_long` |
| excluir padrão / com cards ativos | 409 `board_is_default` / `board_has_cards` |
| `columns_version` divergente | 409 `columns_changed` |
| remover coluna com cards ativos | 409 `column_has_cards` |
| mover ou remover a coluna fixa, > 12 colunas, nome duplicado | 422 `columns_invalid` (com `detail` por item) |
| card de entrega fora do padrão | 422 `delivery_card_board` |
| coluna fora do quadro do card (`move`) | 422 `column_not_in_board` |
