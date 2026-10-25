---

description: "Task list for 008-header-project-description"
---

# Tasks: Descrição do Projeto no Header

**Input**: Design documents from `/specs/008-header-project-description/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/project-header.md](contracts/project-header.md), [quickstart.md](quickstart.md)

**Tests**: Incluídos. A constituição (princípio V, test-first) e o [quickstart.md](quickstart.md#validação-automatizada) pedem um `ProjectLayout.test.tsx` cobrindo as garantias H1–H5 do contrato. Nenhum endpoint muda, então não há pytest novo.

**Organization**: Tarefas agrupadas por história de usuário (US1 P1, US2 P2 de [spec.md](spec.md)). Só o frontend muda, em `frontend/src/components/layout/`.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: pode rodar em paralelo (arquivos diferentes, sem dependência de tarefas incompletas)
- **[Story]**: história de usuário da tarefa (US1, US2)

## Path Conventions

Web app com `backend/` e `frontend/`. Esta entrega só toca `frontend/src/components/layout/ProjectLayout.tsx` (alterar) e `frontend/src/components/layout/ProjectLayout.test.tsx` (novo).

---

## Phase 1: Setup

**Purpose**: Partir de uma base verde.

- [X] T001 Rodar `cd frontend && npm test && npm run typecheck` na `main`. Tudo precisa passar; se algo falhar, registrar a falha e parar.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Estrutura de teste compartilhada pelas duas histórias.

- [X] T002 Criar `frontend/src/components/layout/ProjectLayout.test.tsx` com o harness de teste:
  - `vi.mock('../../services/api')` para que `api.getProject` resolva com `makeProject(...)` (de `frontend/src/test/utils.tsx`), e mock de `../../hooks/useWebSocket` mantendo o `queryKeys` real e fazendo `useWebSocket` retornar `{ connected: true }` (seguir o padrão de mocks já usado em outros testes de `frontend/src/components/`);
  - envolver o `ProjectLayout` no provider de `ShellContext` (ou mockar `useShell` para retornar `{ setProjectStatus: vi.fn() }`) e mockar `../../hooks/useRecentProjects` para retornar `{ ready: false, touch: vi.fn(), remove: vi.fn() }`;
  - helper `renderLayout(project)` que usa `renderWithProviders(<ProjectLayout />, { route: '/projects/p1/kanban', path: '/projects/:projectId/*' })` e espera o `<h1>` com `project.name` aparecer (`findByRole('heading', { level: 1 })`).

**Checkpoint**: o harness renderiza o header com o nome do projeto.

---

## Phase 3: User Story 1 - Ver a descrição do projeto no header (Priority: P1) 🎯 MVP

**Goal**: o header de toda página de projeto mostra a descrição abaixo do nome e não mostra mais o link do repositório; a descrição atualiza sem recarregar ao salvar em Configurações.

**Independent Test**: abrir um projeto com descrição em Kanban, Entregas, Pipelines e Configurações: o header mostra nome + descrição, sem `<a>` nem a URL do repositório.

### Tests for User Story 1 ⚠️

> Escrever primeiro e confirmar que FALHAM antes da implementação.

- [X] T003 [US1] Em `frontend/src/components/layout/ProjectLayout.test.tsx`, adicionar os testes do contrato:
  - **H1**: com `repo_url: 'https://github.com/acme/demo'`, `within(screen.getByRole('banner'))` não tem `queryByRole('link')` nem o texto da URL;
  - **H2**: com `description: 'Plataforma de orquestração de agentes'`, `getByTestId('project-description')` existe dentro do `<header>`, tem esse texto e vem depois do `<h1>` (`h1.compareDocumentPosition(p) & Node.DOCUMENT_POSITION_FOLLOWING`);
  - **H4**: com `description: '<b>teste</b>'`, o texto `<b>teste</b>` aparece literalmente e o header não contém elemento `b`;
  - **H5**: depois de renderizar, chamar `client.setQueryData(queryKeys.project('p1'), { ...project, description: 'nova' })` dentro de `act`, e verificar que o header mostra "nova" (sem remontar);
  - **H6**: repetir H2 com `route: '/projects/p1/settings'` (ou outra rota filha) para cobrir qualquer filho de `/projects/:projectId/*`.

### Implementation for User Story 1

- [X] T004 [US1] Em `frontend/src/components/layout/ProjectLayout.tsx`:
  - remover o `<a href={repoWebUrl(loaded.repo_url)} …>{loaded.repo_url}</a>` do `<header>` e o `import { repoWebUrl } from '../../services/repoUrl'` (manter `frontend/src/services/repoUrl.ts`, ainda usado por `ProjectSettingsForm.tsx`);
  - adicionar `import styled from 'styled-components'` e um styled component `ProjectDescription = styled.p` com `margin: 0`, `color: ${({ theme }) => theme.colors.textMuted}`, `white-space: pre-line`, `overflow-wrap: anywhere` (sem truncamento nem `line-clamp`);
  - logo após o `<h1>`, renderizar `<ProjectDescription data-testid="project-description">{loaded.description}</ProjectDescription>` como filho de texto (nunca `dangerouslySetInnerHTML`). Exibir o texto original, sem trim.
  - Não mexer no `useQuery` de `queryKeys.project(projectId)`: o `setQueryData` de `ProjectSettingsForm.tsx` já atualiza o header (research R2).

**Checkpoint**: T003 passa; US1 funciona sozinha.

---

## Phase 4: User Story 2 - Projeto sem descrição (Priority: P2)

**Goal**: sem descrição, o header mostra só o nome, sem linha vazia nem placeholder.

**Independent Test**: abrir um projeto sem descrição: o header contém só o `<h1>`.

### Tests for User Story 2 ⚠️

- [X] T005 [US2] Em `frontend/src/components/layout/ProjectLayout.test.tsx`, adicionar:
  - **H3**: `it.each([null, '', '   \n '])` — o header não contém `queryByTestId('project-description')` e só tem o `<h1>` como filho;
  - descrição apagada: começar com `description: 'algo'`, fazer `setQueryData` com `description: null` e verificar que o elemento some;
  - descrição cadastrada depois: começar com `null`, fazer `setQueryData` com `description: 'nova'` e verificar que aparece (US2 cenário 2).

### Implementation for User Story 2

- [X] T006 [US2] Em `frontend/src/components/layout/ProjectLayout.tsx`, condicionar a renderização de `ProjectDescription` a `loaded.description?.trim()` ser não vazio (research R3), mantendo o texto original como conteúdo.

**Checkpoint**: T005 passa; US1 e US2 funcionam juntas.

---

## Phase 5: Polish & Cross-Cutting Concerns

- [X] T007 [P] Confirmar H7: `frontend/src/components/projects/ProjectSettingsForm.test.tsx` continua passando e Configurações ainda exibe o link do repositório. Se não houver teste cobrindo o link, adicionar um em `ProjectSettingsForm.test.tsx`.
- [X] T008 Rodar `cd frontend && npm run typecheck && npm test` (inclui `npm test -- ProjectLayout ProjectSettingsForm`); tudo verde, sem import não usado.
- [ ] T009 Executar a validação manual de [quickstart.md](quickstart.md#validação-manual) (passos 1–5: US1 em todas as páginas, atualização ao salvar, descrição apagada, texto longo / quebras de linha / `<b>teste</b>`, link do repo em Configurações).

---

## Dependencies & Execution Order

- **Setup (T001)** → **Foundational (T002)** → **US1 (T003 → T004)** → **US2 (T005 → T006)** → **Polish (T007–T009)**.
- US2 depende de US1 porque as duas mudam o mesmo trecho de `ProjectLayout.tsx` e o mesmo arquivo de teste; não há paralelismo real entre elas.
- Dentro de cada história: teste primeiro (deve falhar), depois a implementação.

### Parallel Opportunities

- T007 ([P]) mexe só em `ProjectSettingsForm.test.tsx` e pode rodar em paralelo com T003–T006.
- As demais tarefas tocam `ProjectLayout.tsx` / `ProjectLayout.test.tsx` e são sequenciais.

```text
# Exemplo:
Agente A: T003 → T004 → T005 → T006   (ProjectLayout.*)
Agente B: T007                         (ProjectSettingsForm.test.tsx)
```

## Implementation Strategy

### MVP First (User Story 1)

1. T001–T002.
2. T003 (falha) → T004 (passa).
3. **Parar e validar**: header mostra a descrição, sem link do repo. Já entrega o objetivo principal.

### Incremental Delivery

1. Adicionar US2 (T005–T006): header limpo sem descrição.
2. Polish (T007–T009) e PR único — a entrega é pequena (1 componente + 1 teste).
