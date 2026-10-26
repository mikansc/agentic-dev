# Contrato: tokens de acesso pessoal e autenticação por token

**Base**: `/api/v1` | **Formato de erro**: `{"detail": str, "code": str, ...}` (igual aos `DomainError`)

---

## Autenticação por token (`AuthMiddleware`)

| Requisição | Resultado |
|---|---|
| `Authorization: Bearer agd_pat_…` válido, ativo, em `/api/v1/*` (exceto `/api/v1/tokens*`) | Segue como o usuário dono (`state.username = owner_username`, `auth_method = "token"`). |
| Token desconhecido, revogado ou expirado | **401** `{"detail": "Invalid or expired access token", "code": "unauthenticated"}`. |
| Token `read` + método diferente de `GET`/`HEAD`/`OPTIONS` | **403** `{"detail": "This access token is read-only", "code": "token_read_only"}`. Nada é alterado. |
| Bearer em `/api/v1/tokens*`, `/ws/clients`, rotas da SPA ou qualquer caminho fora de `/api/v1` | **401** `unauthenticated` (FR-017). |
| Sem `Authorization` / com `Basic` | Comportamento atual, sem mudança. |
| `/health`, `/ws/runners` | Isentos, como hoje. |

- O 401 de token **não** envia `WWW-Authenticate: Basic`, para o navegador não abrir o diálogo de login.
- Permissões (`delivery.delete`, `settings.manage`) continuam vindo de `permissions_for(user)`: um token de um
  administrador tem as permissões de administrador, e um token de outro usuário não tem.
- `last_used_at` é gravado quando está nulo ou tem mais de 60 s.

### `GET /me` (alterado)

Ganha os campos `auth_method: "basic" | "local" | "token"` e `token_scope: "read" | "write" | null`.

---

## `GET /tokens`

Tokens do usuário atual (de todos os estados), do mais recente para o mais antigo.

**200**
```json
[
  {
    "id": "6b1e…",
    "name": "Claude Code - notebook",
    "scope": "write",
    "token_prefix": "agd_pat_Xk3f9Q",
    "created_at": "2026-10-25T12:00:00Z",
    "expires_at": "2026-11-24T12:00:00Z",
    "last_used_at": "2026-10-25T12:05:10Z",
    "revoked_at": null,
    "state": "active"
  }
]
```

## `POST /tokens`

**Body**
```json
{ "name": "Claude Code - notebook", "scope": "read", "expires_in_days": 30 }
```
`scope` ∈ `read|write` (obrigatório); `expires_in_days` ∈ `30|90|null`, padrão `30`; `extra="forbid"`.

**201**: `PersonalTokenRead` + `"token": "agd_pat_…"`. O valor só aparece nesta resposta.

| Erro | Quando |
|---|---|
| 422 `validation_error` | nome vazio ou com mais de 100 caracteres; escopo ou validade fora das opções |
| 409 `conflict` | já existe um token **ativo** com o mesmo nome para este usuário |

## `DELETE /tokens/{id}`

Revoga (`revoked_at = now`). A partir da requisição seguinte, o token já não funciona.

| Status | Quando |
|---|---|
| 204 | revogado (ou já estava revogado: idempotente) |
| 404 `not_found` | não existe **ou** pertence a outro usuário (não revela a existência) |

---

## Testes pytest

`tests/test_personal_tokens.py`
- Criar com cada escopo e validade (30, 90, `null`) → `expires_at` correto; o valor começa com `agd_pat_`; o
  banco guarda só o hash.
- `GET` não devolve o valor nem o hash; lista apenas os tokens do usuário atual.
- Nome duplicado entre tokens ativos → 409; o mesmo nome depois de revogar → 201.
- `DELETE` de token de outro usuário → 404; `DELETE` repetido → 204.

`tests/test_token_auth.py`
- Bearer válido → 200 em `GET /api/v1/projects`; `GET /me` mostra `auth_method="token"` e o escopo.
- Bearer revogado, expirado (relógio avançado), desconhecido ou mal formado → 401 `unauthenticated`, sem dados.
- Token `read`: `GET` funciona; `POST /projects/{id}/deliveries/{d}/stages/{p}/approve` → 403
  `token_read_only`, e a fase continua não aprovada.
- Token `write` de não-admin: `PUT /settings` → 403 `forbidden`; de admin → 200.
- Bearer em `/api/v1/tokens`, `/ws/clients` e `/` → 401.
- Com basic auth configurado: Basic continua funcionando e Bearer funciona sem Basic.
- `last_used_at` é preenchido e não é regravado em menos de 60 s.

`tests/test_migrations.py`: `upgrade` → `0006` cria `personal_access_tokens` com os índices; `downgrade` remove.
