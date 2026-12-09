# Implementation Plan: Simulador Local do GitHub para Autenticação e Automação por IA

**Branch**: `036-local-github-mock` | **Date**: 2026-12-08 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/036-local-github-mock/spec.md`

---

## Summary

Permitir que ferramentas automatizadas de IA abram o Agentic Dev rodando localmente, autentiquem-se em **1 clique** no botão existente *"Entrar com GitHub"* e executem tarefas de ponta a ponta (Kanban, Discover, Épicos, listagem de repositórios e consulta de issues) sem depender do `github.com` externo e com **intervenção mínima** no código de produção:

1. **Sub-app ASGI Isolado (`backend/app/services/mock_github.py`)**: implementa os 9 endpoints OAuth e REST do GitHub consumidos por `github_client.py` (autorização com redirecionamento `302` automático, troca de código com validação PKCE S256, refresh de token, identidade do usuário alvo do Postgres, instalações/repositórios derivados dos `Project`s locais, aprovação de `GET /repos/{owner}/{repo}` e labels/issues com suporte a fixture JSON opcional).
2. **Trava Estrita de Loopback (`backend/app/core/config.py`)**: novas settings `AGENTIC_MOCK_GITHUB` (padrão `false`), `AGENTIC_MOCK_GITHUB_EMAIL` e `AGENTIC_MOCK_GITHUB_FIXTURE`. Aborta a inicialização imediatamente se `AGENTIC_MOCK_GITHUB=true` e o host de `AGENTIC_PUBLIC_URL` não for `localhost`, `127.0.0.1` ou `::1`.
3. **Roteamento Híbrido sem Tocar em `AuthMiddleware` (`github_client.py`, `main.py`, `vite.config.ts`)**: quando `mock_github=True`, `main.py` monta o sub-app em `/_mock/github` (oculto do OpenAPI), `vite.config.ts` repassa `/_mock` ao backend, `authorize_url()` aponta o navegador para `<public_url>/_mock/github/login/oauth/authorize` e `GitHubClient` chama o sub-app diretamente em memória via `httpx.ASGITransport` (zero acoplamento de porta).
4. **Compatibilidade Bidirecional de Contas (`Real ↔ Mock`)**: reutiliza `user.github_id > 0` quando o usuário local já vinculou sua conta real (preservando Local Runners e PATs) e utiliza sentinela negativo `github_id < 0` para usuários ainda sem conta GitHub vinculada, limpando vínculos negativos automaticamente ao iniciar com `AGENTIC_MOCK_GITHUB=false`.

---

## Technical Context

**Language/Version**: Python 3.12+ (Backend), TypeScript 5.x + React 19 (Frontend — apenas configuração de proxy Vite; zero mudanças em componentes React)

**Primary Dependencies**:
- Backend: FastAPI, SQLAlchemy 2.0 (async), Pydantic v2 / `pydantic-settings`, `httpx` (`ASGITransport`), `cryptography` (já presentes; **zero novas dependências**)
- Frontend: Vite (`server.proxy` em `vite.config.ts`; **zero novas dependências**)

**Storage**: PostgreSQL (produção/dev local) e SQLite async (testes). **Zero migrações Alembic** (reutiliza `users`, `user_sessions`, `github_authorizations`, `audit_events` e `projects` sem alterar schema; códigos OAuth efêmeros ficam em memória no processo single-worker).

**Testing**: `pytest` + `pytest-asyncio` + FastAPI `TestClient` + `mypy` estrito no backend; `vitest` existente no frontend para garantir zero regressão.

**Target Platform**: Ambiente de desenvolvimento local (`localhost` / `127.0.0.1` / `::1`) em macOS/Linux; desabilitado e bloqueado por validação de startup em qualquer deploy remoto/cloud (Render/Docker).

**Project Type**: Multi-component web application (`backend/` + `frontend/`), com `runner/` e `mcp-server/` **100% inalterados**.

**Performance Goals**:
- Ciclo completo de login simulado (`/api/v1/auth/github/login` → `/_mock/github/login/oauth/authorize` → `/api/v1/auth/github/callback`) em `< 100 ms` local (bem abaixo da meta `SC-001` de `< 3 s`).
- Chamadas `GitHubClient` ao simulador em `< 10 ms` via `httpx.ASGITransport` em memória, com zero tráfego externo.

**Constraints**:
- **Zero alterações** em `AuthMiddleware` (`backend/app/core/auth.py`), `auth_login.py`, `sessions.py`, `github_auth.py`, `repo_access.py`, `runner/` e componentes visuais de `frontend/src/`.
- Todas as variáveis atuais de `.env` permanecem obrigatórias (`FR-004`).
- Nenhum código OAuth, `state` ou token registrado em logs de acesso (`RedactOAuthCallback` estendido para `/_mock/github/login/oauth/authorize`).
- Quando `AGENTIC_MOCK_GITHUB=false`, nenhuma rota `/_mock/github/*` existe na aplicação (`FR-003`).

**Scale/Scope**: 1 módulo novo isolado no backend (`mock_github.py`), ajustes cirúrgicos em 4 arquivos existentes (`config.py`, `github_client.py`, `main.py`, `vite.config.ts`), documentação em `.env.example` / `README.md` e 1 suíte completa de testes (`backend/tests/test_mock_github.py`).

---

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio da Constituição | Gate Pré-Pesquisa | Gate Pós-Design (Phase 1) | Evidência / Justificativa |
|---|---|---|---|
| **I. Cloud Control Plane & Local Runner Security (NON-NEGOTIABLE)** | PASS | PASS | O protocolo e a execução do Local Runner não sofrem nenhuma alteração (`runner/` intacto, sem bump SemVer necessário). No control plane, a trava em `Settings` garante matematicamente que o simulador nunca sobe fora de `localhost`/`127.0.0.1`/`::1`. |
| **II. Event-Driven Reactive Kanban** | PASS | PASS | Nenhuma alteração nas regras de boards, colunas, `auto_advance` ou handoffs; o simulador apenas responde `GET /repos/{owner}/{repo}` permitindo que o fluxo real de despacho (`require_dispatch_access`) opere localmente sem GitHub externo. |
| **III. Epic Lifecycle & Spec-Driven Workflow** | PASS | PASS | Fluxos de Discover, Refinamento Técnico, aprovação de Épicos e geração de cards permanecem intactos e passam a poder ser exercitados ponta a ponta localmente por ferramentas de IA. |
| **IV. Strict Technology Stack Constraints** | PASS | PASS | Python 3.12+ / FastAPI / SQLAlchemy 2.0 async / Pydantic v2 no backend; zero alterações em UI React / Styled Components; zero novas bibliotecas externas. |
| **V. Test-First & Real-Time Observability** | PASS | PASS | Suíte `pytest` dedicada (`test_mock_github.py`) cobrindo OAuth+PKCE, refresh, trava de loopback, transições `Real ↔ Mock`, repositórios/issues com e sem fixture, e `mypy` estrito. WebSockets `/ws/clients` continuam autenticados por cookie `agd_session` real. |
| **Governance — ADR para decisões estruturais de autenticação** | PASS (planejado) | PASS | [adr-0023-local-github-mock.md](./adr-0023-local-github-mock.md) criado documentando a relação com o [ADR-0009](../012-github-login/adr-0009-github-login.md) e a escolha de abstrair na fronteira HTTP do GitHub sem tocar no `AuthMiddleware` nem no schema do banco. |

**Resultado dos Gates**: **APROVADO** — zero violações da Constituição.

---

## Project Structure

### Documentation (this feature)

```text
specs/036-local-github-mock/
├── spec.md                              # Especificação funcional (US1–US3, FR-001–FR-012, SC-001–SC-005)
├── plan.md                              # Este arquivo (/speckit-plan)
├── research.md                          # Phase 0: decisões técnicas R1–R6
├── data-model.md                        # Phase 1: transições de github_id, PendingAuthCode e MockGitHubFixture
├── quickstart.md                        # Phase 1: roteiro de validação local e testes
├── adr-0023-local-github-mock.md        # Governance: ADR complementar ao ADR-0009
├── checklists/
│   └── requirements.md                  # Checklist de qualidade da spec (16/16)
└── contracts/
    ├── configuration.md                 # Variáveis AGENTIC_MOCK_GITHUB*, validações de boot e proxy Vite
    └── mock-github-http.md              # Contrato HTTP dos 9 endpoints do sub-app /_mock/github
```

### Source Code (repository root)

```text
backend/
├── .env.example                         # [MOD] Documenta AGENTIC_MOCK_GITHUB* (comentadas) para dev local
├── app/
│   ├── main.py                          # [MOD] Monta /_mock/github quando mock_github=True, emite WARNING, limpa github_id < 0 quando False e estende RedactOAuthCallback
│   ├── core/
│   │   └── config.py                    # [MOD] Settings: mock_github, mock_github_email, mock_github_fixture + validação loopback e fixture
│   └── services/
│       ├── github_client.py             # [MOD] authorize_url() aponta para /_mock/github quando ativo; GitHubClient usa ASGITransport(mock_app)
│       └── mock_github.py               # [NEW] Sub-app FastAPI isolado (OAuth+PKCE, /user, /user/emails, installations/repos, /repos/*, /search/issues, clear_mock_github_links e parser de fixture)
└── tests/
    └── test_mock_github.py              # [NEW] Testes ponta a ponta do login simulado, PKCE, refresh, trava não-local, transição Real↔Mock, repos do banco e fixtures de issues/labels

frontend/
└── vite.config.ts                       # [MOD] Adiciona '/_mock': 'http://localhost:8000' em server.proxy

README.md                                # [MOD] Breve nota na seção de desenvolvimento local explicando AGENTIC_MOCK_GITHUB=true
```

**Structure Decision**: Mantém a estrutura multi-componente existente (`backend/` + `frontend/`), encapsulando 100% da lógica nova do simulador em `backend/app/services/mock_github.py` e conectando-a por apenas 4 pontos mínimos de integração (`config.py`, `github_client.py`, `main.py` e `vite.config.ts`), sem tocar em `runner/`, `mcp-server/`, `alembic/` ou componentes de UI em `frontend/src/`.
