---

description: "Task list for feature 022: Consumo dentro das Propriedades do projeto"
---

# Tasks: Consumo dentro das Propriedades do projeto

**Input**: Design documents from `/specs/022-project-usage-in-settings/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/ui-routes.md, quickstart.md

**Tests**: Incluídos. A constituição (princípio V) e o plan pedem testes Vitest atualizados/novos para rotas, abas,
redirecionamento e painel. Escreva cada teste antes da implementação correspondente e confira que falha.

**Organization**: Tarefas agrupadas por user story. Só `frontend/src` e o `README.md` mudam; o backend fica intacto.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Pode rodar em paralelo (arquivos diferentes, sem dependência de tarefa incompleta)
- **[Story]**: User story da tarefa (US1, US2, US3)
- Caminhos relativos à raiz do repositório

---

## Phase 1: Setup

**Purpose**: Nenhuma infraestrutura nova (sem dependências, sem schema, sem configuração).

- [X] T001 Confirmar a linha de base rodando `npm run typecheck` e `npm test` em `frontend/` e `uv run pytest tests/test_usage_summary.py` em `backend/`; anotar falhas pré-existentes para não confundi-las com regressões

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Tipos de aba e chave de cache usados pelas US1 e US3.

**⚠️ CRITICAL**: Concluir antes das user stories.

- [X] T002 [P] Em `frontend/src/routes/paths.test.ts`, adicionar testes: `parseSettingsTab('usage') === 'usage'`; `parseSettingsTab(undefined | 'general' | 'xyz') === 'general'`; `projectPath('p1', 'settings', 'general') === '/projects/p1/settings'`; `projectPath('p1', 'settings', 'usage') === '/projects/p1/settings/usage'`; `parseProjectPath('/projects/p1/settings/usage')` → `{ projectId: 'p1', section: 'settings', tab: 'usage' }`
- [X] T003 Em `frontend/src/routes/paths.ts`, adicionar `export type SettingsTab = 'general' | 'usage'`, `export function parseSettingsTab(raw: string | undefined): SettingsTab` (`'usage'` → `'usage'`, resto → `'general'`, no mesmo estilo de `parseDeliveriesTab`) e incluir `'general'` em `DEFAULT_TABS` (`new Set(['active', 'phases', 'general'])`); por enquanto NÃO remover `USAGE_PATH`/`usagePath`/`isUsagePath` (saem na US2). Rodar T002 até passar
- [X] T004 [P] Em `frontend/src/hooks/useWebSocket.ts`, trocar `usageAgents: ['usage', 'agents'] as const` por `usageAgents: (projectId: string) => ['usage', 'agents', projectId] as const` (o único consumidor, `UsagePage.tsx`, é migrado em T009)

**Checkpoint**: `paths.test.ts` verde; foundation pronta.

---

## Phase 3: User Story 1 - Ver o consumo do projeto nas Propriedades (Priority: P1) 🎯 MVP

**Goal**: Propriedades ganha as abas Geral (formulário atual) e Consumo (painel da 020 restrito ao projeto), com a
barra lateral do projeto e o item Propriedades destacado.

**Independent Test**: Com runs em dois projetos, abrir `/projects/<A>/settings`, clicar em Consumo e conferir que os
números são só de A, que não há filtro "Projeto", que o filtro de agente lista só agentes de A e que a barra lateral
do projeto continua visível com Propriedades destacado.

### Tests for User Story 1 ⚠️

- [X] T005 [P] [US1] Criar `frontend/src/components/usage/ProjectUsagePanel.test.tsx` migrando os casos de `frontend/src/pages/UsagePage.test.tsx` sem os de projeto, renderizando `<ProjectUsagePanel projectId="p1" />`; adicionar: `api.getUsageAgents` chamado com `'p1'`; `api.getUsageSummary` sempre recebe `project_id: 'p1'` (inclusive após mudar período/agente/origem/status); não existe controle com rótulo "Projeto"; `?project=outro` no endereço é ignorado (query continua com `project_id: 'p1'`); estado vazio, "sem dados" (`data_since === null`), aviso de runs sem dados e "(excluído)" no agente continuam como na 020
- [X] T006 [P] [US1] Criar `frontend/src/pages/SettingsPage.test.tsx` (com `ProjectLayout`/contexto do projeto mockado como nos testes de páginas existentes): em `/projects/p1/settings` há `role="tablist"` com nome "Propriedades", abas "Geral" (`aria-selected="true"`, `href=/projects/p1/settings`) e "Consumo" (`href=/projects/p1/settings/usage`), formulário visível e nenhuma chamada a `api.getUsageSummary`/`api.getUsageAgents`; em `/projects/p1/settings/usage` a aba Consumo está selecionada, o painel de consumo aparece e o formulário Geral continua no DOM porém oculto (`hidden`); alterar o campo de nome na Geral, clicar em Consumo e voltar a Geral mantém o valor digitado; título do documento é `Propriedades · <projeto>` nas duas abas

### Implementation for User Story 1

- [X] T007 [P] [US1] Em `frontend/src/hooks/useUsageFilters.ts`, mudar a assinatura para `useUsageFilters(projectId: string)`: remover `project` de `UsageFilters` e do parse/serialização do endereço, remover `setProject` (e o import de `UsageAgentOption`), e montar `UsageQuery` sempre com `project_id: projectId`; atualizar o comentário do hook ("filtros da aba Consumo do projeto")
- [X] T008 [P] [US1] Em `frontend/src/components/usage/UsageFilters.tsx`, remover o select "Projeto", as props `projects` e `onProjectChange`, o import de `Project` e o filtro local `visibleAgents` (usar `agents` direto, já vem só do projeto pela API)
- [X] T009 [US1] Criar `frontend/src/components/usage/ProjectUsagePanel.tsx` (`export function ProjectUsagePanel({ projectId }: { projectId: string })`) movendo o corpo de `frontend/src/pages/UsagePage.tsx`: sem `useDocumentTitle`, sem `<h1>` (mantém só o subtítulo `Muted` explicativo), sem a query de projetos; `useUsageFilters(projectId)`; agentes com `queryKey: queryKeys.usageAgents(projectId)` e `queryFn: () => api.getUsageAgents(projectId)`; `UsageChart` continua `lazy` (import relativo `./UsageChart`). Depois apagar `frontend/src/pages/UsagePage.tsx` e `frontend/src/pages/UsagePage.test.tsx` (casos já migrados em T005). Depende de T004, T007, T008
- [X] T010 [US1] Em `frontend/src/routes/AppRoutes.tsx`, trocar `<Route path="settings" element={<SettingsPage />} />` por `<Route path="settings/:tab?" element={<SettingsPage />} />` e remover o import de `UsagePage` e o bloco `<Route path="usage" element={<SettingsLayout />}>…</Route>` (até T014, `/usage` cai no `*` global → `/`)
- [X] T011 [US1] Reescrever `frontend/src/pages/SettingsPage.tsx` no padrão de `PipelinesPage.tsx`/`DeliveriesPage.tsx`: ler `tab` de `useParams`, `parseSettingsTab`; se `rawTab !== undefined && rawTab !== tab` (inclui `general` e valores desconhecidos) → `<Navigate replace to={projectPath(project.id, 'settings')} />`; renderizar `<RouteTabs label="Propriedades" panelId="settings-panel" active={tab} tabs={[{ id: 'general', label: 'Geral', to: projectPath(project.id, 'settings') }, { id: 'usage', label: USAGE_LABEL, to: projectPath(project.id, 'settings', 'usage') }]} />` e um único `<TabPanel id="settings-panel" aria-labelledby={tabElementId('settings-panel', tab)}>` contendo `<div hidden={tab !== 'general'}><ProjectSettingsForm project={project} /></div>` (sempre montado, para não perder edições) e `{tab === 'usage' && <ProjectUsagePanel projectId={project.id} />}` (montado só na aba Consumo); manter `useDocumentTitle(SECTION_LABELS.settings, project.name)`. Rodar T005 e T006 até passarem
- [X] T012 [US1] Em `frontend/src/routes/AppRoutes.test.tsx`, adicionar: `/projects/p1/settings/usage` renderiza a aba Consumo dentro do `ProjectLayout`, com o link "Propriedades" da barra lateral com `aria-current="page"` e a navbar mostrando o projeto p1; `/projects/p1/settings/xyz` termina em `/projects/p1/settings` com a aba Geral

**Checkpoint**: US1 funcional: Propriedades → Consumo mostra o consumo do projeto, dentro do layout do projeto.

---

## Phase 4: User Story 2 - Navegação sem o item Consumo separado (Priority: P1)

**Goal**: Sai o item "Consumo" da barra lateral do projeto, a `UsageSidebar` e a página global; links antigos para
`/usage` redirecionam para a aba Consumo do projeto certo (ou `/`).

**Independent Test**: Em qualquer projeto, a barra lateral mostra Kanban, Discover, Entregas, Pipelines, Agentes,
Propriedades; abrir `/usage?project=<B>&period=7d` leva a `/projects/<B>/settings/usage?period=7d`.

### Tests for User Story 2 ⚠️

- [X] T013 [P] [US2] Em `frontend/src/components/layout/Sidebar.test.tsx`, trocar a lista esperada para `['Kanban', 'Discover', 'Entregas', 'Pipelines', 'Agentes', 'Propriedades']` e substituir o teste "links to the usage page filtered by the project" por um que confirma que não há link "Consumo" nem `href` começando com `/usage`
- [X] T014 [P] [US2] Criar `frontend/src/pages/LegacyUsageRedirect.test.tsx` (mockando `api.listProjects` e `readRecent`/usuário atual como em testes de `HomeRedirect`), conferindo o destino final: `/usage?project=p2&period=7d&agent=x&source=card&status=failed` → `/projects/p2/settings/usage?period=7d&agent=x&source=card&status=failed` (sem `project`); `/usage` com recente `p1` → `/projects/p1/settings/usage`; `/usage?project=inexistente&agent=x&period=month` com recente `p1` → `/projects/p1/settings/usage?period=month` (agente descartado); `period=custom&from&to` preservados; sem projetos (ou sem recente válido e `?project=` ausente) → `/`; erro em `listProjects` → `/`; enquanto carrega mostra "Carregando…"

### Implementation for User Story 2

- [X] T015 [US2] Criar `frontend/src/pages/LegacyUsageRedirect.tsx` (`export function LegacyUsageRedirect()`), seguindo `HomeRedirect.tsx`: `useQuery({ queryKey: queryKeys.projects, queryFn: api.listProjects })`, `useCurrentUsername()`, `useSearchParams()`; erro → `<Navigate replace to="/" />`; carregando → `<Muted>Carregando…</Muted>`; destino = `?project` se estiver na lista, senão `readRecent(username).find(id => ids.has(id))`; sem destino → `<Navigate replace to="/" />`; copiar `period`, `from`, `to`, `source`, `status` e (só quando o destino veio do `?project`) `agent` para um `URLSearchParams`; `<Navigate replace to={`${projectPath(target, 'settings', 'usage')}${qs ? `?${qs}` : ''}`} />`. Rodar T014 até passar
- [X] T016 [US2] Em `frontend/src/routes/AppRoutes.tsx`, adicionar `<Route path="usage" element={<LegacyUsageRedirect />} />` como filha direta da rota do `AppShell` (fora de `SettingsLayout`, antes do `*`), com comentário curto explicando que é o redirecionamento dos links da antiga página global (feature 020); `/usage/<qualquer>` continua caindo no `*` global
- [X] T017 [US2] Em `frontend/src/components/layout/Sidebar.tsx`, remover o `splice` do item Consumo em `ProjectSidebar` (e atualizar o comentário da função), remover `UsageSidebar` inteira e os imports que ficarem sem uso (`Gauge`, `USAGE_LABEL`, `USAGE_PATH`, `usagePath`). Rodar T013 até passar
- [X] T018 [US2] Em `frontend/src/components/layout/AppShell.tsx`, remover o ramo `isUsagePath(pathname) ? <UsageSidebar …/>` e os imports de `isUsagePath` e `UsageSidebar`
- [X] T019 [US2] Em `frontend/src/routes/paths.ts`, remover `USAGE_PATH`, `isUsagePath` e `usagePath` (e o comentário da página global); manter `USAGE_LABEL = 'Consumo'` com comentário de rótulo da aba Consumo em Propriedades; adicionar `export const LEGACY_USAGE_PATH = '/usage'` com comentário (endereço antigo, só redireciona) e usá-lo como `path` da rota de T016 (`LEGACY_USAGE_PATH.slice(1)` ou literal coerente com as demais rotas). Confirmar com `grep -rn "usagePath\|isUsagePath\|USAGE_PATH\|UsageSidebar\|UsagePage" frontend/src` que só sobra `LEGACY_USAGE_PATH`
- [X] T020 [US2] Em `frontend/src/routes/AppRoutes.test.tsx`, adicionar: `/usage?project=p2&period=7d` termina em `/projects/p2/settings/usage?period=7d` com a aba Consumo e a barra lateral do projeto; `/usage/qualquer` termina em `/`

**Checkpoint**: US1 + US2: consumo só acessível por Propriedades; links antigos nunca dão página de erro.

---

## Phase 5: User Story 3 - Abrir a aba Consumo por endereço direto (Priority: P2)

**Goal**: Aba e filtros no endereço sobrevivem a recarregar, voltar/avançar e troca de projeto pela navbar.

**Independent Test**: Na aba Consumo, escolher "Intervalo personalizado", recarregar (aba e filtros mantidos); voltar
do navegador (volta a Geral); trocar de projeto na navbar (cai em `/projects/<B>/settings/usage`).

### Tests for User Story 3 ⚠️

- [X] T021 [P] [US3] Em `frontend/src/routes/paths.test.ts`, adicionar: `switchProjectPath('/projects/a/settings/usage', 'b') === '/projects/b/settings/usage'` e `switchProjectPath('/projects/a/settings', 'b') === '/projects/b/settings'`
- [X] T022 [US3] Em `frontend/src/routes/AppRoutes.test.tsx` (com `createMemoryRouter`/`MemoryRouter` como os testes existentes): iniciar em `/projects/p1/settings` → clicar na aba Consumo → `history back` volta para a aba Geral; iniciar em `/projects/p1/settings/usage?period=custom&from=2026-10-01&to=2026-10-15` renderiza a aba Consumo com o período customizado e `api.getUsageSummary` chamado com `from: '2026-10-01'`, `to: '2026-10-15'`, `project_id: 'p1'`; mudar um filtro na aba Consumo não cria entrada de histórico (`replace`); trocar de projeto pelo seletor da navbar estando em `/projects/p1/settings/usage?period=7d` leva a `/projects/p2/settings/usage` (sem query) com `getUsageSummary` chamado com `project_id: 'p2'`

### Implementation for User Story 3

- [X] T023 [US3] Ajustar o que T021/T022 revelarem: o esperado é que T003, T010, T011 e o `switchProjectPath` existente já atendam (R5 do research); se algum caso falhar, corrigir em `frontend/src/routes/paths.ts` ou `frontend/src/pages/SettingsPage.tsx` sem mudar o comportamento das outras seções

**Checkpoint**: Todas as user stories funcionando de forma independente.

---

## Phase 6: Polish & Cross-Cutting Concerns

- [X] T024 [P] Atualizar `README.md`: na seção "Consumo do Claude" (≈ linha 155), descrever o consumo como a aba **Consumo** de **Propriedades** do projeto (`/projects/:id/settings/usage`), sempre restrito ao projeto, sem filtro de projeto, e que `/usage` só redireciona; na descrição de navegação (≈ linha 203), remover a página global `/usage` com sidebar própria e incluir as abas Geral/Consumo de Propriedades
- [X] T025 [P] Varrer `frontend/src` por referências mortas (`grep -rn "usage?project\|UsagePage\|UsageSidebar\|usagePath\|isUsagePath" frontend/src`) e comentários que ainda falem da página global de consumo; corrigir
- [X] T026 Rodar `npm run typecheck`, `npm run lint` (se existir no `frontend/package.json`) e `npm test` em `frontend/`, e `uv run pytest tests/test_usage_summary.py` em `backend/`; todos verdes
- [ ] T027 Executar os cenários manuais de `specs/022-project-usage-in-settings/quickstart.md` (1 a 9), incluindo conferir que o consumo no detalhe do card não mudou (FR-010)

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: sem dependências
- **Foundational (Phase 2)**: depois do Setup; bloqueia as user stories
- **US1 (Phase 3)**: depois da Foundational
- **US2 (Phase 4)**: depois da US1 (o redirecionamento aponta para a aba criada na US1; T010 já removeu a rota antiga)
- **US3 (Phase 5)**: depois da US1; pode correr em paralelo com a US2, exceto pelo arquivo compartilhado `AppRoutes.test.tsx` (T020 e T022 em sequência)
- **Polish (Phase 6)**: depois das stories desejadas

### Within Each User Story

- Testes primeiro, falhando
- US1: T007 e T008 (paralelos) → T009 → T010 → T011 → T012
- US2: T015 → T016; T017 → T018 → T019 (T019 só depois de T016–T018, que deixam de usar os símbolos removidos) → T020

### Nota de estado intermediário

Entre T010 e T016, o item "Consumo" da barra lateral (ainda `/usage?project=…`) leva a `/`. US1 e US2 são ambas P1 e
devem ir juntas para produção.

### Parallel Opportunities

- T002 ∥ T004
- T005 ∥ T006 ∥ T007 ∥ T008
- T013 ∥ T014
- T021 pode ser escrito junto com a US2
- T024 ∥ T025

---

## Parallel Example: User Story 1

```bash
# Testes da US1 juntos:
Task: "ProjectUsagePanel.test.tsx em frontend/src/components/usage/"
Task: "SettingsPage.test.tsx em frontend/src/pages/"

# Hook e filtros juntos (arquivos diferentes):
Task: "useUsageFilters(projectId) em frontend/src/hooks/useUsageFilters.ts"
Task: "UsageFilters sem select Projeto em frontend/src/components/usage/UsageFilters.tsx"
```

---

## Implementation Strategy

### MVP First (User Story 1)

1. Phase 1 + Phase 2
2. Phase 3 (US1) → validar: Propriedades → Consumo mostra só o projeto, dentro do layout do projeto
3. Seguir direto para a US2 antes de liberar (ver "Nota de estado intermediário")

### Incremental Delivery

1. Setup + Foundational
2. US1 → abas e painel (MVP)
3. US2 → remove entrada antiga e redireciona links → entrega publicável
4. US3 → garante endereço/voltar/troca de projeto com testes
5. Polish → README, varredura, suíte completa e quickstart

---

## Notes

- [P] = arquivos diferentes, sem dependência pendente
- Backend não muda; `GET /usage/summary` e `GET /usage/agents` já aceitam `project_id`
- Commit após cada tarefa ou grupo lógico
