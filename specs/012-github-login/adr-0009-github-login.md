# ADR-0009: Contas de usuário com login via GitHub App

**Status**: Accepted | **Date**: 2026-10-26 | **Feature**: [012-github-login](spec.md)

## Context

Até a feature 011 a identidade era um nome livre: um único login HTTP basic compartilhado, o dono de um PAT ou
o usuário fixo `local` ([ADR-0003](../004-archive-delete-deliveries/adr-0003-delivery-archive-and-permissions.md),
[ADR-0007](../010-agentic-dev-mcp-server/adr-0007-personal-access-tokens.md)). Não há como atribuir ações a
pessoas nem tirar acesso de alguém isoladamente. A constituição pede ADR para mudanças de schema e de
autenticação.

## Decision

1. **Identidade**: tabela `users` com email pré-cadastrado por admin, vinculada a uma conta GitHub (`github_id`)
   no primeiro login por qualquer email verificado. Papéis `admin`/`member` no banco; root definido por
   `AGENTIC_ROOT_ADMIN_EMAIL` no primeiro boot. Usuários nunca são excluídos.
2. **Provedor**: GitHub App, fluxo user-to-server com `state` + PKCE; permissões só *Email addresses: read* e
   *Metadata: read*; sem private key, sem webhooks ([research.md](research.md) R1).
3. **Sessão**: cookie opaco `agd_session`, hash no banco, deslizante de 14 dias; escrita autenticada por cookie
   exige `Origin` permitido (R2, R4).
4. **GitHub em nome do usuário**: access/refresh token cifrados com Fernet; usados só para listar e verificar
   repositórios. Falha de refresh não derruba a sessão (R6, R7).
5. **Remoções**: basic auth, modo `local`, `AGENTIC_ADMIN_USERS`. Sem atalho de autenticação por env; testes
   criam usuário e sessão no banco (R12).
6. **PATs** passam a pertencer a `users.id`; os existentes são apagados na migração (R11).
7. **Auditoria** persistida de logins e gestão de usuários (`audit_events`).

## Consequences

- O SPA fica público; todos os dados continuam atrás de `/api`, `/ws/clients` e `/mcp`.
- A instância passa a depender do GitHub para **novos** logins; sessões existentes funcionam com o GitHub fora.
- Duas dependências novas: `cryptography` (runtime) e `respx` (testes). `httpx` vira dependência direta.
- Novas settings obrigatórias; a instância não sobe sem elas.
- Trocar `AGENTIC_TOKEN_ENCRYPTION_KEY` invalida só as autorizações GitHub (usuários reautorizam).
- O cache de acesso a repositório é em memória: correto com um worker (Render atual); com vários workers,
  cada um tem seu cache (só afeta o aviso, nunca a criação).
- O protocolo do runner e `/mcp` não mudam.
- **Fora do escopo**: ações no GitHub em nome do usuário, credenciais para o runner, visibilidade de projetos
  por acesso no GitHub, OAuth para MCP, RBAC fino, ambiente dev hospedado.
