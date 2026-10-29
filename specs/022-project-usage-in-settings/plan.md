# Implementation Plan: Consumo dentro das Propriedades do projeto

**Branch**: `feature/4ba8dd67-tela-de-consumo-dentro-de-propriedades-d` | **Date**: 2026-10-29 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/022-project-usage-in-settings/spec.md`

## Summary

A página global de Consumo (feature 020, `/usage`) vira a aba **Consumo** de **Propriedades** do projeto
(`/projects/:id/settings/usage`), ao lado da aba **Geral** (formulário atual, padrão em `/projects/:id/settings`).
A mudança é só no frontend: o painel de consumo é reaproveitado sem o filtro de projeto, sempre enviando
`project_id` do projeto atual para os endpoints existentes (`GET /usage/summary`, `GET /usage/agents`), que já
filtram por projeto. Saem o item "Consumo" da barra lateral do projeto, a `UsageSidebar` e a rota `/usage`, que
passa a ser só um redirecionamento para a aba Consumo do projeto do link (ou do projeto selecionado; sem projeto, `/`).

## Technical Context

**Language/Version**: TypeScript 5 (strict) + React 19; backend Python 3.12 sem mudanças

**Primary Dependencies**: React Router 7 (`react-router`), TanStack Query, Styled Components, Recharts (lazy), Vitest + Testing Library

**Storage**: N/A (sem mudança de schema; dados vêm de `usage_records`, ADR-0013)

**Testing**: Vitest + Testing Library (frontend); pytest existente de `/usage` continua valendo (backend não muda)

**Target Platform**: Navegadores desktop modernos (SPA servida pelo Vite)

**Project Type**: Web application (frontend + backend), mudança restrita ao frontend

**Performance Goals**: Mesmos da feature 020; Recharts continua fora do bundle inicial (lazy) e só carrega quando a aba Consumo é aberta

**Constraints**: Abas no endereço, no padrão `RouteTabs` de Entregas/Pipelines; trocar de aba não descarta edições do formulário Geral

**Scale/Scope**: ~10 arquivos do frontend alterados, 1 página removida, 1 componente de redirecionamento novo; README atualizado

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Avaliação |
|-----------|-----------|
| I. Cloud Control Plane & Local Runner | Não afetado: nenhuma mudança no runner nem no protocolo. ✅ |
| II. Event-Driven Reactive Kanban | Não afetado. ✅ |
| III. Delivery Phasing | Não afetado. ✅ |
| IV. Stack | React 19 + TypeScript + Styled Components; sem Tailwind; nenhuma dependência nova. ✅ |
| V. Test-First & Observability | Nenhum endpoint REST ou mensagem WebSocket nova ou alterada; os testes pytest de `/usage` (feature 020) continuam cobrindo o filtro `project_id`. Frontend em TS strict, com testes Vitest atualizados/novos para rotas, abas, redirecionamento e painel. ✅ |
| Governança (ADR) | Sem mudança de protocolo do runner, schema ou stack: ADR não é necessário. ✅ |

**Resultado**: passa, sem violações. Reavaliado após a Fase 1: continua passando (o design só reorganiza rotas e componentes do frontend).

## Project Structure

### Documentation (this feature)

```text
specs/022-project-usage-in-settings/
├── plan.md              # Este arquivo
├── research.md          # Fase 0
├── data-model.md        # Fase 1 (estado de UI e endereços; sem entidades novas)
├── quickstart.md        # Fase 1
├── contracts/
│   └── ui-routes.md     # Fase 1: rotas, abas, redirecionamento e uso da API
└── tasks.md             # Fase 2 (/speckit-tasks; não criado aqui)
```

### Source Code (repository root)

```text
frontend/src/
├── routes/
│   ├── paths.ts                 # + SettingsTab/parseSettingsTab, 'general' como aba padrão; − USAGE_PATH/usagePath/isUsagePath (fica LEGACY_USAGE_PATH)
│   ├── paths.test.ts            # abas de Propriedades, switchProjectPath com settings/usage
│   ├── AppRoutes.tsx            # settings/:tab?; /usage → LegacyUsageRedirect (sem SettingsLayout)
│   └── AppRoutes.test.tsx       # abas por URL, voltar do navegador, redirecionamento de /usage, troca de projeto
├── pages/
│   ├── SettingsPage.tsx         # RouteTabs Geral/Consumo; Geral fica montada (hidden) para não perder edições
│   ├── SettingsPage.test.tsx    # novo
│   ├── LegacyUsageRedirect.tsx  # novo: /usage?project=…&filtros → /projects/:id/settings/usage?filtros
│   ├── UsagePage.tsx            # removido (conteúdo vira ProjectUsagePanel)
│   └── UsagePage.test.tsx       # migrado para ProjectUsagePanel.test.tsx
├── components/
│   ├── usage/
│   │   ├── ProjectUsagePanel.tsx       # novo: painel da 020 recebendo projectId
│   │   ├── ProjectUsagePanel.test.tsx  # novo (casos do UsagePage.test sem projeto + project_id sempre enviado)
│   │   └── UsageFilters.tsx            # − select "Projeto", − props projects/onProjectChange
│   └── layout/
│       ├── Sidebar.tsx          # − item Consumo do ProjectSidebar, − UsageSidebar
│       ├── Sidebar.test.tsx     # lista sem "Consumo"
│       └── AppShell.tsx         # − ramo isUsagePath/UsageSidebar
├── hooks/
│   ├── useUsageFilters.ts       # recebe projectId; − project/setProject; query sempre com project_id
│   └── useWebSocket.ts          # queryKeys.usageAgents(projectId)
README.md                        # seção "Consumo do Claude" e navegação: Propriedades → Consumo
```

**Structure Decision**: Web application já existente (`backend/` + `frontend/`); só `frontend/src` e o README mudam.
O backend fica intacto porque `project_id` já é aceito por `/usage/summary` e `/usage/agents`.

## Complexity Tracking

Sem violações da constituição; nada a justificar.
