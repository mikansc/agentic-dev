# Data Model: Servidor MCP do Agentic Dev

**Feature**: [spec.md](spec.md) | **Research**: [research.md](research.md)

A feature cria **uma** tabela (`personal_access_tokens`, migração `0006`, [ADR-0007](adr-0007-personal-access-tokens.md)).
As entidades existentes (Projeto, Entrega, Fase, Card, Execução, Agente, Pipeline, Configurações globais)
continuam como estão. O MCP só as lê e altera pela API REST.

---

## PersonalAccessToken (nova tabela `personal_access_tokens`)

| Campo | Tipo | Regras |
|---|---|---|
| `id` | UUID PK | `uuid4` |
| `owner_username` | VARCHAR(200) NOT NULL, indexado | Login do usuário que gerou o token (`CurrentUser.username`). |
| `name` | VARCHAR(100) NOT NULL | 1–100 caracteres, sem espaços nas pontas, único entre os tokens **ativos** do mesmo dono (validado no service; caso contrário, `conflict`). |
| `scope` | VARCHAR(32) (`str_enum`) | `read` \| `write`. |
| `token_hash` | CHAR(64) NOT NULL, UNIQUE | SHA-256 hex do valor (`hash_token`). O valor nunca é armazenado. |
| `token_prefix` | VARCHAR(20) NOT NULL | `agd_pat_` + 6 primeiros caracteres aleatórios, para o usuário reconhecer o token. |
| `created_at` / `updated_at` | TIMESTAMPTZ | Mixin `Timestamps`. |
| `expires_at` | TIMESTAMPTZ NULL | `created_at + 30 d` ou `+ 90 d`; `NULL` = sem expiração. |
| `last_used_at` | TIMESTAMPTZ NULL | Atualizado por requisição autenticada com o token, no máximo 1×/min. |
| `revoked_at` | TIMESTAMPTZ NULL | Preenchido na revogação; nunca volta a `NULL`. |

**Estado derivado** (não armazenado; calculado no schema de leitura):

```text
revoked_at != NULL                       → revoked
expires_at != NULL and expires_at <= now → expired
caso contrário                           → active
```

```text
        gerar (POST /tokens)
               │
               ▼
           ┌────────┐   revogar (DELETE)    ┌─────────┐
           │ active │ ────────────────────► │ revoked │
           └────────┘                       └─────────┘
               │ expires_at <= now               ▲
               ▼                                 │ revogar (permitido; registra revoked_at)
           ┌─────────┐ ──────────────────────────┘
           │ expired │
           └─────────┘
```

Só `active` autentica. `expired` e `revoked` são recusados com 401 `unauthenticated` (FR-016, FR-019).

**Validações (Pydantic, `extra="forbid"`)**

- `PersonalTokenCreate`: `name: str` (1–100, strip), `scope: Literal["read", "write"]`,
  `expires_in_days: Literal[30, 90] | None = 30`.
- `PersonalTokenRead`: `id, name, scope, token_prefix, created_at, expires_at, last_used_at, revoked_at, state`.
  Não tem `token_hash` nem o valor.
- `PersonalTokenIssued(PersonalTokenRead)`: + `token: str` (valor em texto, só na resposta do POST).

**Índices**: `UNIQUE(token_hash)` (busca a cada requisição) e `INDEX(owner_username)` (listagem).

**Relacionamentos**: nenhum FK. O dono é um login, não uma linha de tabela (não existe tabela de usuários).

---

## Contexto de autenticação (em memória, por requisição)

`request.state`, preenchido pelo `AuthMiddleware`:

| Campo | Valores | Uso |
|---|---|---|
| `username` | login | `CurrentUser.username` (já existente). |
| `auth_method` | `basic` \| `local` \| `token` | Exposto em `GET /me`. |
| `token_scope` | `read` \| `write` \| ausente | Exposto em `GET /me`. Aplicado pelo middleware (método HTTP). |

`CurrentUser` passa a ter `auth_method: str = "basic"` e `token_scope: str | None = None`.
`MeRead` ganha `auth_method` e `token_scope`, que só servem para exibição. As permissões continuam vindo de
`permissions_for(user)`, que depende apenas de `username`.

---

## Entidades do MCP (sem persistência)

### Operação MCP (Tool)

Definida em código no pacote `agentic_mcp`. Catálogo em [contracts/mcp-tools.md](contracts/mcp-tools.md).

| Atributo | Regra |
|---|---|
| `name` | `snake_case` em inglês, único. |
| `description` | Português. Diz o que faz, quando usar e o que devolve (FR-002). |
| parâmetros | Cada um com tipo e `description`. IDs são UUID em texto. |
| `annotations.readOnlyHint` | `true` nas leituras. Com token `read`, as escritas são recusadas pela API (`token_read_only`). |
| `annotations.destructiveHint` | `true` em `delete_agent` e `archive_delivery`. |

### Sessão MCP

O processo `agentic-mcp` iniciado pelo cliente. Lê `AGENTIC_MCP_URL`, `AGENTIC_MCP_TOKEN` e
`AGENTIC_MCP_TIMEOUT` na inicialização e mantém um `httpx.AsyncClient` com
`Authorization: Bearer <token>`. Termina quando o cliente fecha o stdin. Não guarda estado entre chamadas,
porque cada operação lê o estado atual da API.

### Resultado paginado (forma comum das listas)

```json
{ "items": [ ... ], "total": 137, "offset": 0, "limit": 50, "next_offset": 50 }
```

`next_offset = null` quando `offset + len(items) >= total`. `limit` ∈ [1, 200] (logs: [1, 2000]).

### Erro de operação

```text
<categoria>: <mensagem do backend ou do MCP>
{"categoria": "...", "code": "<code do backend>", "status": 409, "detalhes": {...}}
```

`categoria` ∈ `nao_encontrado | validacao | conflito | sem_permissao | nao_autenticado | indisponivel`
(research R9). Em `validacao`, `detalhes.campos = [{"campo": "name", "regra": "..."}]`.
