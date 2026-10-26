# ADR-0007: Tokens de acesso pessoal e servidor MCP local

**Status**: Accepted | **Date**: 2026-10-25 | **Feature**: [010-agentic-dev-mcp-server](spec.md)

## Context

A feature 010 cria um servidor MCP para que assistentes de IA operem o Agentic Dev em nome de um usuário.
Hoje a API só aceita o login da interface (HTTP basic auth, uma senha compartilhada) ou o token de projeto
do runner. Nenhum dos dois serve para um cliente pessoal, revogável e com escopo. A constituição exige ADR
para mudanças de schema.

## Decision

1. **Servidor MCP local** (`mcp-server/`, pacote `agentic_mcp`): processo stdio iniciado pelo cliente MCP na
   máquina do desenvolvedor, cliente fino da API REST `/api/v1`. Não acessa o banco, não abre portas e não
   duplica regras (Princípio I). Detalhes em [research.md](research.md) R1–R3.
2. **Schema** (migração `0006`): tabela `personal_access_tokens` (`owner_username`, `name`,
   `scope read|write`, `token_hash` SHA-256 único, `token_prefix`, `expires_at` opcional, `last_used_at`,
   `revoked_at`). O valor `agd_pat_…` só é mostrado na geração. Detalhes em [data-model.md](data-model.md).
3. **Autenticação**: `BasicAuthMiddleware` dá lugar a `AuthMiddleware`, que aceita `Bearer agd_pat_…` apenas
   em `/api/v1/*` (exceto `/api/v1/tokens*`). Token desconhecido, revogado ou expirado → 401; token `read` em
   método que altera dados → 403 `token_read_only`. O token age como o dono (`CurrentUser.username`), com as
   permissões dele e nunca mais do que isso.
4. **Gestão**: `GET/POST /api/v1/tokens` e `DELETE /api/v1/tokens/{id}`, aceitos só com o login da interface,
   e a página `/tokens` na interface. Contratos em [contracts/tokens-api.md](contracts/tokens-api.md) e
   [contracts/ui-tokens.md](contracts/ui-tokens.md).

## Consequences

- A API passa a ter um segundo tipo de credencial de usuário, e toda rota `/api/v1` nova fica acessível por
  PAT automaticamente, com o escopo aplicado pelo método HTTP. Uma rota de leitura que altere estado
  precisaria ser `POST`; hoje só `GET …/report` grava (o backfill do snapshot), o que é aceitável por ser
  idempotente e não mudar o significado dos dados.
- Cada requisição com PAT faz uma consulta por chave única ao banco, o preço da revogação imediata.
- O protocolo do runner e as tabelas existentes não mudam. O token do runner continua separado e nunca
  aparece nas respostas do MCP.
- Um endpoint MCP remoto (versão futura) pode reutilizar os mesmos PATs.
