# Data Model: Endpoint MCP remoto do Agentic Dev

**Feature**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md) | **Date**: 2026-10-25

**Nenhuma mudança de schema.** Sem migração e sem tabela nova. A feature reaproveita a tabela
`personal_access_tokens` da 010 ([data-model da 010](../010-agentic-dev-mcp-server/data-model.md)) sem alterar
campos, estados nem regras de validação.

## PersonalAccessToken (existente, sem mudanças)

| Aspecto | Uso nesta feature |
|---|---|
| `token_hash` | buscado a cada requisição a `/mcp` e de novo na chamada interna a `/api/v1` (R3) |
| `scope` (`read`/`write`) | aplicado **só** na chamada interna: `read` + método de escrita → 403 `token_read_only` |
| `expires_at` / `revoked_at` | expirado ou revogado → 401 em `/mcp` na requisição seguinte (FR-010) |
| `last_used_at` | atualizado como hoje (no máximo uma vez por minuto), qualquer que seja o caminho (FR-011) |
| `owner_username` | identidade de cada chamada (FR-008) |

## Contexto de autenticação (em memória, por requisição)

O mesmo `scope["state"]` da 010 (`username`, `auth_method="token"`, `token_scope`) é preenchido em `/mcp`.
Novo nesta feature:

- **`current_token`** (`ContextVar[str | None]`, módulo `agentic_mcp.http`): o valor bruto do Bearer da
  requisição a `/mcp`. É definido pelo wrapper ASGI depois que o `AuthMiddleware` validou o token, lido pelo
  `ApiClient` ao montar a chamada interna e restaurado (`reset`) ao fim da requisição. Nunca é logado nem
  devolvido.

## Chamada MCP remota (sem persistência)

| Campo | Origem |
|---|---|
| Método JSON-RPC | corpo do POST (`initialize`, `tools/list`, `tools/call`, `ping`…) |
| Token | cabeçalho `Authorization: Bearer agd_pat_…` |
| Versão do protocolo | cabeçalho `MCP-Protocol-Version` ou o padrão do SDK |

Ciclo de vida: começa e termina no mesmo POST (stateless, R2). Não há `Mcp-Session-Id` nem estado entre
chamadas.

## Configuração (novas settings, prefixo `AGENTIC_`)

| Setting | Tipo | Padrão | Efeito |
|---|---|---|---|
| `mcp_http_enabled` | bool | `true` | registra `/mcp`; desligada → 404 em `/mcp*` (FR-016) |
| `mcp_allowed_hosts` | list[str] | `[]` | vazio → proteção de Host do SDK desligada; preenchido → só esses hosts (R6, FR-018) |
