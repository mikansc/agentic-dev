# Data Model: Login via GitHub

**Feature**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md) | **Date**: 2026-10-26

Migração **0007_users_and_github_login**. Tabelas novas: `users`, `sessions`, `github_authorizations`,
`audit_events`. Alteradas: `personal_access_tokens`, `deliveries`, `delivery_archive_events`,
`delivery_deletions`. Todas as PKs são UUID (`UUIDPrimaryKey`) e as datas são `timestamptz`, como no resto do
schema.

---

## User (`users`) — novo

| Campo | Tipo | Regras |
|---|---|---|
| `id` | UUID | PK |
| `email` | str(320) | único; gravado normalizado (`strip().lower()`); editável só com `status = pending` (FR-019a) |
| `github_id` | bigint, nulo | único; preenchido no 1º login e nunca mais alterado |
| `github_login` | str(100), nulo | atualizado a cada login |
| `name` | str(200), nulo | idem |
| `avatar_url` | str(500), nulo | idem |
| `role` | enum `admin` \| `member` | |
| `status` | enum `pending` \| `active` \| `disabled` | ver transições |
| `is_root` | bool | no máximo uma linha `true` (índice único parcial); root não muda `role` nem vira `disabled` |
| `invited_by_id` | UUID, nulo | FK `users`; nulo para o root |
| `created_at` / `updated_at` | timestamptz | `Timestamps` |
| `last_login_at` | timestamptz, nulo | |

**Transições de status**

```text
pending ──(1º login com email verificado)──▶ active
pending ──(admin desativa)──▶ disabled
active  ──(admin desativa)──▶ disabled     # apaga sessões, revoga PATs, apaga github_authorization
disabled ──(admin reativa)──▶ active  se github_id não é nulo
disabled ──(admin reativa)──▶ pending se github_id é nulo
```

Proibido: desativar o root; mudar o `role` do root; um admin desativar a si mesmo (FR-006, FR-023).

**Permissões** (`permissions_for`): `admin` → `delivery.delete`, `settings.manage`, `users.manage`;
`member` → nenhuma.

---

## Session (`sessions`) — novo

| Campo | Tipo | Regras |
|---|---|---|
| `id` | UUID | PK |
| `user_id` | UUID | FK `users`, `ON DELETE CASCADE`, indexado |
| `token_hash` | str(64) | único; SHA-256 do valor do cookie `agd_session` |
| `created_at` | timestamptz | |
| `last_seen_at` | timestamptz | gravado no máximo 1×/min |
| `expires_at` | timestamptz | `last_seen_at + 14 dias`; expirada = inválida |
| `user_agent` | str(300), nulo | só informativo |

Válida quando `expires_at > now()` **e** o usuário está `active`. Logout e desativação apagam as linhas.
Sessões expiradas são apagadas oportunisticamente no login do mesmo usuário.

---

## GitHubAuthorization (`github_authorizations`) — novo

| Campo | Tipo | Regras |
|---|---|---|
| `user_id` | UUID | PK e FK `users` (`ON DELETE CASCADE`) |
| `access_token_enc` | text | Fernet |
| `access_expires_at` | timestamptz | |
| `refresh_token_enc` | text | Fernet |
| `refresh_expires_at` | timestamptz | |
| `updated_at` | timestamptz | |

Gravada (upsert) a cada login e a cada refresh; apagada em refresh falho e na desativação. Nunca é
devolvida pela API nem aparece em log.

---

## AuditEvent (`audit_events`) — novo

| Campo | Tipo | Regras |
|---|---|---|
| `id` | UUID | PK |
| `created_at` | timestamptz | indexado (ordenação desc) |
| `type` | enum | `login`, `login_refused`, `logout`, `account_linked`, `user_created`, `email_changed`, `role_changed`, `user_disabled`, `user_reactivated`, `root_created` |
| `actor_id` | UUID, nulo | FK `users`; nulo = sistema (ex.: `root_created`) ou login recusado |
| `target_id` | UUID, nulo | FK `users` |
| `github_login` | str(100), nulo | conta tentada (recusas) |
| `reason` | str(50), nulo | código da recusa (`email_not_authorized`, `user_disabled`, `github_account_mismatch`, `multiple_matches`, `state_invalid`, `github_error`) |
| `details` | JSON | ex.: `{"from": "member", "to": "admin"}`, `{"from": "a@x", "to": "b@x"}` |

Só inserção; não há update nem delete. Mantido indefinidamente.

---

## PersonalAccessToken (`personal_access_tokens`) — alterado

- Remove `owner_username`; adiciona `owner_id` UUID **não nulo**, FK `users`, indexado.
- A migração apaga as linhas existentes antes da troca (research R11, FR-034).
- Regras de escopo, validade e revogação inalteradas. A autenticação passa a exigir `users.status = active`.

---

## Autoria em entregas — alterado

| Tabela | Texto (mantido) | Coluna nova |
|---|---|---|
| `deliveries` | `archived_by` | `archived_by_id` UUID nulo, FK `users` |
| `delivery_archive_events` | `actor` | `actor_id` UUID nulo, FK `users` |
| `delivery_deletions` | `deleted_by` | `deleted_by_id` UUID nulo, FK `users` |

Linhas anteriores à migração ficam com o id nulo → exibidas como `"<texto> (legado)"`. A constraint atual de
`deliveries` (arquivada ⇔ `archived_by` não nulo) continua valendo sobre o texto.

---

## Identidade em memória (`CurrentUser`)

`CurrentUser(id, github_login, name, avatar_url, email, role, is_root, auth_method: "session" | "token",
token_scope)`. `username` continua existindo como propriedade (= `github_login`) para o código de
preferências do frontend e logs. `AuthMethod` perde `basic` e `local`.
