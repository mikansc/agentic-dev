# Data Model: Descrição do Projeto no Header

Nenhuma entidade, coluna ou migração nova.

## Project (existente, `frontend/src/types/api.ts`)

| Campo | Tipo | Uso nesta entrega |
|-------|------|-------------------|
| `name` | `string` | Título do header (inalterado) |
| `description` | `string \| null` | **Novo no header**: exibida abaixo do nome quando `description?.trim()` não é vazio |
| `repo_url` | `string` | **Removido do header**; continua em Configurações |

### Regras de exibição

- `null`, `""` ou só espaços → o header mostra só o nome, sem elemento de descrição no DOM.
- Qualquer outro valor → exibido como texto simples, com as quebras de linha preservadas.

### Fonte e atualização

- Lido de `GET /projects/{id}` via `queryKeys.project(id)`.
- Atualizado por `PATCH /projects/{id}` (Configurações). O `onSuccess` grava a resposta no mesmo cache, e o header re-renderiza.
