# Contract: `PATCH /api/v1/projects/{project_id}`

O endpoint já existe. Este contrato fixa o comportamento usado pela página de Configurações e a validação endurecida (research R4). As mesmas regras de `name` e `description` valem para `POST /api/v1/projects`.

## Request

`Content-Type: application/json`. Todos os campos são opcionais; só os enviados são alterados. Campos desconhecidos → 422 (`extra="forbid"`, já existente).

| Campo | Tipo | Regra |
|---|---|---|
| `name` | string | espaços das pontas removidos; vazio após o strip → 422; > 200 caracteres → 422; `null` → 422 |
| `description` | string \| null | vazio ou só espaços → gravado como `null`; demais valores gravados como enviados |
| `repo_url` | string | inalterado (não usado pela página) |
| `default_branch` | string | inalterado (não usado pela página) |

Payload enviado pela página:

```json
{ "name": "Plataforma Agentic", "description": "Orquestra agentes\nem pipelines." }
```

## Responses

| Status | Quando | Corpo |
|---|---|---|
| 200 | sucesso | `ProjectRead` com os valores gravados (`name` sem espaços nas pontas, `description` normalizada) |
| 404 | projeto inexistente | `{ "detail": …, "code": "not_found" }` (comportamento existente) |
| 422 | validação | formato padrão do FastAPI (`detail: [{ msg, loc, … }]`), exibido pelo `errorMessage()` do frontend |

## Testes pytest obrigatórios (`backend/tests/test_projects.py`)

1. `PATCH` com `{"name": "  Novo nome  "}` → 200, `name == "Novo nome"`.
2. `PATCH` com `{"name": "   "}` → 422; o nome gravado não muda.
3. `PATCH` com `{"name": null}` → 422 (hoje resultaria em erro 500).
4. `PATCH` com `{"name": "x" * 201}` → 422.
5. `PATCH` com `{"description": ""}` e com `{"description": "   "}` → 200, `description is None`.
6. `PATCH` com `{"description": "linha 1\nlinha 2"}` → 200, valor preservado.
7. `PATCH` com `{"name": "A", "description": "B"}` → `repo_url`, `default_branch` e `runner_token_prefix` iguais aos de antes (SC-005).
8. `POST /projects` com `name` só de espaços → 422; com `description: "  "` → `description is None`.
