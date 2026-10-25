# Data Model: Configuração Global do Aplicativo

**Feature**: [spec.md](spec.md) | **Research**: [research.md](research.md) | **ADR**: [adr-0006](adr-0006-global-app-settings.md)

## AppSettings (nova tabela `app_settings`)

Conjunto único de configurações da instância (FR-009). Sempre existe exatamente uma linha, `id = 1`.

| Coluna | Tipo | Nulo | Padrão | Regra |
|---|---|---|---|---|
| `id` | `SMALLINT` PK | não | `1` | `CHECK (id = 1)` |
| `instance_name` | `VARCHAR(60)` | sim | `NULL` | `NULL` = usar `AGENTIC_APP_NAME` (R2). Quando preenchido: sem espaços nas pontas, 1–60 caracteres. |
| `new_project_auto_advance` | `JSONB` (`JSON` fora do PostgreSQL) | não | `{}` | Objeto `{coluna: bool}`; chaves ausentes valem `false` (R3). |
| `created_at`, `updated_at` | `Timestamps` (mixin existente) | não | agora | Técnicos; **não** são exibidos nem usados como histórico (Clarifications). |

- Sem autor da alteração e sem histórico (Clarifications).
- Sem relacionamento com `projects`: o projeto lê os valores só no momento da criação.

### Valor em vigor (o que a API devolve)

```text
instance_name_efetivo = app_settings.instance_name ?? settings.app_name   # AGENTIC_APP_NAME
auto_advance_efetivo[c] = bool(app_settings.new_project_auto_advance.get(c, False))
    para c em KanbanColumn com c.next() is not None   # backlog, todo, doing, review, staging
```

Se a linha não existir (banco criado fora das migrações, como em testes com `create_all`), o serviço a cria com os padrões na primeira leitura.

### Validação de escrita (`AppSettingsUpdate`, Pydantic v2 estrito)

| Campo | Regra | Erro |
|---|---|---|
| `instance_name` | `str`; `strip()`; 1–60 caracteres após o strip | 422, `loc: ["body", "instance_name"]` |
| `new_project_auto_advance` | objeto com **exatamente** as 5 colunas avançáveis, valores `bool` estritos | 422, `loc: ["body", "new_project_auto_advance", ...]` |

Campos extras no corpo → 422 (`extra="forbid"`).

### Transições

```text
(migração 0005) ──► padrões: instance_name=NULL, auto_advance={}
padrões ──PUT──► valores explícitos            (última gravação vale)
qualquer ──POST /reset──► padrões               (instance_name volta a seguir o ambiente)
```

## Project (existente, comportamento alterado)

- Em `create_project`, cada `ColumnConfig` nasce com `auto_advance = auto_advance_efetivo.get(coluna, False)`; `production` é sempre `false`.
- Projetos existentes e `ColumnConfig` criadas depois sob demanda não são afetados (FR-012, SC-005).

## Permission (existente, novo membro)

- `Permission.SETTINGS_MANAGE = "settings.manage"`. Concedida a administradores pela regra atual de `permissions_for`.

## Frontend

### `AppSettings` (tipo em `types/api.ts`)

```ts
type AdvanceableColumn = Exclude<KanbanColumn, 'production'>;
interface AppSettings {
  instance_name: string;                                     // valor em vigor
  new_project_auto_advance: Record<AdvanceableColumn, boolean>;
}
type AppSettingsUpdate = AppSettings;
type Permission = 'delivery.delete' | 'settings.manage';
```

### `GlobalSettingsFormState` (estado local do formulário)

| Campo | Origem | Observação |
|---|---|---|
| `instanceName` | `settings.instance_name` | comparado com `trim()` no dirty check; enviado com `trim()` |
| `autoAdvance` | cópia de `settings.new_project_auto_advance` | um interruptor por coluna |
| `fieldErrors` | validação local ou `loc` do 422 | exibidos junto ao campo |
| `notice` | resultado de salvar/restaurar | `role="status"` (sucesso) ou `role="alert"` (erro) |

`dirty = instanceName.trim() !== saved.instance_name || alguma coluna difere`.
