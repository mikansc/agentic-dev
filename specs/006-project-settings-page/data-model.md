# Data Model: Página de Configurações do Projeto

Nenhuma tabela ou coluna nova. Esta feature passa a editar campos existentes da entidade `Project` e introduz um estado de formulário só no frontend.

## Project (existente — `backend/app/models/project.py`)

| Campo | Tipo | Nesta feature | Regras |
|---|---|---|---|
| `id` | UUID | identifica o projeto na URL | — |
| `name` | `String(200)`, não nulo | **editável** | obrigatório; espaços das pontas removidos; 1–200 caracteres após o strip; `null` rejeitado |
| `description` | `Text`, nulo | **editável** | opcional; em branco (vazio ou só espaços) é gravado como `null`; demais textos preservados, incluindo quebras de linha |
| `repo_url` | `String(500)` | **somente leitura** na página | não enviado pelo formulário |
| `default_branch` | `String(200)` | não exibido | não enviado pelo formulário |
| `updated_at` | timestamp | atualizado ao salvar | — |
| tokens do runner | relação | não exibidos | não alterados |

**Concorrência**: vale a última gravação; não há controle de versão.

## ProjectUpdate (schema existente — `backend/app/schemas/project.py`)

Payload parcial (`exclude_unset`). Mudanças de validação descritas em [contracts/project-update-api.md](contracts/project-update-api.md). O formulário envia sempre exatamente:

```json
{ "name": "<nome sem espaços nas pontas>", "description": "<texto>" | null }
```

## SettingsFormState (frontend, local ao `ProjectSettingsForm`)

| Campo | Origem inicial | Observação |
|---|---|---|
| `name` | `project.name` | texto como digitado |
| `description` | `project.description ?? ''` | texto como digitado |
| `saved` | `false` | `true` depois de um salvamento bem-sucedido; volta a `false` na próxima edição |

**Derivados**:

- `normalizedName = name.trim()`
- `normalizedDescription = description.trim() === '' ? null : description`
- `nameError`: "Informe o nome do projeto." se `normalizedName === ''`; "Use no máximo 200 caracteres." se `normalizedName.length > 200`
- `dirty = normalizedName !== project.name || normalizedDescription !== (project.description ?? null)`
- `canSave = dirty && !nameError && !mutation.isPending`
- `canDiscard = dirty && !mutation.isPending`

**Transições**:

```text
pristine ──edição──▶ dirty ──Salvar──▶ saving ──200──▶ pristine (saved = true, valores = resposta)
   ▲                  │                   │
   └──Descartar───────┘                   └──erro──▶ dirty (mensagem de erro, valores mantidos)
```

## Cache do React Query afetado

| Chave | Ação após salvar | Consumidores |
|---|---|---|
| `['project', id]` | `setQueryData(updated)` | `ProjectLayout` (cabeçalho), `ShellContext` → navbar e botão de status, páginas |
| `['projects']` | substituir o item e invalidar | seletor de projeto, recentes, modal de todos os projetos |
