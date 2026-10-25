# Contract: API de Configurações Globais

Base: `/api/v1`. Todas as rotas passam pelo basic auth quando ele está ligado (como as demais). Erros seguem o formato de `DomainError`: `{"detail", "code", ...}`.

## Corpo comum: `AppSettingsRead`

```json
{
  "instance_name": "Agentic Dev Control Plane",
  "new_project_auto_advance": {
    "backlog": false,
    "todo": false,
    "doing": false,
    "review": false,
    "staging": false
  }
}
```

- `instance_name` é sempre o **valor em vigor** (salvo na tela ou, se não houver, `AGENTIC_APP_NAME`).
- `new_project_auto_advance` tem sempre as 5 colunas que têm coluna seguinte; `production` nunca aparece.

## `GET /settings`

- **Permissão**: qualquer usuário autenticado.
- **200**: `AppSettingsRead`.

## `PUT /settings`

- **Permissão**: `settings.manage`. Sem ela → **403** `{"code": "forbidden", "permission": "settings.manage"}` e nada é gravado.
- **Corpo** (`AppSettingsUpdate`, estrito, `extra="forbid"`): mesmo formato de `AppSettingsRead`; os dois campos são obrigatórios.
- **Normalização**: `instance_name` sem espaços nas pontas.
- **200**: `AppSettingsRead` com os valores gravados.
- **422** (`validation_error`): `instance_name` vazio/só espaços/> 60 caracteres; coluna faltando, coluna desconhecida (incluindo `production`) ou valor não booleano em `new_project_auto_advance`; campo extra.
- Concorrência: última gravação vale.

## `POST /settings/reset`

- **Permissão**: `settings.manage` (403 como acima).
- **Corpo**: nenhum.
- **Efeito**: `instance_name` volta a seguir o ambiente (`NULL` no banco); todas as colunas voltam a `false`.
- **200**: `AppSettingsRead` com os padrões em vigor.

## `GET /me` (existente)

- `permissions` passa a incluir `"settings.manage"` para administradores.

## Efeito em `POST /projects` (existente)

- As `column_configs` do novo projeto nascem com `auto_advance` igual a `new_project_auto_advance` em vigor; `production` = `false`.
- Projetos existentes não mudam.

## Casos de teste pytest (`backend/tests/test_app_settings.py`)

1. `GET` num banco novo devolve o nome padrão e todas as colunas `false`.
2. `GET` com `AGENTIC_APP_NAME` alterado (sem valor salvo) devolve o nome do ambiente.
3. `PUT` como admin grava, devolve os valores e o `GET` seguinte os confirma; o nome salvo prevalece sobre o ambiente.
4. `PUT` com `"  Nome  "` grava `"Nome"`.
5. `PUT` com nome vazio, só espaços ou 61 caracteres → 422 com `loc` em `instance_name`.
6. `PUT` sem uma coluna, com `production`, com coluna desconhecida ou com `"true"` (string) → 422.
7. `PUT` e `reset` sem `settings.manage` (usuário comum; e lista de admins vazia) → 403, valores inalterados.
8. `GET` por usuário comum → 200.
9. `reset` como admin volta aos padrões e o nome volta a seguir o ambiente.
10. Criar projeto depois de ligar `todo` e `review` → `column_configs` de `todo`/`review` com `true`, demais (incluindo `production`) `false`; um projeto criado antes continua com tudo `false`.
11. `GET /me` de admin inclui `settings.manage`; de usuário comum, não.
12. Migração `0005` (em `test_migrations.py`): cria a tabela com a linha `id=1`, rejeita uma segunda linha e o downgrade remove a tabela.
