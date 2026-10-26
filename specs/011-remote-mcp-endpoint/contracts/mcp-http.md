# Contrato: endpoint MCP remoto (`/mcp`)

**Feature**: [spec.md](../spec.md) | Transporte: MCP **Streamable HTTP**, modo stateless, respostas JSON.

As operações (nomes, parâmetros, descrições, annotations, instruções, paginação, truncamento, erros) são
**exatamente** as de [`010/contracts/mcp-tools.md`](../../010-agentic-dev-mcp-server/contracts/mcp-tools.md).
Este contrato cobre só o transporte e a autenticação.

## Endereço

| Caminho | Métodos | Observação |
|---|---|---|
| `/mcp` | `POST` | ponto principal |
| `/mcp/` | `POST` | mesmo comportamento, **sem** redirect |
| `/mcp`, `/mcp/` | `GET` | **405** (rota só aceita POST): não há stream de notificações do servidor |
| `/mcp`, `/mcp/` | `DELETE` | **405**: não há sessão a encerrar (stateless) |

Como o `AuthMiddleware` roda antes do roteamento, um `GET` ou `DELETE` sem Bearer válido recebe 401, não 405.

## Requisição

```http
POST /mcp HTTP/1.1
Host: sua-instancia.onrender.com
Authorization: Bearer agd_pat_…
Content-Type: application/json
Accept: application/json, text/event-stream
MCP-Protocol-Version: 2025-06-18      (opcional)

{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"get_current_user","arguments":{}}}
```

## Respostas

| Situação | Status | Corpo / cabeçalhos |
|---|---|---|
| JSON-RPC atendido (inclusive tool com `isError: true`, ex.: `sem_permissao`, `conflito`) | 200 | `Content-Type: application/json`; corpo JSON-RPC `result`. **Sem** `Mcp-Session-Id` |
| Notificação JSON-RPC (sem `id`) | 202 | vazio |
| Corpo que não é JSON-RPC válido | 400 | JSON-RPC `error` (`-32700`/`-32600`), sem detalhes internos |
| Sem `Authorization: Bearer`, com Basic, Bearer vazio | 401 | `{"detail":"Invalid or expired access token","code":"unauthenticated"}` + `WWW-Authenticate: Bearer realm="Agentic Dev MCP"` |
| Bearer desconhecido, expirado ou revogado | 401 | idem |
| `Host` fora de `AGENTIC_MCP_ALLOWED_HOSTS` (quando a lista não é vazia) | 421 | resposta do SDK |
| `AGENTIC_MCP_HTTP_ENABLED=false` | 404 | `{"detail":"Not Found"}`, antes de qualquer autenticação |

## Escopo e permissões dentro de `tools/call`

O endpoint **não** recusa por escopo. Toda tool chama `/api/v1` em processo com o mesmo token, e a recusa
chega como resultado de tool com `isError: true`, texto idêntico ao do servidor stdio:

| Caso | Texto da tool |
|---|---|
| token `read` em tool de escrita | `sem_permissao: This access token is read-only` + JSON com `code: "token_read_only"`, `status: 403` |
| dono sem permissão (ex.: admin) | `sem_permissao: …` com o código da API |
| token revogado entre o `/mcp` e a chamada interna | `nao_autenticado: …` |

## Garantias

- Cada chamada roda como o dono do Bearer **daquela** requisição; chamadas simultâneas de usuários diferentes
  nunca se misturam.
- O token nunca aparece em respostas nem em logs.
- `last_used_at` do token é atualizado como em qualquer chamada à API.

## Configuração do cliente

```bash
claude mcp add --transport http agentic-dev https://sua-instancia.onrender.com/mcp \
  --header "Authorization: Bearer agd_pat_..."
```

```json
{
  "mcpServers": {
    "agentic-dev": {
      "type": "http",
      "url": "https://sua-instancia.onrender.com/mcp",
      "headers": { "Authorization": "Bearer agd_pat_..." }
    }
  }
}
```

(Cursor usa o mesmo objeto, sem `type`.)
