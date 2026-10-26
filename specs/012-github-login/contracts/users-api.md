# Contrato: gestão de usuários e auditoria

**Feature**: [../spec.md](../spec.md) | Data model: [../data-model.md](../data-model.md)

Todas as rotas exigem a permissão `users.manage` (sem ela: **403** `forbidden` com
`permission: "users.manage"`, formato atual de `PermissionDeniedError`). Aceitam sessão ou PAT `write` (PAT
`read` só nos GETs).

## Representação

```json
{
  "id": "…",
  "email": "dev@example.com",
  "github_login": "dev",
  "name": "Dev",
  "avatar_url": "…",
  "role": "member",
  "status": "active",
  "is_root": false,
  "invited_by": {"id": "…", "github_login": "octocat", "email": "mona@example.com"},
  "created_at": "…",
  "last_login_at": "…"
}
```

## `GET /api/v1/users`

Lista todos os usuários, ordenados por `created_at` desc. Paginação no padrão das listas atuais
(`limit`, `offset`).

## `POST /api/v1/users`

Body: `{"email": "dev@example.com", "role": "member"}`. Email validado e normalizado.

- **201** usuário `pending`; evento `user_created`.
- **409** `conflict` (`field: "email"`) se o email já existe (qualquer status).

## `PATCH /api/v1/users/{id}`

Body parcial: `{"email"?: str, "role"?: "admin" | "member"}`.

| Caso | Resposta |
|---|---|
| `email` com usuário `pending` | **200**; evento `email_changed` |
| `email` com usuário não `pending` | **409** `email_locked` |
| `email` duplicado | **409** `conflict` (`field: "email"`) |
| `role` no root | **409** `root_protected` |
| `role` válido | **200**; evento `role_changed` |

## `POST /api/v1/users/{id}/deactivate`

- **200** usuário `disabled`. Na mesma transação: apaga sessões, revoga PATs (`revoked_at`), apaga a
  autorização GitHub; evento `user_disabled`. Idempotente.
- **409** `root_protected` (root) ou `self_deactivation` (o próprio usuário).

## `POST /api/v1/users/{id}/reactivate`

**200**; volta para `active` (se já vinculado) ou `pending` (se não). Evento `user_reactivated`. PATs revogados
continuam revogados.

## `GET /api/v1/audit-events`

Query: `limit` (padrão 50, máx. 200), `offset`, `user_id` opcional (eventos em que é ator ou alvo).
Ordenação `created_at` desc.

```json
{
  "items": [
    {
      "id": "…",
      "created_at": "…",
      "type": "login_refused",
      "actor": null,
      "target": null,
      "github_login": "stranger",
      "reason": "email_not_authorized",
      "details": {}
    }
  ],
  "next_offset": 50
}
```

## MCP

Nenhuma tool nova nesta entrega. `get_current_user` passa a devolver o formato novo de `/me`.
