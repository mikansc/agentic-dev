# ADR-0023: Simulador Local do GitHub Embutido para Automação por IA

**Status**: Proposed | **Date**: 2026-12-08 | **Feature**: [036-local-github-mock](./spec.md)

## Context

Desde o [ADR-0009](../012-github-login/adr-0009-github-login.md), toda entrada de pessoas no Agentic Dev ocorre via OAuth user-to-server de um GitHub App, e ações como criar projetos, listar repositórios/issues e disparar agentes validam acesso ao repositório na API do GitHub usando o token cifrado do usuário (`github_authorizations`). O ADR-0009 removeu deliberadamente o antigo modo `local` no `AuthMiddleware` para não manter dois caminhos de autorização paralelos no código de produção.

Ao executar a plataforma localmente, porém, agentes de IA e ferramentas automatizadas de navegador (Playwright, Chrome DevTools MCP, `/browser`) não conseguem concluir o login no `github.com` por exigir credenciais pessoais, 2FA e proteções anti-bot. Criar um bypass condicional dentro de `AuthMiddleware` e `repo_access.py` espalharia desvios de segurança pelo núcleo da aplicação e ainda deixaria fluxos dependentes da API do GitHub (`RepoPicker`, `IssuesSourceScreen`) inoperantes sem token real.

## Decision

1. **Abstrair na fronteira HTTP do GitHub, não no `AuthMiddleware`**: manter `AuthMiddleware`, `auth_login`, `sessions`, `github_auth`, `repo_access`, verificações de `Origin` e todo o código React **inalterados**. Centralizar a simulação em um sub-app ASGI opcional (`backend/app/services/mock_github.py`) que implementa os 9 endpoints do GitHub consumidos por `backend/app/services/github_client.py`.
2. **Ativação explícita e restrita a loopback**: controlado por `AGENTIC_MOCK_GITHUB=true` (padrão `false`). `Settings` aborta o boot caso `AGENTIC_MOCK_GITHUB=true` e `urlsplit(AGENTIC_PUBLIC_URL).hostname` não pertença a `{"localhost", "127.0.0.1", "::1"}`. Quando desligado, o sub-app não é montado.
3. **Transporte híbrido (navegador + memória)**: `authorize_url()` aponta o navegador para `<AGENTIC_PUBLIC_URL>/_mock/github/login/oauth/authorize` (que aprova e redireciona `302` automaticamente com `code` + `state`), enquanto `GitHubClient` chama o sub-app diretamente em memória via `httpx.ASGITransport`, eliminando dependência da porta do servidor.
4. **Preservação bidirecional de `users.github_id` sem migração de banco**:
   - Se o usuário alvo (root admin ou `AGENTIC_MOCK_GITHUB_EMAIL`) já possuir `github_id > 0` vinculado no banco local, o simulador reutiliza o mesmo `github_id`, preservando Runners (`Runner.owner_id`) e tokens pessoais.
   - Se o usuário ainda não possuir `github_id`, o simulador emite um `github_id < 0` determinístico derivado de `user.id`. Ao subir a aplicação com `AGENTIC_MOCK_GITHUB=false`, vínculos negativos (`github_id < 0`) e suas `GitHubAuthorization` simuladas são limpos automaticamente (`github_id = None`, mantendo `status = ACTIVE`), permitindo vínculo futuro com a conta oficial do GitHub sem erro `github_account_mismatch` e sem desconectar Runners locais.
5. **Catálogo derivado do banco + fixture opcional**: o simulador aprova `GET /repos/{owner}/{repo}`, deriva os repositórios de `/user/installations` a partir dos `Project`s existentes no banco e aceita `AGENTIC_MOCK_GITHUB_FIXTURE` (JSON validado no boot) para complementar repositórios, labels e issues.

## Consequences

- **Intervenção cirúrgica**: apenas `config.py`, `github_client.py`, `main.py`, `vite.config.ts` e o novo módulo isolado `mock_github.py` são tocados; zero migrações Alembic e zero alterações nos componentes de UI ou regras de permissão.
- **Fidelidade de execução**: ferramentas de IA entram em 1 clique no botão "Entrar com GitHub" e exercitam cookies reais (`agd_oauth`, `agd_session`), PKCE, auditoria, `Origin` check e refresh de tokens, inclusive offline.
- **Escopo delimitado**: operações `git`/`gh` executadas diretamente pelo processo do Local Runner na máquina do desenvolvedor continuam utilizando as credenciais locais da máquina, fora do escopo do simulador do control plane.
