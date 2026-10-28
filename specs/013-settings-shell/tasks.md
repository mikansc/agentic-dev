---

description: "Lista de tarefas da feature 013 — Área de Configurações da Conta"
---

# Tasks: Área de Configurações da Conta

**Input**: Documentos de design em `/specs/013-settings-shell/`

**Prerequisites**: plan.md, spec.md, research.md (R1–R9), data-model.md, contracts/ui-settings-shell.md, quickstart.md

**Tests**: INCLUÍDOS. A spec exige (FR-023) atualizar os testes de rotas, navbar, sidebar e menu do avatar e cobrir a área de Configurações. Escreva ou ajuste cada teste antes da implementação e confirme que ele falha.

**Organization**: tarefas agrupadas por história de usuário da spec, em ordem de prioridade (P1: US1, US2; P2: US3; P3: US4).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: pode rodar em paralelo (arquivos diferentes, sem dependência de tarefa incompleta)
- **[Story]**: história à qual a tarefa pertence
- Caminhos relativos à raiz do repositório; o código fica em `frontend/src/`

### Convenções

- Textos de interface em português; código, identificadores, comentários e nomes de teste em inglês, como no resto do repo.
- Estilos com styled-components (sem Tailwind). Ícones de `lucide-react`.
- Testes com Vitest + Testing Library; siga os helpers de render já usados em cada arquivo de teste (`routes/AppRoutes.test.tsx` monta o app com API simulada e `localStorage`).
- Recentes e preferência da sidebar: use as funções de `frontend/src/services/preferences.ts` (`readRecent`, `touchRecent`, `RECENT_CHANGED_EVENT`); não crie chave nova no `localStorage`.
- Comandos: `cd frontend && npm test` e `cd frontend && npm run typecheck`.

---

## Phase 1: Setup (infraestrutura compartilhada)

**Purpose**: nenhuma dependência nova nem configuração; só confirmar a base.

- [X] T001 Confirmar que a branch `013-settings-shell` parte de `012-github-login` e que `cd frontend && npm test && npm run typecheck` passa antes de qualquer mudança (linha de base para SC-005)

---

## Phase 2: Foundational (pré-requisitos bloqueantes)

**Purpose**: constantes, hook do projeto selecionado e sidebar genérica, sem mudar comportamento visível.

**⚠️ CRITICAL**: nenhuma história começa antes desta fase.

- [X] T002 [P] Adicionar testes de `SETTINGS_PATH === '/settings'`, `SETTINGS_LABEL === 'Configurações'`, `BACK_TO_DASHBOARD_LABEL === 'Voltar ao dashboard'` e `isSettingsPath` (verdadeiro para `/settings`, `/settings/globals`, `/settings/tokens`, `/settings/users`; falso para `/`, `/projects/x/settings`, `/settingsx`, `/tokens`) em `frontend/src/routes/paths.test.ts`
- [X] T003 Adicionar em `frontend/src/routes/paths.ts` as constantes `SETTINGS_PATH`, `SETTINGS_LABEL`, `BACK_TO_DASHBOARD_LABEL` e a função `isSettingsPath(pathname)` (R6); ainda sem alterar `GLOBAL_SETTINGS_PATH` nem `TOKENS_PATH`
- [X] T004 Criar `frontend/src/hooks/useSelectedProject.ts` (R3, data-model "Projeto selecionado"): devolve `{ projectId: string | undefined; project: Project | undefined }`; em `/projects/:id/*` usa `parseProjectPath(pathname)`; em `isSettingsPath(pathname)` usa o primeiro de `useRecentProjects(projects.data).recent` (lista já filtrada pelos projetos existentes, sem fallback para o primeiro projeto); em outras rotas, `undefined`. Lê `projects` com `useQuery({ queryKey: queryKeys.projects, queryFn: api.listProjects })`
- [X] T005 Generalizar `frontend/src/components/layout/Sidebar.tsx` (R2): props `items: { to: string; label: string; icon: LucideIcon }[]`, `ariaLabel: string`, `listId: string`, `collapsed`, `onToggle`; mantém estilos, tooltip nativo/`aria-label` quando recolhida e o controle de recolher. Exportar `ProjectSidebar({ projectId, collapsed, onToggle })` no mesmo arquivo, montando os itens atuais com `projectPath` e `SECTION_LABELS` e `ariaLabel="Seções do projeto"`, `listId="project-sections"`
- [X] T006 Trocar o uso de `Sidebar` por `ProjectSidebar` em `frontend/src/components/layout/AppShell.tsx` e adaptar `frontend/src/components/layout/Sidebar.test.tsx` para renderizar `ProjectSidebar`; todos os testes existentes continuam passando sem mudar asserções

**Checkpoint**: base pronta, nada visível mudou; `npm test` verde.

---

## Phase 3: User Story 1 - Entrar e navegar na área de Configurações (Priority: P1) 🎯 MVP

**Goal**: entrada única "Configurações" no menu do avatar, área `/settings/*` com sidebar própria (Voltar, Globais, Tokens, Usuários condicionado), sem ícones de chave/engrenagem na navbar.

**Independent Test**: como admin, menu do avatar → "Configurações" abre `/settings/globals` com a sidebar de quatro itens na ordem; "Tokens de acesso" e "Usuários" abrem `/settings/tokens` e `/settings/users`; como membro, "Usuários" não aparece (spec US1).

### Tests for User Story 1 ⚠️

- [X] T007 [P] [US1] Atualizar `frontend/src/routes/paths.test.ts` para os novos valores `GLOBAL_SETTINGS_PATH === '/settings/globals'` e `TOKENS_PATH === '/settings/tokens'`
- [X] T008 [P] [US1] Reescrever `frontend/src/components/auth/UserMenu.test.tsx`: admin e membro veem o `menuitem` "Configurações" com `href="/settings"` imediatamente antes de "Sair"; nenhum `menuitem` "Usuários"; clicar em "Configurações" fecha o menu (contrato §6)
- [X] T009 [P] [US1] Atualizar `frontend/src/components/layout/Navbar.test.tsx`: remover os testes dos links de tokens e de configurações globais e afirmar que não existem links com nome "Tokens de acesso" nem "Configurações globais" na navbar (contrato §4)
- [X] T010 [P] [US1] Adicionar a `frontend/src/components/layout/Sidebar.test.tsx` testes de `SettingsSidebar`: ordem "Voltar ao dashboard", "Configurações globais", "Tokens de acesso", "Usuários" com `users.manage`; "Usuários" ausente sem a permissão; `aria-current="page"` no item da rota atual e nunca em "Voltar ao dashboard"; `nav` com `aria-label="Configurações"`; recolher nas Configurações grava a mesma preferência lida pela `ProjectSidebar` (contrato §2)
- [X] T011 [US1] Em `frontend/src/routes/AppRoutes.test.tsx`, substituir os testes "opens the global settings page by URL…" e "opens the global settings from the navbar inside a project" por: `/settings` termina em `/settings/globals` e voltar no histórico não passa por `/settings`; `/settings/tokens` mostra o cabeçalho "Tokens de acesso"; `/settings/users` como membro mostra a mensagem de sem permissão; `/tokens` e `/settings/foo` terminam no comportamento de `/`; menu do avatar → "Configurações" abre `/settings/globals` com a sidebar de Configurações e sem a sidebar do projeto; em `/settings/globals` o admin não encontra o link "Usuários: quem pode entrar e a auditoria" no conteúdo (contrato §1, §7)

### Implementation for User Story 1

- [X] T012 [US1] Em `frontend/src/routes/paths.ts`, mudar `GLOBAL_SETTINGS_PATH` para `'/settings/globals'` e `TOKENS_PATH` para `'/settings/tokens'`; atualizar os comentários dessas constantes (agora dentro da área de Configurações)
- [X] T013 [US1] Criar `frontend/src/components/layout/SettingsLayout.tsx` que, nesta história, só renderiza `<Outlet />` (o status do projeto entra na US2)
- [X] T014 [US1] Em `frontend/src/routes/AppRoutes.tsx` (R1): remover as rotas soltas `settings`, `USERS_PATH.slice(1)` e `tokens`; adicionar `<Route path="settings" element={<SettingsLayout />}>` com filhas `index` → `<Navigate replace to="globals" />`, `globals` → `GlobalSettingsPage`, `tokens` → `TokensPage`, `users` → `UsersPage`; manter o catch-all `*` do shell; atualizar o comentário da rota
- [X] T015 [US1] Exportar `SettingsSidebar({ collapsed, onToggle })` em `frontend/src/components/layout/Sidebar.tsx`: itens `BACK_TO_DASHBOARD_LABEL` (`ArrowLeft`, `to` = `projectPath(projectId)` de `useSelectedProject()` ou `'/'`), `GLOBAL_SETTINGS_LABEL` (`Settings`), `TOKENS_LABEL` (`KeyRound`), `USERS_LABEL` (`Users`, só se `usePermissions().can('users.manage')`); `ariaLabel="Configurações"`, `listId="settings-sections"`
- [X] T016 [US1] Em `frontend/src/components/layout/AppShell.tsx`, escolher a sidebar pela URL: `ProjectSidebar` quando `parseProjectPath` encontra projeto, `SettingsSidebar` quando `isSettingsPath(pathname)`, e a coluna vazia atual nos demais casos; ambas recebem o mesmo `collapsed`/`toggleSidebar`
- [X] T017 [P] [US1] Em `frontend/src/components/layout/Navbar.tsx`, remover os `IconLink` de tokens e de configurações globais, os `useMatch` correspondentes, os imports que ficarem sem uso (`KeyRound`, `Settings`, `useMatch`, constantes) e o styled `IconLink` se não tiver mais uso (R7)
- [X] T018 [P] [US1] Em `frontend/src/components/auth/UserMenu.tsx`, trocar o item condicionado a `users.manage` por um `ItemLink` incondicional com ícone `Settings` e texto `SETTINGS_LABEL` apontando para `SETTINGS_PATH`, imediatamente antes de "Sair"; remover imports sem uso (`Users`, `usePermissions` se só servia a isso, `USERS_*`); atualizar a docstring do componente (R7)
- [X] T019 [P] [US1] Em `frontend/src/pages/GlobalSettingsPage.tsx`, remover o `UsersLink` e os imports que ficarem sem uso (FR-012)

**Checkpoint**: US1 completa e testável sozinha; a navbar nas Configurações ainda mostra "Nenhum projeto" (US2).

---

## Phase 4: User Story 2 - Navbar mantém o projeto selecionado nas Configurações (Priority: P1)

**Goal**: em `/settings/*` a navbar mostra o recente válido mais novo, com botão do runner e indicador "Tempo real"; sem recente, "Nenhum projeto" sem runner nem indicador.

**Independent Test**: abrir o Kanban de A, ir a Configurações: seletor "A", runner e "Tempo real" presentes; recarregar mantém; sem recentes, "Nenhum projeto" (spec US2).

### Tests for User Story 2 ⚠️

- [X] T020 [P] [US2] Em `frontend/src/components/projects/ProjectSwitcher.test.tsx`, adicionar: em `/settings/tokens` com recentes `[A, B]` o gatilho tem `aria-label="Projeto atual: A"` e A está com `aria-current` no menu; com recentes vazios (e projetos cadastrados) o rótulo é "Projeto atual: Nenhum projeto"; recente apontando para projeto inexistente é ignorado em favor do próximo
- [X] T021 [US2] Em `frontend/src/routes/AppRoutes.test.tsx`, adicionar: com A recente, `/settings/tokens` mostra `data-testid="runner-status"` e a pílula de tempo real; um evento `RUNNER_STATUS` de A atualiza o botão (mesmo mecanismo do teste "updates the navbar status when the runner connects"); sem recentes, `/settings/globals` não mostra runner nem pílula (contrato §4)

### Implementation for User Story 2

- [X] T022 [US2] Criar `frontend/src/hooks/useProjectStatusSync.ts` (R4) extraindo de `frontend/src/components/layout/ProjectLayout.tsx` o trecho que publica o status: recebe `projectId` e o `Project` carregado (ou `undefined`), chama `useWebSocket(projectId)`, publica `setProjectStatus(project ? { project, connected } : null)` e limpa com `setProjectStatus(null)` ao desmontar; devolve `{ connected }`. Refatorar `ProjectLayout` para usá-lo sem mudar comportamento (os testes de `ProjectLayout.test.tsx` continuam passando)
- [X] T023 [US2] Em `frontend/src/components/layout/SettingsLayout.tsx`, ler `useSelectedProject()` e renderizar, além do `<Outlet />`, um componente interno `SelectedProjectStatus` com `key={projectId}` que carrega `useQuery({ queryKey: queryKeys.project(projectId), queryFn: () => api.getProject(projectId) })` e chama `useProjectStatusSync`; sem projeto selecionado, garantir `setProjectStatus(null)`
- [X] T024 [US2] Em `frontend/src/components/projects/ProjectSwitcher.tsx`, trocar `parseProjectPath(pathname)?.projectId` por `useSelectedProject()` para o rótulo e o `aria-current`, mantendo o fallback de lista atual (`recent` ou só o atual)

**Checkpoint**: US1 e US2 funcionam juntas; trocar de projeto nas Configurações ainda navega para fora (US3).

---

## Phase 5: User Story 3 - Voltar ao dashboard e trocar de projeto sem sair (Priority: P2)

**Goal**: "Voltar ao dashboard" leva ao Kanban do selecionado (ou `/`); escolher projeto no seletor ou no modal dentro das Configurações só troca o selecionado; "Novo projeto" mantém o fluxo do runner.

**Independent Test**: em `/settings/tokens` com A, escolher B no seletor: continua em `/settings/tokens` com "B" na navbar; "Voltar ao dashboard" abre o Kanban de B (spec US3).

### Tests for User Story 3 ⚠️

- [X] T025 [P] [US3] Em `frontend/src/components/projects/ProjectSwitcher.test.tsx`, adicionar: em `/settings/globals`, escolher B mantém `pathname === '/settings/globals'`, deixa `readRecent(username)[0] === B` e o rótulo vira "Projeto atual: B"; em `/projects/A/pipelines`, escolher B navega para `/projects/B/pipelines` (inalterado)
- [X] T026 [P] [US3] Em `frontend/src/components/projects/AllProjectsModal.test.tsx`, adicionar: em `/settings/tokens`, abrir B fecha o modal, mantém o `pathname` e põe B no topo dos recentes; numa tela de projeto, mantém a navegação atual
- [X] T027 [US3] Em `frontend/src/routes/AppRoutes.test.tsx`, adicionar: "Voltar ao dashboard" com A recente abre `/projects/A/board` com a sidebar do projeto; sem recentes, leva a `/` (que segue o `HomeRedirect`); trocar de A para B nas Configurações e clicar em "Voltar ao dashboard" abre o Kanban de B; criar projeto a partir de `/settings/tokens` abre a página do runner do novo projeto com o token, como no bloco "project creation" (contrato §5)

### Implementation for User Story 3

- [X] T028 [US3] Criar `frontend/src/hooks/useOpenProject.ts` (R5): devolve `open(projectId)`; se `isSettingsPath(pathname)`, chama `touch(projectId)` de `useRecentProjects(undefined)` (ignorando enquanto `ready` for falso) e não navega; caso contrário, `navigate(switchProjectPath(pathname, projectId))`
- [X] T029 [P] [US3] Em `frontend/src/components/projects/ProjectSwitcher.tsx`, usar `useOpenProject()` em `select` no lugar de `navigate(switchProjectPath(...))`; remover imports sem uso
- [X] T030 [P] [US3] Em `frontend/src/components/projects/AllProjectsModal.tsx`, usar `useOpenProject()` em `open` e `useSelectedProject()` para o projeto atual; remover imports sem uso
- [X] T031 [US3] Confirmar que o item "Voltar ao dashboard" de `SettingsSidebar` (T015) acompanha a troca de projeto sem recarregar (reage a `RECENT_CHANGED_EVENT` via `useRecentProjects`); ajustar `frontend/src/components/layout/Sidebar.tsx` se o `to` não atualizar

**Checkpoint**: US1–US3 completas.

---

## Phase 6: User Story 4 - Seção do projeto renomeada para "Propriedades" (Priority: P3)

**Goal**: o item "Configurações" da sidebar do projeto passa a "Propriedades", com a mesma URL.

**Independent Test**: no projeto, o último item da sidebar é "Propriedades", abre `/projects/<id>/settings` e o título da aba usa "Propriedades" (spec US4).

### Tests for User Story 4 ⚠️

- [X] T032 [P] [US4] Em `frontend/src/components/layout/Sidebar.test.tsx`, trocar as asserções do item "Configurações" da `ProjectSidebar` por "Propriedades", com `href` `/projects/<id>/settings` inalterado
- [X] T033 [P] [US4] Em `frontend/src/routes/AppRoutes.test.tsx`, ajustar o teste "opens the settings page by URL" para esperar o título da aba começando por "Propriedades"

### Implementation for User Story 4

- [X] T034 [US4] Em `frontend/src/routes/paths.ts`, mudar `SECTION_LABELS.settings` para `'Propriedades'` (chave e segmento `settings` inalterados)

**Checkpoint**: todas as histórias completas.

---

## Phase 7: Polish & Cross-Cutting Concerns

- [X] T035 [P] Atualizar `README.md` (seção do servidor MCP: "No ícone de chave da navbar (**Tokens de acesso**, `/tokens`)") para "No menu do avatar, **Configurações → Tokens de acesso** (`/settings/tokens`)" (FR-024, R8)
- [X] T036 [P] Atualizar `mcp-server/README.md` ("um token gerado em `/tokens`") para o novo caminho (menu do avatar → Configurações → Tokens de acesso, `/settings/tokens`) (FR-024, R8)
- [X] T037 Procurar referências restantes à rota antiga e aos ícones removidos (`rg "'/tokens'|TOKENS_PATH|GLOBAL_SETTINGS_PATH|USERS_LABEL|Sidebar\b" frontend/src`) e corrigir as que sobrarem
- [X] T038 Rodar `cd frontend && npm run typecheck && npm test` e corrigir falhas
- [ ] T039 Executar o roteiro manual de `specs/013-settings-shell/quickstart.md` no navegador — **pulado na implementação** (login exige GitHub; sem modo de desenvolvimento): rodar antes do merge
- [ ] T040 Atualizar o grafo do graphify (`graphify-out/`) antes de abrir o PR e commitá-lo com a mensagem "chore: update graphify" (CLAUDE.md do projeto)

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: sem dependências.
- **Foundational (Phase 2)**: depende do Setup; bloqueia todas as histórias.
- **US1 (Phase 3)**: depende da Foundational.
- **US2 (Phase 4)**: depende da US1 (precisa do `SettingsLayout` e das rotas `/settings/*`).
- **US3 (Phase 5)**: depende da US1 (sidebar de Configurações) e da US2 (`useSelectedProject` no seletor e status reconectando ao trocar).
- **US4 (Phase 6)**: depende só da Foundational (T005/T006); pode rodar em paralelo com US1–US3.
- **Polish (Phase 7)**: depois de todas as histórias.

### Within Each User Story

- Testes primeiro, falhando; depois a implementação.
- `paths.ts` antes de rotas e componentes que importam as constantes.
- `SettingsLayout` (T013) antes das rotas (T014); hooks antes dos componentes que os usam.

### Parallel Opportunities

- Foundational: T002 em paralelo com T004/T005.
- US1: T007, T008, T009, T010 juntos; depois T017, T018, T019 juntos.
- US3: T025 e T026 juntos; T029 e T030 juntos.
- US4 pode rodar em paralelo com US1–US3 por outra pessoa, mas toca os mesmos arquivos (`paths.ts`, `Sidebar.test.tsx`, `AppRoutes.test.tsx`): coordenar com T010, T011 e T012 para evitar conflito.
- Polish: T035 e T036 juntos.

---

## Parallel Example: User Story 1

```bash
# Testes da US1 juntos:
Task: "Reescrever UserMenu.test.tsx (Configurações antes de Sair, sem Usuários)"
Task: "Atualizar Navbar.test.tsx (sem links de tokens e configurações globais)"
Task: "Testes de SettingsSidebar em Sidebar.test.tsx"

# Implementação independente da US1 juntos:
Task: "Remover IconLinks de Navbar.tsx"
Task: "Item Configurações no UserMenu.tsx"
Task: "Remover UsersLink de GlobalSettingsPage.tsx"
```

---

## Implementation Strategy

### MVP First (User Story 1)

1. Phase 1 + Phase 2.
2. Phase 3 (US1).
3. **Parar e validar**: área de Configurações navegável, entrada pelo menu do avatar, navbar sem ícones.

### Incremental Delivery

1. Base → US1 (MVP, já resolve a organização das telas).
2. US2 → corrige o "Nenhum projeto" relatado.
3. US3 → fecha o ciclo de navegação (voltar e trocar sem sair).
4. US4 → rótulo "Propriedades".
5. Polish → docs, verificação completa, graphify, PR para `main` após o merge da 012.

---

## Notes

- [P] = arquivos diferentes, sem dependência de tarefa incompleta.
- Commitar após cada tarefa ou grupo lógico.
- O backend não muda; nenhuma tarefa de pytest.
