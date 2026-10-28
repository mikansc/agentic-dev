# Implementation Plan: Área de Configurações da Conta

**Branch**: `013-settings-shell` | **Date**: 2026-10-27 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/013-settings-shell/spec.md`

## Summary

Reunir Configurações globais, Tokens de acesso e Usuários numa área **Configurações** em `/settings`, com sidebar própria ("Voltar ao dashboard", "Configurações globais", "Tokens de acesso" e "Usuários", este último só com `users.manage`) e entrada única pelo item "Configurações" do menu do avatar. A navbar deixa de ter os ícones de chave e engrenagem. Nas Configurações, a navbar passa a mostrar o projeto selecionado — o recente válido mais novo, sem fallback —, com botão do runner e indicador "Tempo real", em vez de "Nenhum projeto". Trocar de projeto nas Configurações não tira o usuário de lá. A seção "Configurações" do projeto passa a se chamar "Propriedades" (URL mantida).

**Abordagem técnica** (ver [research.md](research.md)):

- Rotas: `settings` vira um layout (`SettingsLayout`) com filhas `index` → `globals` (`replace`), `globals`, `tokens` e `users`; as rotas soltas `/settings`, `/settings/users` e `/tokens` saem (R1).
- Sidebar: `Sidebar` vira genérico (itens, rótulo da `nav`, recolhimento); o `AppShell` escolhe a lista de projeto ou de Configurações pela URL, e a preferência recolhida, que já vive no `AppShell`, fica compartilhada (R2).
- Projeto selecionado: hook `useSelectedProject()` — URL nas telas de projeto, primeiro recente válido nas Configurações (R3). Usado pelo seletor, pelo modal e por "Voltar ao dashboard".
- Status na navbar: `SettingsLayout` abre `useWebSocket` do projeto selecionado e publica `setProjectStatus`, com `key` pelo id; a rotina é extraída do `ProjectLayout` para um hook comum (R4).
- Troca de projeto: hook `useOpenProject()` — `touchRecent` nas Configurações, navegação atual fora delas (R5).
- `paths.ts`, `Navbar`, `UserMenu`, `GlobalSettingsPage` e os READMEs ajustados (R6–R8). Testes conforme o [contrato](contracts/ui-settings-shell.md) (R9).

## Technical Context

**Language/Version**: TypeScript 5.9 (strict) com React 19.

**Primary Dependencies**: já existentes: react-router 8, styled-components 6, @tanstack/react-query 5, lucide-react. Nenhuma dependência nova.

**Storage**: nenhum novo. Reusa as preferências por usuário no `localStorage` (recentes e sidebar recolhida). Backend sem mudança.

**Testing**: Vitest 5 + Testing Library + jsdom (`npm test`), `tsc` (`npm run typecheck`).

**Target Platform**: navegadores desktop modernos, utilizável a partir de 375 px.

**Project Type**: aplicação web (SPA React + API FastAPI); só o frontend muda.

**Performance Goals**: sem metas novas. A navbar das Configurações usa as queries já em cache (`projects`, `project(id)`); a única conexão extra é o WebSocket do projeto selecionado, a mesma que as telas de projeto já mantêm.

**Constraints**:
- Sem redirecionamento dos endereços antigos (`/tokens`).
- URL da seção do projeto (`/projects/:id/settings`) não muda.
- Sem fallback para o primeiro projeto na navbar das Configurações; a página inicial (`/`) mantém o fallback dela.
- Comportamento das telas de projeto inalterado, exceto o rótulo "Propriedades".
- Sem Tailwind (constituição IV).

**Scale/Scope**: 1 layout novo (`SettingsLayout`), 3 hooks novos (`useSelectedProject`, `useOpenProject`, `useProjectStatusSync`), `Sidebar` generalizado; ajustes em `AppRoutes`, `AppShell`, `paths.ts`, `Navbar`, `UserMenu`, `ProjectSwitcher`, `AllProjectsModal`, `ProjectLayout`, `GlobalSettingsPage`; 2 READMEs; ~8 arquivos de teste.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Avaliação | Status |
|---|---|---|
| **I. Cloud Control Plane & Local Runner Security** | Nada muda no runner, no protocolo nem nos tokens. A conexão do navegador é a mesma `/ws/clients` já usada pelas telas de projeto. | ✅ |
| **II. Event-Driven Reactive Kanban** | Kanban, colunas e `auto_advance` intactos. | ✅ |
| **III. Delivery Phasing & Spec-Driven Workflow** | Entregas e fases intactas. | ✅ |
| **IV. Strict Technology Stack** | React 19 + TypeScript + styled-components; nenhuma dependência nova; sem Tailwind. Sem mudança de schema, protocolo ou stack, então não há ADR. | ✅ |
| **V. Test-First & Real-Time Observability** | Nenhum endpoint ou contrato de WebSocket novo (nada a cobrir em pytest). Comportamento de UI coberto por Vitest conforme o [contrato](contracts/ui-settings-shell.md). TypeScript strict mantido. O stream em tempo real continua chegando ao frontend; agora também nas Configurações. | ✅ |

**Pós-design (Phase 1)**: reavaliado após data-model e contrato. Sem violações; sem mudança estrutural que exija ADR.

## Project Structure

### Documentation (this feature)

```text
specs/013-settings-shell/
├── spec.md
├── plan.md                          # este arquivo
├── research.md                      # R1–R9
├── data-model.md                    # projeto selecionado, status da navbar, itens da sidebar, paths
├── quickstart.md
├── contracts/
│   └── ui-settings-shell.md         # rotas, sidebars, navbar, troca de projeto, menu, testes Vitest
├── checklists/requirements.md
└── tasks.md                         # /speckit-tasks (ainda não criado)
```

### Source Code (repository root)

```text
frontend/src/
├── routes/
│   ├── paths.ts                     # novos paths/labels, "Propriedades", isSettingsPath
│   ├── paths.test.ts
│   ├── AppRoutes.tsx                # rota settings com SettingsLayout e filhas
│   └── AppRoutes.test.tsx
├── hooks/
│   ├── useSelectedProject.ts        # novo (R3)
│   ├── useOpenProject.ts            # novo (R5)
│   └── useProjectStatusSync.ts      # novo (R4), extraído do ProjectLayout
├── components/
│   ├── layout/
│   │   ├── AppShell.tsx             # escolhe a sidebar pela URL
│   │   ├── Sidebar.tsx              # genérico: itens + recolhimento
│   │   ├── Sidebar.test.tsx
│   │   ├── SettingsLayout.tsx       # novo: Outlet + status do projeto selecionado
│   │   ├── ProjectLayout.tsx        # usa useProjectStatusSync
│   │   ├── Navbar.tsx               # sem ícones de chave/engrenagem
│   │   └── Navbar.test.tsx
│   ├── auth/
│   │   ├── UserMenu.tsx             # "Configurações" no lugar de "Usuários"
│   │   └── UserMenu.test.tsx
│   └── projects/
│       ├── ProjectSwitcher.tsx      # useSelectedProject + useOpenProject
│       ├── ProjectSwitcher.test.tsx
│       ├── AllProjectsModal.tsx     # useOpenProject
│       └── AllProjectsModal.test.tsx
└── pages/
    └── GlobalSettingsPage.tsx       # sem link para Usuários

README.md                            # caminho dos tokens (R8)
mcp-server/README.md                 # caminho dos tokens (R8)
```

**Structure Decision**: Aplicação web existente; só `frontend/src` e dois READMEs mudam. Os novos componentes e hooks seguem as pastas atuais (`components/layout`, `hooks`).

## Complexity Tracking

Sem violações da constituição; nada a justificar.
