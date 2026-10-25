---

description: "Task list for 005-frontend-navigation-refactor"
---

# Tasks: Refatoração da Navegação do Frontend

**Input**: Design documents from `/specs/005-frontend-navigation-refactor/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

**Tests**: Incluídos.
- A constituição (princípio V) exige testes automatizados para comportamento HTTP, e o fallback de SPA muda esse comportamento.
- O [research.md](research.md) (R12) e o [quickstart.md](quickstart.md#testes-automatizados) definem a cobertura mínima do frontend.
- SC-007 exige que os testes existentes continuem passando.

**Organization**: As tarefas estão agrupadas por história de usuário. O roteamento (rotas, páginas, `ProjectLayout`) é pré-requisito de todas as histórias, por isso fica na Phase 2.
- A Phase 2 deixa o app funcionando sob as novas URLs com um layout **provisório**: a lista de projetos continua na sidebar e as seções aparecem como links no topo da página.
- A US1 substitui a lista de projetos pela navbar.
- A US2 substitui os links do topo pela sidebar recolhível.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: pode rodar em paralelo (arquivos diferentes, sem dependência de tarefas incompletas)
- **[Story]**: história de usuário da tarefa (US1–US5, ver [spec.md](spec.md))

## Path Conventions

- Projetos afetados: `frontend/` (quase tudo) e `backend/` (só o fallback de SPA). O `runner/` não muda.
- Caminhos de frontend são relativos a `frontend/src/`, salvo quando indicado.
- Rótulos de interface em português, exatamente como em [contracts/ui-routes.md](contracts/ui-routes.md).
- Estilo apenas com styled-components e o `theme` existente (`styles/theme.ts`), reaproveitando `Button`, `Input`, `Row`, `Muted`, `ErrorText` e `Panel` de `styles/ui.ts`. Ícones de `lucide-react`.
- Comandos de teste em [quickstart.md](quickstart.md#testes-automatizados).

---

## Phase 1: Setup

**Purpose**: Base verde e dependência nova.

- [X] T001 Rodar `cd backend && uv run pytest && uv run mypy app` e `cd frontend && npm test && npm run typecheck`. Tudo precisa passar antes de começar. Se algo falhar, registrar a falha e parar.
- [X] T002 Em `frontend/`, rodar `npm install react-router@^8.4.0`, de modo que `frontend/package.json` e `frontend/package-lock.json` sejam atualizados. Confirmar que `npm run typecheck` continua passando. Usar apenas a API declarativa (`BrowserRouter`, `MemoryRouter`, `Routes`, `Route`, `Navigate`, `NavLink`, `Link`, `Outlet`, `useParams`, `useNavigate`, `useLocation`), importada de `'react-router'` ([research.md](research.md) R1).

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Definições de rota, preferências locais, layout de projeto e páginas finas. Ao final, todas as URLs de [contracts/ui-routes.md](contracts/ui-routes.md) §1 funcionam no dev server e todos os testes antigos passam.

**⚠️ CRITICAL**: Nenhuma história começa antes do fim desta fase.

### Tests for Foundational

- [X] T003 [P] Criar `routes/paths.test.ts` cobrindo:
  - `projectPath(id, 'deliveries', 'archive') === '/projects/<id>/deliveries/archive'`;
  - `projectPath(id, 'pipelines', 'phases')` omite o segmento da aba padrão;
  - `parseProjectPath('/projects/a/pipelines/columns')` → `{ projectId: 'a', section: 'pipelines', tab: 'columns' }`;
  - `switchProjectPath(pathname, 'b')` para cada seção e aba (`board`, `deliveries`, `deliveries/archive`, `pipelines`, `pipelines/columns`, `agents`, `runner`), preservando seção e aba;
  - `switchProjectPath('/', 'b') === '/projects/b/board'`.

  Os testes devem falhar antes do T006.
- [X] T004 [P] Criar `services/preferences.test.ts` cobrindo:
  - `touchRecent` coloca o ID no topo, remove duplicata e corta em 5;
  - `removeRecent` remove o ID;
  - `readRecent` devolve `[]` para JSON inválido, para um valor que não seja array de strings e quando `localStorage.getItem` lança exceção (`vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error() })`);
  - gravação com `setItem` lançando exceção não propaga o erro;
  - chaves diferentes por usuário (`alice` e `bob` não se misturam);
  - `readSidebarCollapsed` devolve `null` sem valor salvo, e `true`/`false` conforme gravado.

  Os testes devem falhar antes do T007.

### Implementation for Foundational

- [X] T005 Em `test/utils.tsx`, estender `renderWithProviders(ui, options?)`:
  - `options` aceita `{ client?: QueryClient; route?: string; path?: string }`, e a assinatura antiga `renderWithProviders(ui, client)` continua funcionando, para não quebrar os testes atuais;
  - com `route`, envolver em `<MemoryRouter initialEntries={[route]}>`;
  - com `path`, envolver o `ui` em `<Routes><Route path={path} element={ui} /></Routes>`;
  - adicionar `makeProject(overrides?: Partial<Project>): Project` (id `p1`, name `Demo`, repo_url `https://github.com/acme/demo`, `runner_online: false`, `runners: []`, `runner_token_prefix: 'proj_tok_ab'`, datas fixas `2026-10-25T00:00:00Z`, `default_branch: 'main'`, `description: null`).
- [X] T006 [P] Criar `routes/paths.ts` com:
  - `export type Section = 'board' | 'deliveries' | 'pipelines' | 'agents' | 'runner'`;
  - `export type DeliveriesTab = 'active' | 'archive'` e `export type PipelinesTab = 'phases' | 'columns'`;
  - `export const DEFAULT_SECTION: Section = 'board'`;
  - `export const SECTION_LABELS: Record<Section, string>` = Kanban, Entregas, Pipelines, Agentes, Runner;
  - `projectPath(projectId, section = 'board', tab?)`: omite o segmento quando a aba é a padrão (`active`, `phases`); `archive` e `columns` viram `/archive` e `/columns`;
  - `parseProjectPath(pathname): { projectId: string; section: Section; tab: string | null } | null`;
  - `switchProjectPath(pathname, projectId)`: mantém seção e aba de `parseProjectPath` ou cai em `board`;
  - `parseDeliveriesTab(raw?: string): DeliveriesTab` e `parsePipelinesTab(raw?: string): PipelinesTab`, que devolvem a aba padrão para valor desconhecido.

  Seguir [contracts/ui-routes.md](contracts/ui-routes.md) §1 e [data-model.md](data-model.md#projectroute-derivado-da-url).
- [X] T007 [P] Criar `services/preferences.ts` conforme [data-model.md](data-model.md) e [research.md](research.md) R5:
  - `RECENT_LIMIT = 5`;
  - chave `agentic:v1:<username>:recent-projects` e `agentic:v1:<username>:sidebar-collapsed`;
  - funções `readRecent(username)`, `touchRecent(username, id)`, `removeRecent(username, id)`, `readSidebarCollapsed(username): boolean | null` e `writeSidebarCollapsed(username, value)`;
  - todo acesso a `localStorage` dentro de `try/catch`; leitura validada (`Array.isArray` + `every(s => typeof s === 'string')`).
- [X] T008 [P] Criar `hooks/useCurrentUsername.ts`: `useCurrentUsername(): { username: string; ready: boolean }`, usando `usePermissions().me?.username`. Usar `'anonymous'` enquanto carrega ou em erro. `ready` é true quando a query de `/me` terminou, com sucesso ou erro (usar `useQuery` com a mesma `queryKeys.me`, `api.getMe` e `staleTime: Infinity` de `hooks/usePermissions.ts`, ou expor `isPending` a partir de `usePermissions`).
- [X] T009 Criar `hooks/useRecentProjects.ts`:
  - `useRecentProjects(projects: Project[] | undefined)` devolve `{ recent: Project[]; touch(id): void; remove(id): void }`;
  - `recent` = `readRecent(username)` mapeado para objetos `Project` da lista recebida, filtrando ausentes (FR-005);
  - manter uma versão em `useState` para re-render após `touch`/`remove`;
  - sincronizar entre abas do navegador ouvindo o evento `storage` da chave do usuário.

  Depende de T007 e T008.
- [X] T010 [P] Criar `hooks/useDocumentTitle.ts`: `useDocumentTitle(...parts: (string | undefined)[])` define `document.title = [...parts.filter(Boolean), 'Agentic Dev'].join(' · ')` num `useEffect` ([research.md](research.md) R11).
- [X] T011 Criar `components/layout/ProjectLayout.tsx`:
  - exportar `ProjectContext` e `useProjectContext()`, com o valor `{ project: Project; connected: boolean; openCard: (card: TaskCard) => void }` ([data-model.md](data-model.md#projectcontext-estado-de-layout-em-memória));
  - `ProjectLayout` lê `projectId` de `useParams()`, carrega `useQuery({ queryKey: queryKeys.project(projectId), queryFn: () => api.getProject(projectId) })` e chama `useWebSocket(projectId)`;
  - mantém `openCard` em `useState` e renderiza `<LogViewer key={card.id} card={card} onClose={…} />` quando houver card;
  - fecha o card num `useEffect` dependente de `useLocation().pathname`;
  - chama `touch(projectId)` de `useRecentProjects` quando o projeto carrega com sucesso. Em 404 (`axios.isAxiosError(e) && e.response?.status === 404`), chama `remove(projectId)` e renderiza `<ProjectNotFound />`;
  - outros erros: `<ErrorText>{errorMessage(error)}</ErrorText>`; carregando: `<Muted>Carregando projeto…</Muted>`;
  - acima do `<Outlet />`, mostra o cabeçalho atual (nome em `h1` e link do repositório) movido de `AppShell.tsx` (FR-031);
  - **provisório até a US2**: logo abaixo do cabeçalho, uma linha de `NavLink`s para board, deliveries, pipelines, agents e runner, usando `projectPath` e `SECTION_LABELS`.

  Depende de T006 e T009.
- [X] T012 [P] Criar `components/projects/ProjectNotFound.tsx`: `Panel` com o título "Projeto não encontrado", o texto "Este projeto não existe mais ou o endereço está incorreto." e um `Link` "Ir para o início" para `/`. A US4 acrescenta o botão "Visualizar todos" (T041).
- [X] T013 [P] Criar as páginas finas em `pages/`, cada uma lendo `project` e `openCard` de `useProjectContext()` e chamando `useDocumentTitle(SECTION_LABELS[section], project.name)`:
  - `BoardPage.tsx` → `<Board projectId={project.id} onOpenCard={openCard} />`;
  - `AgentsPage.tsx` → `<AgentCatalog projectId={project.id} />`;
  - `DeliveriesPage.tsx` → por enquanto, `<DeliveriesView projectId={project.id} onOpenCard={openCard} />` sem mudanças (a US5 troca para abas por rota);
  - `PipelinesPage.tsx` → `<PipelineSettings projectId={project.id} onOpenAgents={() => navigate(projectPath(project.id, 'agents'))} />` (FR-038).

  Depende de T010 e T011.
- [X] T014 [P] Criar `pages/RunnerPage.tsx` ([research.md](research.md) R4):
  - `const location = useLocation()`;
  - `const [freshToken] = useState<string | null>(() => (location.state as { runnerToken?: string } | null)?.runnerToken ?? null)`;
  - num `useEffect`, se `location.state` tiver `runnerToken`, chamar `navigate(location.pathname, { replace: true, state: null })`;
  - renderizar `<RunnerSetup project={project} freshToken={freshToken} />` e `useDocumentTitle('Runner', project.name)`;
  - o token nunca vai para a URL nem para o armazenamento.

  Depende de T011.
- [X] T015 [P] Criar `pages/HomeRedirect.tsx`:
  - usa `useQuery(queryKeys.projects, api.listProjects)`, `useCurrentUsername()` e `readRecent`;
  - enquanto projetos ou `/me` carregam: `<Muted>Carregando…</Muted>`;
  - com projetos: `<Navigate replace to={projectPath(primeiroRecenteExistente ?? projects[0].id)} />`;
  - sem projetos: o texto atual "Crie um projeto vinculado a um repositório GitHub para começar.";
  - em erro: `ErrorText`;
  - `useDocumentTitle()` deixa o título como "Agentic Dev".

  Depende de T006 a T008.
- [X] T016 Criar `routes/AppRoutes.tsx` com a árvore de [contracts/ui-routes.md](contracts/ui-routes.md) §1:
  - `<Route element={<AppShell />}>` envolvendo:
    - `index` → `HomeRedirect`;
    - `projects/:projectId` com `element={<ProjectLayoutKeyed />}` (um wrapper que renderiza `<ProjectLayout key={projectId} />`, para remontar e reconectar o WebSocket só ao trocar de projeto) e os filhos:
      - `index` → `<Navigate replace to="board" />`;
      - `board`, `deliveries/:tab?`, `pipelines/:tab?`, `agents`, `runner`;
      - `*` → `<Navigate replace to="board" />`;
    - `*` → `<Navigate replace to="/" />`.

  Entregas e Pipelines são **um único `Route` cada**, com segmento opcional, para não desmontar a página ao trocar de aba ([research.md](research.md) R3). Depende de T011 a T015.
- [X] T017 Reescrever `components/layout/AppShell.tsx` como layout raiz **provisório**:
  - remover `ProjectWorkspace`, o `useState` de aba e o `TabId`;
  - manter a sidebar com a lista de projetos, mas cada item vira um botão que faz `navigate(switchProjectPath(location.pathname, p.id))`, com o projeto atual (de `parseProjectPath`) destacado;
  - o botão "Novo projeto" abre `ProjectForm`. No `onCreated(p)`: `queryClient.invalidateQueries({ queryKey: queryKeys.projects })` e `navigate(projectPath(p.id, 'runner'), { state: { runnerToken: p.runner_token } })`;
  - `<main>` renderiza `<Outlet />`;
  - remover o estado `created`/`freshToken`, que agora passa por `location.state`.

  Depende de T006 e T016.
- [X] T018 Em `App.tsx`, envolver o conteúdo em `<BrowserRouter>` e renderizar `<AppRoutes />` no lugar de `<AppShell />`. Manter `QueryClientProvider`, `ThemeProvider` e `GlobalStyles`. Depende de T016 e T017.
- [X] T019 Criar `routes/AppRoutes.test.tsx`, que renderiza `<AppRoutes />` com `renderWithProviders(…, { route })` e mocka `api.listProjects`, `api.getProject` e `api.getMe` via `vi.spyOn`, e `useWebSocket` via `vi.mock('../hooks/useWebSocket', …)`, preservando `queryKeys`. Cobrir:
  - `/` com recentes `['p2']` gravados para o usuário de `/me` → URL final `/projects/p2/board` (verificar com um `<Route path="*" element={<LocationProbe />} />` ou pela página renderizada);
  - `/` sem recentes → primeiro projeto;
  - `/projects/p1/xyz` → `board`;
  - `/projects/p1` → `board`;
  - `getProject` rejeitando com 404 → "Projeto não encontrado", com `p1` removido dos recentes;
  - `/projects/p1/pipelines/columns` renderiza a página de Pipelines;
  - `/projects/p1/runner` com `state.runnerToken` exibe o comando com o token (`data-testid="runner-command"`).

  Depende de T018.
- [X] T020 Rodar `cd frontend && npm test && npm run typecheck`. Todos os testes antigos e os de T003, T004 e T019 passam. Abrir `http://localhost:5173/projects/<id>/agents` no dev server e recarregar: a página continua em Agentes.

**Checkpoint**: Todas as URLs funcionam e voltar/avançar percorre as páginas, com layout provisório.

---

## Phase 3: User Story 1 - Trocar de projeto pela navbar superior (Priority: P1) 🎯 MVP

**Goal**: Navbar fixa com identidade, seletor de projeto (5 recentes + "Visualizar todos"), botão "Novo projeto" e o indicador "Tempo real". A lista de projetos sai da sidebar.

**Independent Test**: Com 8 projetos, acessar 6 em sequência, abrir o seletor e ver exatamente os 5 últimos, do mais recente ao mais antigo, mais "Visualizar todos". Escolher um troca o projeto e mantém a seção.

### Tests for User Story 1

- [X] T021 [P] [US1] Criar `components/projects/ProjectSwitcher.test.tsx`, que renderiza `<ProjectSwitcher />` dentro de `MemoryRouter` (rota `/projects/p1/deliveries/archive`, `path="/projects/:projectId/*"`), com `api.listProjects` mockado com 7 projetos e recentes gravados `['p6','p5','p4','p3','p2','p1']`. Cobrir:
  - o botão do seletor mostra o nome do projeto atual e tem `aria-haspopup="menu"`;
  - ao clicar, `role="menu"` lista 5 `menuitem` de projeto na ordem p6…p2, e o último `menuitem` é "Visualizar todos";
  - clicar em p4 navega para `/projects/p4/deliveries/archive` e fecha o menu;
  - Esc fecha, devolve o foco ao botão e não navega;
  - clique fora fecha;
  - ↓/↑ movem o foco entre itens;
  - com só 2 recentes, aparecem 2 itens e "Visualizar todos";
  - nome longo tem `title` com o nome completo;
  - clicar em "Visualizar todos" chama a prop `onViewAll`.

### Implementation for User Story 1

- [X] T022 [US1] Criar `components/projects/ProjectSwitcher.tsx` ([research.md](research.md) R7, [contracts/ui-routes.md](contracts/ui-routes.md) §2.1):
  - props `{ onViewAll: () => void }`;
  - lê os projetos (`queryKeys.projects`) e o projeto atual (`parseProjectPath(useLocation().pathname)?.projectId`), e `useRecentProjects`;
  - botão com o nome do projeto atual ou "Nenhum projeto" (ícone `FolderGit2` + `ChevronDown`), `aria-haspopup="menu"`, `aria-expanded`, nome truncado com reticências e `title`;
  - menu `role="menu"` com `aria-label="Projetos recentes"`, itens `role="menuitem"` (o atual com `aria-current="true"` e um `Dot` de runner) e, depois de um separador, o `menuitem` "Visualizar todos";
  - teclado: ↓/↑ com foco circular, Enter/Espaço ativam, Esc fecha e foca o botão, Tab fecha;
  - fechar com clique fora via listener `mousedown` no `document`;
  - selecionar faz `navigate(switchProjectPath(pathname, id))`.

  Depende de T009.
- [X] T023 [US1] Criar `components/layout/Navbar.tsx`:
  - um `<header>` fixo no topo (altura ~52 px, `border-bottom`, fundo `theme.colors.surface`, `z-index` abaixo do `Modal`), com o conteúdo em `Row` na ordem de [contracts/ui-routes.md](contracts/ui-routes.md) §2;
  - (1) `Link` "Agentic Dev" com o ícone `Bot` para `/`;
  - (2) `<ProjectSwitcher onViewAll={onViewAll} />`;
  - (3) `Button` com `aria-label="Novo projeto"`, ícone `Plus` e o texto "Novo projeto" escondido abaixo de 760 px;
  - (4) um slot vazio para o botão de status do runner, preenchido na US3;
  - (5) o indicador "Tempo real"/"Reconectando…" com `title="Conexão em tempo real com o backend"`, movido de `AppShell.tsx` antigo (`Pill` + `Dot`).

  O indicador precisa do `connected`, que vive no `ProjectLayout` (dentro do `<Outlet />`). Para levá-lo à navbar, criar `components/layout/ShellContext.tsx` com `ShellContext`/`useShell()`, valor `{ setProjectStatus(status: { project: Project; connected: boolean } | null): void }`. O `AppShell` guarda `status` em `useState` e fornece o contexto. O `ProjectLayout` chama `setProjectStatus({ project, connected })` num efeito e `setProjectStatus(null)` ao desmontar. A navbar esconde (4) e (5) quando `status` é null.

  Props: `{ status: { project: Project; connected: boolean } | null; onCreateProject: () => void; onViewAll: () => void }`. Depende de T022.
- [X] T024 [US1] Em `components/layout/AppShell.tsx` e `components/layout/ProjectLayout.tsx`:
  - remover a lista de projetos e o botão "Novo projeto" da sidebar provisória (FR-021). A sidebar fica vazia, à espera da US2, ou é removida temporariamente;
  - renderizar `<Navbar … />` no topo e manter o `ProjectForm`, aberto por `onCreateProject`;
  - layout: `grid-template-rows: auto 1fr` (navbar + corpo) e altura 100%;
  - fornecer `ShellContext` e, em `ProjectLayout.tsx`, publicar `{ project, connected }` via `setProjectStatus` (T023);
  - `onViewAll` alterna um estado `viewingAll`. Até a US4, abrir a modal é no-op e o botão fica visível, mas sem efeito.

  Depende de T023.
- [X] T025 [US1] Garantir que o `onCreated` do `ProjectForm` em `components/layout/AppShell.tsx` também registra o novo projeto nos recentes (`touch(p.id)` via `useRecentProjects`) antes de navegar, e que os testes de T019 e T021 continuam passando. Rodar `npm test`.

**Checkpoint**: O usuário troca de projeto pela navbar e a seção é preservada.

---

## Phase 4: User Story 2 - Navegar pelas seções na sidebar colapsável (Priority: P1)

**Goal**: A sidebar lista Kanban, Entregas, Pipelines e Agentes (sem Runner), é recolhível com tooltip nativo, e o estado persiste. Links diretos funcionam também em produção.

**Independent Test**: Abrir `/projects/<id>/pipelines`, copiar o endereço, abrir em outra aba e ver a mesma página. Recolher a sidebar: o conteúdo ganha ≥ 150 px, os itens ficam só com ícone e o nome aparece no tooltip nativo.

### Tests for User Story 2

- [X] T026 [P] [US2] Criar `components/layout/Sidebar.test.tsx` (rota `/projects/p1/deliveries`, `path="/projects/:projectId/*"`) cobrindo:
  - 4 links, na ordem Kanban, Entregas, Pipelines, Agentes, e nenhum "Runner";
  - "Entregas" com `aria-current="page"`;
  - em `/projects/p1/runner`, nenhum link com `aria-current`;
  - clicar em "Pipelines" navega para `/projects/p1/pipelines`;
  - o botão "Recolher menu" passa a "Expandir menu", com `aria-expanded="false"`;
  - recolhida, cada link tem `title` e `aria-label` iguais ao nome e o texto visível do nome não é renderizado;
  - a preferência é gravada (`readSidebarCollapsed('anonymous') === true`);
  - remontar com a preferência salva já começa recolhida;
  - sem preferência, com `window.matchMedia` mockado para casar `(max-width: 760px)`, começa recolhida.
- [X] T027 [P] [US2] Em `backend/tests/test_hosting.py`, acrescentar os casos de [contracts/spa-fallback.md](contracts/spa-fallback.md):
  - criar `assets/app.js` no `tmp_path` do fixture `secured`;
  - `GET /projects/abc/board` e `GET /projects/abc/deliveries/archive` com `AUTH` → 200 com `<title>Agentic Dev</title>`;
  - o mesmo sem auth → 401;
  - `GET /assets/inexistente.js` → 404;
  - `GET /assets/app.js` → 200 com o conteúdo do arquivo;
  - `GET /api/v1/naoexiste` → 404, sem `<title>` no corpo;
  - `POST /projects/abc/board` → não devolve `index.html`;
  - `GET /` → `index.html`.

  Os testes de deep link devem falhar antes do T030.

### Implementation for User Story 2

- [X] T028 [P] [US2] Criar `hooks/useSidebarCollapsed.ts`: `useSidebarCollapsed(): [boolean, () => void]`.
  - Estado inicial: `readSidebarCollapsed(username) ?? window.matchMedia?.('(max-width: 760px)').matches ?? false`.
  - O toggle grava com `writeSidebarCollapsed` (FR-024, FR-025, [research.md](research.md) R6).
  - Quando o `username` muda de `anonymous` para o real, reler a preferência.
- [X] T029 [US2] Criar `components/layout/Sidebar.tsx`:
  - um `<aside>` contendo `<nav aria-label="Seções do projeto">` com uma lista (`id="project-sections"`) de `NavLink`s para `projectPath(projectId, section)`, com os ícones `KanbanSquare` (Kanban), `Layers` (Entregas), `Settings2` (Pipelines) e `BrainCircuit` (Agentes);
  - item ativo destacado com `theme.colors.primaryMuted` (o `NavLink` aplica `aria-current="page"` sozinho);
  - recolhida: só o ícone, com `title` e `aria-label` iguais ao nome; expandida: ícone + nome, sem `title`;
  - no rodapé, um botão com `aria-controls="project-sections"`, `aria-expanded`, `aria-label` "Recolher menu" ou "Expandir menu" e ícone `PanelLeftClose`/`PanelLeftOpen`;
  - largura 220 px expandida e 56 px recolhida, com `transition: width 150ms` desligada em `@media (prefers-reduced-motion: reduce)`;
  - props `{ projectId: string; collapsed: boolean; onToggle: () => void }`;
  - não incluir Runner (FR-018).

  Depende de T028.
- [X] T030 [P] [US2] Criar `backend/app/core/spa.py` com `class SpaStaticFiles(StaticFiles)`, que sobrescreve `async def get_response(self, path: str, scope: Scope) -> Response`:
  - tenta `await super().get_response(path, scope)`;
  - em `HTTPException` com `status_code == 404`, devolve `FileResponse(os.path.join(self.directory, 'index.html'))` se `scope['method'] in ('GET', 'HEAD')`, o caminho normalizado não começa com nenhum de `('api/', 'ws/', 'health', 'docs', 'redoc', 'openapi.json')` e o último segmento não contém `.`;
  - caso contrário, relança a exceção.

  Tipagem completa para o mypy e uma docstring curta explicando o porquê ([research.md](research.md) R2).
- [X] T031 [US2] Em `backend/app/main.py`, trocar `StaticFiles(directory=settings.static_dir, html=True)` por `SpaStaticFiles(directory=settings.static_dir, html=True)`, mantendo o mount por último. Rodar `cd backend && uv run pytest tests/test_hosting.py && uv run mypy app`. Depende de T030.
- [X] T032 [US2] Em `components/layout/AppShell.tsx`, montar o corpo como grid `grid-template-columns: auto 1fr` abaixo da navbar:
  - a coluna 1 é `<Sidebar projectId={…} collapsed={…} onToggle={…} />`, renderizada só quando `parseProjectPath(pathname)` existe (sem projeto não há sidebar);
  - a coluna 2 é `<main>` com `<Outlet />`, `overflow: auto` e `min-width: 0`, para o conteúdo se expandir sozinho quando a sidebar recolhe (FR-023);
  - remover o `@media (max-width: 760px) { grid-template-columns: 1fr }` antigo; em telas estreitas a sidebar recolhida continua visível e não há rolagem horizontal (FR-025).

  Depende de T029.
- [X] T033 [US2] Em `components/layout/ProjectLayout.tsx`, remover a linha provisória de `NavLink`s da Phase 2, já que a navegação agora é a sidebar. O Runner fica acessível só pela navbar, que ganha o botão na US3. Até lá, `/projects/:id/runner` continua acessível pela URL e pelo fluxo de criação. Rodar `npm test`. Depende de T032.

**Checkpoint**: US1 e US2 completas. Este é o MVP da nova navegação.

---

## Phase 5: User Story 3 - Status do runner na navbar (Priority: P2)

**Goal**: Botão "Runner online/offline" na navbar, atualizado em tempo real, levando à página de configuração do runner.

**Independent Test**: Com o runner desconectado, o botão diz "Runner offline". Clicar abre `/projects/<id>/runner`. Conectar o runner muda o botão para "Runner online" sem recarregar.

### Tests for User Story 3

- [X] T034 [P] [US3] Criar `components/projects/RunnerStatusButton.test.tsx` cobrindo:
  - com `makeProject({ runner_online: true })`, o link `data-testid="runner-status"` tem o texto "Runner online"; com `false`, "Runner offline";
  - o `href` é `/projects/p1/runner`, e clicar navega para lá (usar `MemoryRouter` + `Routes`);
  - depois de `client.setQueryData(queryKeys.project('p1'), {...p, runner_online: true})`, o texto muda para "Runner online" sem novo render manual.

  Para o último caso, o componente lê o projeto da query, e não de props estáticas.

### Implementation for User Story 3

- [X] T035 [US3] Criar `components/projects/RunnerStatusButton.tsx`:
  - props `{ projectId: string }`;
  - lê `useQuery({ queryKey: queryKeys.project(projectId), queryFn: () => api.getProject(projectId) })`, que é a mesma query que o handler `RUNNER_STATUS` de `hooks/useWebSocket.ts` atualiza;
  - renderiza um `Link` estilizado como botão (`styled(Link)`) para `projectPath(projectId, 'runner')`, com `data-testid="runner-status"`, ícone `Bot` + `Dot` e o texto "Runner online" (cor `theme.colors.success`) ou "Runner offline" (cor `theme.colors.textMuted` e borda `theme.colors.warning`), para não depender só de cor (FR-015);
  - `title="Configurar runner"`.
- [X] T036 [US3] Em `components/layout/Navbar.tsx`, preencher o slot (4) com `<RunnerStatusButton projectId={status.project.id} />`, visível apenas quando há projeto atual (FR-017, FR-018). Depende de T035.
- [X] T037 [US3] Em `routes/AppRoutes.test.tsx`, acrescentar:
  - um caso que renderiza `/projects/p1/board`, clica em `runner-status` e confere que a página do runner aparece, sem nenhum link da sidebar com `aria-current`;
  - um caso que, com o `useWebSocket` mockado, dispara a atualização via `client.setQueryData` e confere que a navbar muda.

  Rodar `npm test`. Depende de T036.

**Checkpoint**: Status do runner sempre visível, com acesso em 1 clique à configuração (SC-006).

---

## Phase 6: User Story 4 - Todos os projetos, busca e criação (Priority: P2)

**Goal**: Modal "Todos os projetos" com tabela (Nome, Repositório, Runner), busca sem acento e sem diferenciar maiúsculas, e o botão "Novo projeto". As duas origens de criação abrem a `ProjectForm` existente.

**Independent Test**: Com 12 projetos, abrir "Visualizar todos", digitar parte de um nome (com ou sem acento), abrir o projeto filtrado. Depois, clicar em "Novo projeto" ao lado da busca e ver a `ProjectForm` existente.

### Tests for User Story 4

- [X] T038 [P] [US4] Criar `components/projects/AllProjectsModal.test.tsx`, com 12 projetos mockados (um chamado "Ágil Board" e um com `runner_online: true`), rota `/projects/p1/agents` e `path="/projects/:projectId/*"`. Cobrir:
  - `role="dialog"` com nome "Todos os projetos";
  - o campo `searchbox` "Buscar projeto por nome" tem foco;
  - a tabela tem 12 linhas e as colunas Nome, Repositório e Runner;
  - a linha de p1 mostra "Atual";
  - digitar "agil" deixa só "Ágil Board", e "AGIL" também;
  - digitar "zzz" mostra "Nenhum projeto corresponde à busca.";
  - clicar no nome de um projeto chama `onClose` e navega para `/projects/<id>/agents`;
  - o botão "Novo projeto" chama `onCreateProject`;
  - ao montar, `api.listProjects` é chamado de novo (invalidação).

### Implementation for User Story 4

- [X] T039 [US4] Criar `components/projects/AllProjectsModal.tsx` ([research.md](research.md) R7, [contracts/ui-routes.md](contracts/ui-routes.md) §2.2):
  - props `{ onClose: () => void; onCreateProject: () => void }`;
  - usa `<Modal title="Todos os projetos" onClose={onClose}>` de `components/layout/Modal.tsx`;
  - no topo do corpo, uma `Row` com `<Input type="search" aria-label="Buscar projeto por nome" placeholder="Buscar por nome…" autoFocus />` e o `Button` "Novo projeto" (ícone `Plus`);
  - filtro com `const normalize = (s: string) => s.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase()` e `normalize(p.name).includes(normalize(query))`, memoizado com `useMemo`;
  - `<table>` com `<thead>` Nome, Repositório, Runner;
  - cada linha: o nome como `<button>` (truncado, com `title`), o selo "Atual" e `aria-current="true"` no projeto atual, `repo_url` truncado e `Dot` + "online"/"offline";
  - a linha inteira é clicável e chama `onClose()` seguido de `navigate(switchProjectPath(pathname, p.id))`;
  - lista vazia: uma linha com `colSpan={3}` e o texto "Nenhum projeto corresponde à busca.";
  - `useEffect` de montagem: `queryClient.invalidateQueries({ queryKey: queryKeys.projects })`;
  - layout responsivo: em largura de celular, a coluna Repositório é escondida.
- [X] T040 [US4] Em `components/layout/AppShell.tsx`:
  - renderizar `<AllProjectsModal onClose={() => setViewingAll(false)} onCreateProject={() => { setViewingAll(false); setCreating(true); }} />` quando `viewingAll`;
  - o `onViewAll` do `ProjectSwitcher` (via `Navbar`) fecha o dropdown e abre a modal;
  - os dois botões "Novo projeto" abrem a mesma `ProjectForm` (FR-013);
  - o fluxo de sucesso (T017/T025) continua: invalidar projetos, `touch` e navegar para o runner com `state.runnerToken` (FR-014).

  Depende de T039.
- [X] T041 [US4] Em `components/projects/ProjectNotFound.tsx`, acrescentar o botão "Visualizar todos", que abre a modal (FR-029, Edge Cases). Para isso, acrescentar `openAllProjects(): void` ao valor de `ShellContext` (`components/layout/ShellContext.tsx`, T023), implementado no `AppShell` como `setViewingAll(true)`. Depende de T040.
- [X] T042 [US4] Em `routes/AppRoutes.test.tsx`, acrescentar:
  - um caso de criação que mocka `api.createProject` resolvendo `{ ...makeProject({ id: 'p9' }), runner_token: 'proj_tok_secret' }`, preenche e envia a `ProjectForm` a partir do botão da navbar, e confere que a URL é `/projects/p9/runner` sem o token (inspecionar a localização) e que `runner-command` contém o token;
  - o mesmo fluxo a partir do botão da modal.

  Conferir os nomes dos campos e do botão de envio em `components/projects/ProjectForm.tsx`. Rodar `npm test`. Depende de T040.

**Checkpoint**: Qualquer projeto é encontrável em segundos (SC-002), e a criação funciona das duas origens.

---

## Phase 7: User Story 5 - Abas em Entregas e Pipelines (Priority: P3)

**Goal**: "Ativas/Arquivo" e "Fases da entrega/Colunas do Kanban" viram abas endereçáveis. O rascunho de Pipelines sobrevive à troca de aba, e o botão de salvar grava tudo.

**Independent Test**: Em Pipelines, editar um passo em "Fases da entrega", trocar para "Colunas do Kanban", voltar e ver a edição. Salvar envia fases e colunas. Recarregar em `/pipelines/columns` mantém a aba.

### Tests for User Story 5

- [X] T043 [P] [US5] Migrar `components/delivery/DeliveriesView.test.tsx` para renderizar `DeliveriesPage` dentro de um `ProjectContext.Provider` de teste (`{ project: makeProject(), connected: true, openCard: vi.fn() }`), com `route: '/projects/p1/deliveries'` e `path: '/projects/:projectId/deliveries/:tab?'`. Manter todas as asserções de regra de negócio, e acrescentar:
  - `tab` "Ativas" com `aria-selected="true"` por padrão;
  - clicar em "Arquivo" leva a URL para `/projects/p1/deliveries/archive`;
  - renderizar direto em `/projects/p1/deliveries/archive` já mostra a lista arquivada;
  - `/projects/p1/deliveries/xyz` cai em "Ativas".

  Acrescentar a `test/utils.tsx` um helper `withProject(ui, project?)` para esse provider.
- [X] T044 [P] [US5] Migrar `components/settings/PipelineSettings.test.tsx` para renderizar `PipelinesPage` com `route: '/projects/p1/pipelines'` e `path: '/projects/:projectId/pipelines/:tab?'`, usando `withProject`. Manter as asserções atuais, mudando para a aba "Colunas do Kanban" antes das asserções sobre colunas. O teste do estado vazio passa a conferir a navegação para `/projects/p1/agents`, no lugar do `onOpenAgents` mockado. Acrescentar:
  - abas "Fases da entrega" (selecionada por padrão) e "Colunas do Kanban";
  - só o conteúdo da aba selecionada aparece (`queryByTestId('pipeline-Doing')` ausente em Fases);
  - **rascunho preservado**: editar um passo em Fases, ir para Colunas, voltar, conferir a edição, mudar uma coluna, salvar, e `save.mock.calls[0][1]` contém fases e colunas editadas;
  - "Salvar pipeline" visível nas duas abas;
  - abrir direto `/projects/p1/pipelines/columns` seleciona "Colunas do Kanban".

### Implementation for User Story 5

- [X] T045 [US5] Criar `components/layout/RouteTabs.tsx` ([contracts/ui-routes.md](contracts/ui-routes.md) §4):
  - props `{ label: string; panelId: string; tabs: { id: string; label: string; to: string }[]; active: string }`;
  - renderiza `<div role="tablist" aria-label={label}>` com `Link`s `role="tab"`, `aria-selected`, `aria-controls={panelId}`, `id={`tab-${id}`}`, e `tabIndex` 0 na ativa e -1 nas outras;
  - ←/→ movem o foco e navegam para a aba vizinha;
  - estilo igual às abas atuais de `DeliveriesView.tsx` (sublinhado `theme.colors.primary` na ativa);
  - exportar também `TabPanel = styled.div.attrs({ role: 'tabpanel' })`.
- [X] T046 [US5] Em `components/delivery/DeliveriesView.tsx`:
  - remover `Tabs`/`Tab` internos e o `useState<ListTab>`;
  - receber `tab: 'active' | 'archive'` e `onShowActive: () => void` por props;
  - manter `selected` local;
  - em `onUnarchived(id)`, chamar `onShowActive()` e `setSelected(id)`, o que funciona porque a página não desmonta (rota única).

  Em `pages/DeliveriesPage.tsx`:
  - ler `tab` com `parseDeliveriesTab(useParams().tab)`;
  - se `useParams().tab` existir e não for `archive`, `<Navigate replace to={projectPath(id, 'deliveries')} />`;
  - renderizar `<RouteTabs label="Entregas" panelId="deliveries-panel" tabs={[{ id: 'active', label: 'Ativas', to: projectPath(id, 'deliveries') }, { id: 'archive', label: 'Arquivo', to: projectPath(id, 'deliveries', 'archive') }]} active={tab} />` e `<TabPanel id="deliveries-panel" aria-labelledby={`tab-${tab}`}><DeliveriesView … tab={tab} onShowActive={() => navigate(projectPath(id, 'deliveries'))} /></TabPanel>`.

  Depende de T045.
- [X] T047 [US5] Em `components/settings/PipelineSettings.tsx`:
  - receber `tab: 'phases' | 'columns'` por prop;
  - renderizar só a seção "Fases da entrega" (grid de `DELIVERY_PHASES`) quando `tab === 'phases'`, e só "Colunas do Kanban" (grid de `KANBAN_COLUMNS` com o toggle de auto-advance) quando `tab === 'columns'`;
  - remover os `<h3>` das seções, porque o título agora é a aba;
  - manter a `Row` com a explicação e o botão "Salvar pipeline" acima das abas, salvando o `draft` inteiro (FR-034);
  - o `draft` continua no `useState` do componente.

  Em `pages/PipelinesPage.tsx`:
  - ler a aba com `parsePipelinesTab`;
  - normalizar abas desconhecidas com `<Navigate replace … />`;
  - renderizar `RouteTabs` ("Fases da entrega" → `projectPath(id, 'pipelines')`, "Colunas do Kanban" → `projectPath(id, 'pipelines', 'columns')`) e, dentro de `TabPanel`, `<PipelineSettings projectId={id} tab={tab} onOpenAgents={…} />`.

  Para o salvar continuar visível nas duas abas, o componente pode receber os `RouteTabs` como prop `tabs: ReactNode`, renderizada entre a `Row` de salvar e o conteúdo. Não desmontar `PipelineSettings` ao trocar de aba: nada de `key` por aba. Depende de T045.
- [X] T048 [US5] Rodar `cd frontend && npm test && npm run typecheck`. Os testes de T043 e T044 passam, inclusive o de rascunho preservado.

**Checkpoint**: Todas as histórias completas.

---

## Phase 8: Polish & Cross-Cutting Concerns

**Purpose**: Limpeza, documentação e validação final.

- [X] T049 [P] Remover de `components/layout/AppShell.tsx` qualquer resto do layout provisório (styled components não usados: `ProjectButton`, `Tabs`, `Tab`, `Pill` antigos). Conferir com `npm run typecheck` (`noUnusedLocals`) que não sobrou import morto em `AppShell.tsx`, `ProjectLayout.tsx` e `DeliveriesView.tsx`.
- [X] T050 [P] Conferir a acessibilidade de teclado de ponta a ponta no dev server:
  - Tab percorre navbar → sidebar → conteúdo;
  - o foco é visível (`:focus-visible` com `outline` em `theme.colors.primary`); se faltar, acrescentar a regra em `styles/GlobalStyles.ts`;
  - o dropdown, a modal e as abas funcionam só com teclado.
- [X] T051 [P] Em `README.md`, acrescentar uma seção curta "Navegação e URLs", com a tabela de endereços de [contracts/ui-routes.md](contracts/ui-routes.md) §1. Registrar que recentes e sidebar ficam no navegador e que, servido pelo backend, qualquer caminho de página devolve o `index.html`.
- [X] T052 [P] Mudar o status de [adr-0004-frontend-routing.md](adr-0004-frontend-routing.md) de "Proposto" para "Aceito".
- [X] T053 Rodar a suíte completa: `cd backend && uv run pytest && uv run mypy app` e `cd frontend && npm test && npm run typecheck && npm run build`. Tudo precisa passar (SC-007).
- [X] T054 Executar a validação manual de [quickstart.md](quickstart.md#validação-manual-dev), passos 1 a 10, e a validação de deep link com a imagem Docker. Registrar qualquer divergência como nova tarefa antes de encerrar.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: sem dependências.
- **Foundational (Phase 2)**: depende do Setup e bloqueia todas as histórias.
- **US1 (Phase 3)** e **US2 (Phase 4)**: dependem da Phase 2. Podem rodar em paralelo, mas ambas editam `components/layout/AppShell.tsx` (T024, T032), então essas duas tarefas precisam ser serializadas.
- **US3 (Phase 5)**: depende da US1, porque preenche o slot da `Navbar` (T036).
- **US4 (Phase 6)**: depende da US1 (`ProjectSwitcher.onViewAll`, `Navbar`, `AppShell`).
- **US5 (Phase 7)**: depende só da Phase 2. É independente das outras histórias.
- **Polish (Phase 8)**: depende das histórias desejadas.

### User Story Dependencies

```text
Phase 2 ──┬── US1 ──┬── US3
          │         └── US4
          ├── US2
          └── US5
```

### Within Each Phase

- Os testes marcados com [P] são escritos primeiro e devem falhar antes da implementação correspondente.
- `paths.ts`/`preferences.ts` → hooks → `ProjectLayout` → páginas → `AppRoutes` → `AppShell` → `App`.
- Arquivos compartilhados que exigem serialização: `components/layout/AppShell.tsx` (T017, T024, T025, T032, T040, T041, T049), `components/layout/Navbar.tsx` (T023, T036), `components/layout/ShellContext.tsx` (T023, T041), `routes/AppRoutes.test.tsx` (T019, T037, T042) e `test/utils.tsx` (T005, T043).

### Parallel Opportunities

- **Phase 2**: T003, T004 (testes); T006, T007, T008, T010 (módulos sem dependência mútua); depois T012, T013, T014 e T015 em paralelo, após T011.
- **US2**: T026, T027, T028 e T030 em paralelo (frontend e backend independentes).
- **US5** pode ser feita inteira em paralelo à US1, US3 e US4, porque só toca `DeliveriesView`, `PipelineSettings`, `RouteTabs` e as duas páginas.
- **Polish**: T049 a T052 em paralelo.

---

## Parallel Example: Phase 2

```bash
Task: "Criar routes/paths.test.ts (T003)"
Task: "Criar services/preferences.test.ts (T004)"
Task: "Criar routes/paths.ts (T006)"
Task: "Criar services/preferences.ts (T007)"
Task: "Criar hooks/useCurrentUsername.ts (T008)"
Task: "Criar hooks/useDocumentTitle.ts (T010)"
```

## Parallel Example: User Story 2

```bash
Task: "Criar components/layout/Sidebar.test.tsx (T026)"
Task: "Casos de deep link em backend/tests/test_hosting.py (T027)"
Task: "Criar hooks/useSidebarCollapsed.ts (T028)"
Task: "Criar backend/app/core/spa.py (T030)"
```

## Parallel Example: User Story 5 (ao lado da US1)

```bash
Task: "Migrar DeliveriesView.test.tsx para DeliveriesPage (T043)"
Task: "Migrar PipelineSettings.test.tsx para PipelinesPage (T044)"
Task: "Criar components/layout/RouteTabs.tsx (T045)"
```

---

## Implementation Strategy

### MVP First (Phase 2 + US1 + US2)

1. Phase 1 e Phase 2: o app já tem URLs por página, com layout provisório.
2. US1: navbar com seletor e recentes.
3. US2: sidebar recolhível e fallback de SPA em produção.
4. **Parar e validar**: os passos 1, 2, 4, 6 e 10 do [quickstart.md](quickstart.md#validação-manual-dev) e o deep link na imagem Docker. Isso pode ir para produção sozinho: o runner continua acessível pela URL e pelo fluxo de criação.

### Incremental Delivery

1. MVP (acima).
2. US3: status do runner na navbar (1 clique até a configuração).
3. US4: modal de todos os projetos e criação pela modal.
4. US5: abas internas. Pode entrar a qualquer momento após a Phase 2.
5. Polish.

### Parallel Team Strategy

Após a Phase 2:
- Dev A: US1 → US3 → US4 (navbar e gestão de projetos).
- Dev B: US2 (sidebar + backend) → US5 (abas).
- Coordenar as edições em `AppShell.tsx`.

---

## Notes

- Nenhuma tarefa muda regra de negócio, API REST, protocolo WebSocket ou banco (FR-037).
- O token do runner só trafega por `location.state` e é limpo após a leitura. Nunca colocá-lo em URL, `localStorage` ou log.
- Ao terminar cada fase, rodar `npm test` antes de seguir. Fazer commit por tarefa ou grupo lógico.
