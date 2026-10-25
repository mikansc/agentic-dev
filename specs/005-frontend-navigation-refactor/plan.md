# Implementation Plan: Refatoração da Navegação do Frontend

**Branch**: `005-frontend-navigation-refactor` | **Date**: 2026-10-25 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/005-frontend-navigation-refactor/spec.md`

## Summary

Reorganizar a navegação do frontend:

- Uma **navbar superior** passa a concentrar a gestão de projetos:
  - seletor com os 5 projetos recentes e "Visualizar todos";
  - modal com tabela e busca;
  - botões de criação que abrem a `ProjectForm` existente;
  - botão de status do runner, que leva à página de configuração do runner.
- A **sidebar** passa a listar as seções do projeto (Kanban, Entregas, Pipelines, Agentes) e fica recolhível, com só ícones e tooltip nativo quando recolhida.
- Cada seção vira uma **página com endereço próprio**. Entregas (Ativas/Arquivo) e Pipelines (Fases/Colunas) ganham **abas** endereçáveis.

**Abordagem técnica** (ver [research.md](research.md)):

- Adotar `react-router` 8 em modo declarativo (R1), com rotas `/projects/:projectId/<seção>/:tab?`. Cada página com abas é uma única rota, para preservar o rascunho de Pipelines entre abas (R3).
- Persistir os recentes e o estado da sidebar em `localStorage`, por usuário de `/me` (R5).
- Mover `useWebSocket` e o visualizador de logs para um `ProjectLayout` compartilhado (R8, R9).
- Passar o token do runner recém-criado por `location.state`, nunca pela URL (R4).
- No backend, a única mudança é um fallback de SPA no servidor de estáticos, para que links diretos funcionem em produção (R2).
- Não há mudança de banco, API REST nem protocolo WebSocket.

## Technical Context

**Language/Version**: TypeScript 5.9 (strict) com React 19.3 no frontend; Python 3.12 no backend (só o servidor de estáticos).

**Primary Dependencies**:
- Já existentes: styled-components 6, @tanstack/react-query 5, lucide-react, axios.
- **Nova**: `react-router@^8.4.0` (modo declarativo).
- Backend: FastAPI/Starlette `StaticFiles` (já existente).

**Storage**: `localStorage` do navegador para preferências de interface (recentes, sidebar). Nenhuma mudança no PostgreSQL.

**Testing**: Vitest 5 + Testing Library + jsdom (frontend, com `MemoryRouter`); pytest + `TestClient` (backend, `test_hosting.py`).

**Target Platform**: navegadores desktop modernos (Chrome, Firefox, Safari, Edge atuais), utilizável a partir de 375 px de largura. O servidor é o container Docker existente (Render).

**Project Type**: aplicação web (frontend SPA + backend FastAPI que também serve o build).

**Performance Goals**: filtro da tabela < 200 ms com 500 projetos (SC-008); status do runner na navbar em ≤ 3 s após a mudança (SC-005); troca de página sem reconectar o WebSocket.

**Constraints**:
- Nenhuma regra de negócio muda (FR-037).
- O token do runner nunca vai para a URL ou para o armazenamento.
- Tooltip da sidebar recolhida é o nativo (`title`).
- Sem Tailwind (constituição IV).
- Os testes existentes do frontend continuam passando, ajustados apenas na forma de navegar (SC-007).

**Scale/Scope**: 6 rotas de projeto, ~15 componentes ou páginas novos ou movidos, 2 componentes existentes adaptados (`DeliveriesView`, `PipelineSettings`), 1 mudança pequena no backend.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Avaliação | Status |
|---|---|---|
| **I. Cloud Control Plane & Local Runner Security** | Nada muda no runner nem na conexão reversa. O botão de status só lê `runner_online`, e a página do runner continua exibindo o comando com o token. O token recém-criado não vai para a URL (R4). | ✅ |
| **II. Event-Driven Reactive Kanban** | Kanban, colunas e `auto_advance` permanecem iguais; a página Kanban reutiliza `Board`. A aba "Colunas do Kanban" em Pipelines mantém o toggle `auto_advance` por coluna. | ✅ |
| **III. Delivery Phasing & Spec-Driven Workflow** | As fases e os pipelines por fase continuam configuráveis e ordenáveis; só passam a ficar em uma aba. | ✅ |
| **IV. Strict Technology Stack** | React 19 + TypeScript + styled-components, sem Tailwind. `@dnd-kit` intacto. A dependência nova (`react-router`) não substitui nenhum item da stack fixada. Mesmo assim, como amplia a stack do frontend, a decisão é registrada em ADR (Governança): [adr-0004-frontend-routing.md](adr-0004-frontend-routing.md). | ✅ |
| **V. Test-First & Real-Time Observability** | O comportamento HTTP novo (fallback de SPA) tem casos pytest definidos em [contracts/spa-fallback.md](contracts/spa-fallback.md). O stream de logs em tempo real (visualizador) e o `RUNNER_STATUS` continuam via WebSocket. TypeScript strict mantido; mypy no backend. | ✅ |

**Pós-design (Phase 1)**: reavaliado após data-model e contratos. Não há violações: nenhum schema, migração ou protocolo novo; a única mudança de backend é testada; o ADR cobre a dependência nova.

## Project Structure

### Documentation (this feature)

```text
specs/005-frontend-navigation-refactor/
├── spec.md
├── plan.md                        # este arquivo
├── research.md                    # R1–R12
├── data-model.md                  # RecentProjects, SidebarPreference, ProjectRoute, ProjectContext
├── quickstart.md
├── adr-0004-frontend-routing.md   # roteador + fallback de SPA
├── contracts/
│   ├── ui-routes.md               # mapa de rotas, navbar, sidebar, abas
│   └── spa-fallback.md            # comportamento HTTP do servidor de estáticos
├── checklists/requirements.md
└── tasks.md                       # /speckit-tasks (ainda não criado)
```

### Source Code (repository root)

```text
frontend/
├── package.json                         # + react-router
└── src/
    ├── main.tsx / App.tsx               # BrowserRouter em volta de AppRoutes
    ├── routes/
    │   ├── paths.ts                     # novo: Section, tabs, builders (projectPath, switchProjectPath)
    │   ├── AppRoutes.tsx                # novo: árvore de rotas + redirecionamentos
    │   └── AppRoutes.test.tsx           # novo
    ├── components/layout/
    │   ├── AppShell.tsx                 # reescrito: Navbar + grid (Sidebar | Outlet); modais de projeto
    │   ├── Navbar.tsx                   # novo
    │   ├── Sidebar.tsx / .test.tsx      # novo: NavLinks, recolher, title/aria-label
    │   ├── ProjectLayout.tsx            # novo: carrega projeto, useWebSocket, ProjectContext, LogViewer, 404
    │   ├── RouteTabs.tsx                # novo: tablist com links (Entregas, Pipelines)
    │   └── Modal.tsx                    # sem mudança
    ├── components/projects/
    │   ├── ProjectSwitcher.tsx / .test.tsx      # novo: menu button + recentes + "Visualizar todos"
    │   ├── AllProjectsModal.tsx / .test.tsx     # novo: busca + tabela + "Novo projeto"
    │   ├── RunnerStatusButton.tsx / .test.tsx   # novo
    │   ├── ProjectNotFound.tsx          # novo
    │   ├── ProjectForm.tsx              # sem mudança
    │   └── RunnerSetup.tsx              # sem mudança (recebe freshToken)
    ├── pages/
    │   ├── HomeRedirect.tsx             # novo: "/" → recente/primeiro ou estado vazio
    │   ├── BoardPage.tsx                # novo: <Board> + título
    │   ├── DeliveriesPage.tsx           # novo: RouteTabs + <DeliveriesView tab=…>
    │   ├── PipelinesPage.tsx            # novo: RouteTabs + <PipelineSettings tab=…>
    │   ├── AgentsPage.tsx               # novo: <AgentCatalog>
    │   └── RunnerPage.tsx               # novo: lê/limpa location.state.runnerToken
    ├── components/delivery/DeliveriesView.tsx    # aba vem por prop (sem botões internos); onUnarchived navega
    ├── components/settings/PipelineSettings.tsx  # aba vem por prop; Salvar visível nas duas; onOpenAgents navega
    ├── services/preferences.ts / .test.ts        # novo: localStorage seguro, chaves por usuário
    ├── hooks/
    │   ├── useRecentProjects.ts         # novo: read/touch/remove + projeção com a lista de projetos
    │   ├── useSidebarCollapsed.ts       # novo
    │   └── useDocumentTitle.ts          # novo
    └── test/utils.tsx                   # renderWithProviders({ route })

backend/
├── app/
│   ├── core/spa.py                      # novo: SpaStaticFiles (fallback para index.html)
│   └── main.py                          # monta SpaStaticFiles no lugar de StaticFiles
└── tests/test_hosting.py                # casos de deep link / 404 preservado

README.md                                # seção curta sobre URLs das páginas
```

**Structure Decision**: mantém a divisão `frontend/` + `backend/`. Introduz `src/routes/` (definição de rotas e builders de caminho, para não espalhar strings de URL) e `src/pages/` (adaptadores finos rota → componente existente). Os componentes de domínio (`Board`, `DeliveriesView`, `PipelineSettings`, `AgentCatalog`, `RunnerSetup`) ficam onde estão e só perdem a navegação interna, que passa a vir por props. No backend, o fallback fica em `core/spa.py`, ao lado de `basic_auth.py`, porque é infraestrutura HTTP.

## Implementation Notes

1. **Ordem sugerida**:
   1. `react-router` + `paths.ts` + `AppRoutes` com páginas finas sobre os componentes atuais (ainda com o layout antigo);
   2. `ProjectLayout` (WebSocket, contexto, LogViewer, 404);
   3. fallback de SPA no backend + testes;
   4. Sidebar recolhível + `preferences.ts`;
   5. Navbar: seletor + recentes, botão de criação, status do runner;
   6. modal de todos os projetos;
   7. abas de Entregas e Pipelines;
   8. título do documento, README, limpeza do `AppShell` antigo.

   Os passos 1–3 entregam as US2 (páginas endereçáveis) sozinhos; 4–6 entregam US1, US3 e US4; 7 entrega US5.
2. **Pipelines**: a rota é `pipelines/:tab?`, um único `Route`, então `PipelineSettings` não desmonta ao trocar de aba e o `draft` continua no `useState` atual. Não usar rotas irmãs nem `key` por aba. Teste obrigatório: editar → trocar de aba → voltar → rascunho igual → salvar envia fases e colunas.
3. **Entregas**: `DeliveriesView` recebe `tab: 'active' | 'archive'` e `onTabChange`. O `selected` continua local. `onUnarchived(id)` faz `navigate('deliveries')` e `setSelected(id)`, o que funciona porque a rota é a mesma e o estado não se perde.
4. **Troca de projeto**: `switchProjectPath(pathname, newId)` substitui só o segundo segmento. Ela precisa de um teste unitário para cada seção e aba.
5. **`touchRecent`**: chamada num efeito do `ProjectLayout` quando o projeto carrega com sucesso. Isso cobre seletor, tabela, link direto, redirecionamento e criação num único lugar. No 404, chamar `removeRecent`.
6. **WebSocket**: `ProjectLayout` é renderizado com `key={projectId}`. Trocar de página dentro do projeto não remonta o layout nem reconecta.
7. **Token**: `RunnerPage` lê `location.state?.runnerToken` uma única vez (via `useState` inicial) e faz `navigate(pathname, { replace: true, state: null })` num efeito.
8. **SPA fallback**: sobrescrever `get_response` de `StaticFiles`. Em `HTTPException(404)`, se as regras do contrato casarem, devolver `FileResponse(index.html)`. Manter o mount por último em `create_app`.
9. **Testes existentes**: `DeliveriesView.test.tsx` e `PipelineSettings.test.tsx` passam a renderizar com `route`, ou recebem `tab` direto. Não mudar asserções de regra de negócio.

## Complexity Tracking

Sem violações da constituição.
