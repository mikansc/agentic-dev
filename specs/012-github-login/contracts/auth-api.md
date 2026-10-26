# Contrato: autenticação (login, sessão, `/me`)

**Feature**: [../spec.md](../spec.md) | Research: R1–R5, R9

Erros seguem o formato atual: `{"detail": "...", "code": "..."}`.

## `GET /api/v1/auth/github/login`

Público. Inicia o fluxo OAuth.

| Query | Regras |
|---|---|
| `next` | opcional; caminho relativo (`/…`, sem `//` nem esquema). Inválido → `/` |

**302** para `https://github.com/login/oauth/authorize?...` com `client_id`, `redirect_uri`
(`<PUBLIC_URL>/api/v1/auth/github/callback`), `state`, `code_challenge`, `code_challenge_method=S256`.
Define o cookie `agd_oauth` (cifrado, `HttpOnly`, `SameSite=Lax`, `Path=/api/v1/auth/github`, `Max-Age=600`).

## `GET /api/v1/auth/github/callback`

Público. Sempre apaga `agd_oauth`. Sempre responde **302**:

| Situação | Destino | Auditoria |
|---|---|---|
| sucesso | `next` do cookie; define `agd_session` | `login` (+ `account_linked` no 1º vínculo) |
| `error=access_denied` (usuário cancelou) | `/login?error=cancelled` | — |
| cookie ausente/expirado, `state` diferente | `/login?error=state_invalid` | `login_refused` |
| falha ao falar com o GitHub | `/login?error=github_error` | `login_refused` |
| nenhum email verificado autorizado | `/login?error=email_not_authorized` | `login_refused` |
| usuário desativado | `/login?error=user_disabled` | `login_refused` |
| email já vinculado a outra conta GitHub | `/login?error=github_account_mismatch` | `login_refused` |
| mais de um cadastro pendente casa | `/login?error=multiple_matches` | `login_refused` |

Cookie `agd_session`: valor aleatório opaco; `HttpOnly`; `SameSite=Lax`; `Path=/`; `Secure` se `PUBLIC_URL` é
https; `Max-Age` = 14 dias (renovado junto com `expires_at`, no máximo 1×/min).

Mensagens exibidas pelo frontend para cada `error` estão em [ui.md](ui.md).

## `POST /api/v1/auth/logout`

Exige sessão e `Origin` permitido. Apaga a sessão, limpa o cookie, registra `logout`. **204**. Sem sessão
válida → **204** também (idempotente).

## Regras gerais de autenticação (AuthMiddleware)

| Caso | Resposta |
|---|---|
| `/api/v1/*` sem sessão nem Bearer | **401** `unauthenticated` (sem `WWW-Authenticate: Basic`) |
| sessão expirada, inexistente ou de usuário não `active` | **401** `unauthenticated` (cookie é limpo) |
| PAT de usuário desativado | **401** `unauthenticated` (PATs já foram revogados na desativação; checagem é defesa extra) |
| sessão + método de escrita + `Origin` ausente/não permitido | **403** `origin_not_allowed` |
| `/api/v1/tokens*` com Bearer | **401** `unauthenticated` (inalterado) |
| `/ws/clients` sem sessão ou com `Origin` não permitido | fechamento `1008` antes do accept |
| `/mcp*` | inalterado (só Bearer PAT) |
| `/ws/runners`, `/health` | inalterados |

Origens permitidas = origem de `AGENTIC_PUBLIC_URL` ∪ `AGENTIC_CORS_ORIGINS`.

## `GET /api/v1/me` (alterado)

```json
{
  "id": "5d0c…",
  "username": "octocat",
  "github_login": "octocat",
  "name": "Mona Lisa",
  "email": "mona@example.com",
  "avatar_url": "https://avatars.githubusercontent.com/u/1?v=4",
  "role": "admin",
  "is_root": true,
  "is_admin": true,
  "permissions": ["delivery.delete", "settings.manage", "users.manage"],
  "auth_method": "session",
  "token_scope": null
}
```

`auth_method`: `session` | `token` (`basic` e `local` deixam de existir). `username` é mantido como sinônimo de
`github_login` para não quebrar clientes atuais (frontend e a tool MCP `get_current_user`).
