# ADR-0008: Endpoint MCP remoto na própria instância

**Status**: Accepted | **Date**: 2026-10-25 | **Feature**: [011-remote-mcp-endpoint](spec.md)

## Context

O servidor MCP da feature 010 ([ADR-0007](../010-agentic-dev-mcp-server/adr-0007-personal-access-tokens.md))
roda só por stdio na máquina do desenvolvedor. Agentes em servidores e clientes que só aceitam uma URL não
conseguem usá-lo. A constituição pede ADR para mudanças estruturais de autenticação.

## Decision

1. **Onde**: rota `/mcp` (e `/mcp/`) no backend FastAPI existente, no mesmo processo e deploy. Pode ser
   desligada por `AGENTIC_MCP_HTTP_ENABLED` (padrão ligado). Detalhes em [research.md](research.md) R1 e R7.
2. **Transporte**: MCP Streamable HTTP em modo **stateless** com respostas JSON. Não há sessão em memória nem
   SSE (R2).
3. **Reuso**: as mesmas 36 tools do pacote `agentic_mcp`. O backend passa a depender dele, e as tools chamam
   `/api/v1` em processo via `httpx.ASGITransport`, com o token da requisição (R3, R4, R8).
4. **Autenticação**: `/mcp` aceita **só** `Bearer agd_pat_…`; Basic e o modo local não valem. A falha
   responde 401 com `WWW-Authenticate: Bearer`. O escopo `read`/`write` não é checado em `/mcp`: continua
   aplicado pela API na chamada interna, um único ponto de verdade (R5).
5. **Host**: a proteção contra DNS rebinding do SDK é configurada por `AGENTIC_MCP_ALLOWED_HOSTS` e fica
   desligada quando a lista está vazia, porque todo acesso exige Bearer (R6).

## Consequences

- O mesmo token pessoal passa a valer pela internet num segundo caminho. Revogação, validade e escopo seguem
  iguais.
- Cada chamada valida o token duas vezes (duas consultas por índice); `last_used_at` continua limitado a uma
  escrita por minuto.
- O isolamento entre usuários depende da propagação de `contextvars` pelo SDK `mcp`. Há um teste de
  concorrência na suíte, e o plano B está em R4.
- O `mcp` 2.3.0 traz o `httpx2`, e com ele instalado o `TestClient` do Starlette 1.9 passa a usá-lo. Os testes
  do backend que anotam `Response` importam de `httpx2`, agora uma dev-dependency explícita do backend.
- O pacote `agentic_mcp` ganhou o marcador `py.typed`, para o mypy do backend checar os imports dele.
- **Fora do escopo**: OAuth 2.1 (necessário para os conectores de claude.ai e ChatGPT; entra depois pelo
  `token_verifier` do `MCPServer` e pelo `resource_metadata` no `WWW-Authenticate`), rate limit e SSE.
