---

description: "Task list for 006-project-settings-page"
---

# Tasks: Página de Configurações do Projeto

**Input**: Design documents from `/specs/006-project-settings-page/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

**Tests**: Incluídos.
- A constituição (princípio V) exige testes pytest para o comportamento REST alterado. O [contracts/project-update-api.md](contracts/project-update-api.md) lista os casos obrigatórios.
- O [contracts/ui-settings-page.md](contracts/ui-settings-page.md) lista os testes Vitest obrigatórios.

**Organization**: As tarefas estão agrupadas por história de usuário.
- A Phase 2 cria a rota `/projects/:projectId/settings` com uma página provisória e o cliente da API. É pré-requisito das três histórias.
- A US1 entrega o formulário de edição.
- A US2 entrega o item na sidebar.
- A US3 entrega o campo de repositório e o link.
- A US1 e a US2 podem ser feitas em paralelo depois da Phase 2. A US3 adiciona campos ao formulário da US1.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: pode rodar em paralelo (arquivos diferentes, sem dependência de tarefas incompletas)
- **[Story]**: história de usuário da tarefa (US1–US3, ver [spec.md](spec.md))

## Path Conventions

- Projetos afetados: `frontend/` e `backend/` (só schemas e testes). O `runner/` não muda.
- Rótulos de interface em português, exatamente como em [contracts/ui-settings-page.md](contracts/ui-settings-page.md).
- Estilo:
  - apenas styled-components e o `theme` existente (`frontend/src/styles/theme.ts`);
  - reaproveitar `Button`, `Input`, `TextArea`, `Label`, `Row`, `Muted`, `ErrorText` e `Panel` de `frontend/src/styles/ui.ts`;
  - ícones de `lucide-react`.
- Testes do frontend usam `renderWithProviders` de `frontend/src/test/utils.tsx`, com o `ProjectContext` e a opção `route` quando houver navegação.
- Comandos de teste em [quickstart.md](quickstart.md#testes-automatizados).

---

## Phase 1: Setup

**Purpose**: Garantir uma base verde antes das mudanças.

- [X] T001 Run the baseline suites and record any pre-existing failure before changing code: `cd backend && pytest`, then `cd frontend && npx vitest run && npx tsc --noEmit` (see [quickstart.md](quickstart.md#testes-automatizados)).

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Rota e página provisória de Configurações e cliente da API de atualização. Ao final, `/projects/:id/settings` abre uma página com o título correto, e a troca de projeto mantém a página.

**⚠️ CRITICAL**: Nenhuma história começa antes desta fase.

- [X] T002 [P] Add `'settings'` to the `Section` union and `settings: 'Configurações'` to `SECTION_LABELS` in `frontend/src/routes/paths.ts` (`SECTIONS` derives from the labels, so `parseProjectPath`/`switchProjectPath` pick it up automatically).
- [X] T003 [P] Add `ProjectUpdate` (`{ name?: string; description?: string | null }`) to `frontend/src/types/api.ts`, and `updateProject: (id: string, body: ProjectUpdate) => data<Project>(http.patch(\`/projects/${id}\`, body))` next to `getProject` in `frontend/src/services/api.ts`.
- [X] T004 [P] Add cases to `frontend/src/routes/paths.test.ts`:
  - `projectPath(id, 'settings') === '/projects/<id>/settings'`;
  - `parseProjectPath('/projects/A/settings')` returns `section: 'settings'`;
  - `switchProjectPath('/projects/A/settings', 'B') === '/projects/B/settings'`.
- [X] T005 Create `frontend/src/pages/SettingsPage.tsx`, following `frontend/src/pages/AgentsPage.tsx`. It reads `project` from `useProjectContext()`, calls `useDocumentTitle(SECTION_LABELS.settings, project.name)`, and for now renders an `<h2>Configurações do projeto</h2>` placeholder (depends on T002).
- [X] T006 Register `<Route path="settings" element={<SettingsPage />} />` inside `projects/:projectId` in `frontend/src/routes/AppRoutes.tsx`, after `runner` and before the `*` catch-all (depends on T005).
- [X] T007 Add a case to `frontend/src/routes/AppRoutes.test.tsx`: opening `/projects/<id>/settings` renders the settings page, without redirecting to `board`, and sets `document.title` to `Configurações · <nome> · Agentic Dev`. Mock `api.getProject` the same way the existing cases in that file do.

**Checkpoint**: `npx vitest run src/routes` passes. The settings page opens by URL and survives a reload.

---

## Phase 3: User Story 1 - Editar nome e descrição do projeto (Priority: P1) 🎯 MVP

**Goal**: A página de Configurações permite editar nome e descrição, salvar com validação, descartar alterações, e propaga o novo nome por toda a interface sem recarregar.

**Independent Test**: Abrir `/projects/<id>/settings`, mudar nome e descrição e salvar. Conferir os novos valores na página, na navbar, no seletor e no cabeçalho, e depois de recarregar ([quickstart.md](quickstart.md#validação-manual), passos 3–7).

### Tests for User Story 1 ⚠️

> Escreva estes testes primeiro e confirme que falham antes da implementação.

- [X] T008 [P] [US1] Add the backend validation tests from [contracts/project-update-api.md](contracts/project-update-api.md) (cases 1–8) to `backend/tests/test_projects.py`, using the existing `make_project` helper from `tests.conftest`. They cover:
  - name trimmed;
  - whitespace-only name → 422 with the stored name unchanged;
  - `{"name": null}` → 422;
  - 201-character name → 422;
  - blank description → `None`;
  - multiline description preserved;
  - `repo_url`/`default_branch`/`runner_token_prefix` unchanged after a name+description PATCH;
  - POST with a whitespace-only name → 422, and with a blank description → `None`.
- [X] T009 [P] [US1] Create `frontend/src/components/projects/ProjectSettingsForm.test.tsx` with cases 1–7 of [contracts/ui-settings-page.md](contracts/ui-settings-page.md#testes-vitest-obrigatórios):
  1. initial values; Salvar and Descartar disabled;
  2. editing enables Salvar; submit calls `api.updateProject` with exactly `{ name: 'Nome novo', description }` from input `'  Nome novo  '`; "Alterações salvas" shown in `role="status"`;
  3. after saving, `queryClient.getQueryData(queryKeys.project(id))` and `getQueryData(queryKeys.projects)` hold the new name;
  4. whitespace-only name: Salvar disabled and "Informe o nome do projeto." shown;
  5. cleared description sent as `null`;
  6. Descartar restores the saved values;
  7. a rejected `updateProject` shows a `role="alert"` message and keeps the typed values.

  Mock `api.updateProject` with `vi.spyOn`, and seed `queryKeys.projects` in the `QueryClient` before rendering.

### Implementation for User Story 1

- [X] T010 [P] [US1] Harden the validation in `backend/app/schemas/project.py` (research R4):
  - Add a shared `_normalize_name(value)`: strip; raise `ValueError("name must not be blank")` if empty. Add a shared `_normalize_description(value)`: return `None` when `value is None` or `value.strip() == ""`, otherwise return `value` unchanged.
  - Apply both to `ProjectCreate` with `field_validator(..., mode="before")` for description and an after-validator for name. Keep `max_length=200`, so a 201-character name still fails after the strip.
  - In `ProjectUpdate`, apply the same validators, and make `name` reject an explicit `None` (raise `ValueError("name must not be null")`) while still allowing the field to be omitted. `update_project` in `backend/app/services/projects.py` keeps using `exclude_unset`, so it needs no change.
  - Run `pytest tests/test_projects.py` until T008 passes.
- [X] T011 [US1] Create `frontend/src/components/projects/ProjectSettingsForm.tsx` with props `{ project: Project }`, following [data-model.md](data-model.md#settingsformstate-frontend-local-ao-projectsettingsform) and [contracts/ui-settings-page.md](contracts/ui-settings-page.md#formulário-projectsettingsform):
  - `useState` for `name` (initial `project.name`), `description` (initial `project.description ?? ''`), `saved` and `touched`. Do not sync from props with an effect (research R2).
  - Derived values: `normalizedName`, `normalizedDescription`, `nameError` (shown when `touched` or after a submit attempt), `dirty`, `canSave`, `canDiscard`.
  - A `<form>` containing:
    - a heading "Configurações do projeto";
    - labelled `Input` "Nome" (`maxLength={200}`, `aria-invalid`, `aria-describedby` → error id);
    - labelled `TextArea` "Descrição";
    - a `Row` with a submit `Button $variant="primary"` "Salvar" (lucide `Save` icon) and a ghost `Button` "Descartar alterações";
    - a `<Muted role="status">` holding "Alterações salvas" when `saved`;
    - an `<ErrorText role="alert">` with `errorMessage(mutation.error)`.
  - Any edit sets `saved` to `false` and resets the mutation error.
  - Use `ErrorText`/`Muted`, and wrap the form in a `Panel` (from `frontend/src/styles/ui.ts`) for spacing.
- [X] T012 [US1] Wire saving in `frontend/src/components/projects/ProjectSettingsForm.tsx` (research R3):
  - `useMutation({ mutationFn: () => api.updateProject(project.id, { name: normalizedName, description: normalizedDescription }) })`.
  - `onSuccess(updated)`:
    - `queryClient.setQueryData(queryKeys.project(project.id), updated)`;
    - `queryClient.setQueryData<Project[]>(queryKeys.projects, (list) => list?.map((p) => (p.id === updated.id ? updated : p)))`;
    - `void queryClient.invalidateQueries({ queryKey: queryKeys.projects })`;
    - reset `name`/`description` from `updated`, then `setSaved(true)`.
  - Disable Salvar and Descartar while `mutation.isPending`. Descartar restores `project.name` / `project.description ?? ''` and clears `touched` and the error.
- [X] T013 [US1] Replace the placeholder in `frontend/src/pages/SettingsPage.tsx` with `<ProjectSettingsForm project={project} />` (depends on T011).
- [X] T014 [US1] Run `npx vitest run src/components/projects/ProjectSettingsForm.test.tsx src/routes` and `pytest tests/test_projects.py`, and fix until green.

**Checkpoint**: US1 works through the URL `/projects/<id>/settings`. Saving updates the navbar, the switcher and the header immediately.

---

## Phase 4: User Story 2 - Acessar as Configurações pela sidebar (Priority: P1)

**Goal**: Um item "Configurações", no fim da sidebar, leva à página de Configurações do projeto atual.

**Independent Test**: Clicar em "Configurações" na sidebar. A URL deve mudar para `/settings` e o item ficar destacado. Com a sidebar recolhida, deve aparecer o tooltip "Configurações". Trocar de projeto deve manter a página ([quickstart.md](quickstart.md#validação-manual), passos 1–2).

### Tests for User Story 2 ⚠️

- [X] T015 [P] [US2] Extend `frontend/src/components/layout/Sidebar.test.tsx`:
  - the last link in the "Seções do projeto" navigation is "Configurações", with `href` `/projects/<id>/settings`;
  - collapsed, it has `title="Configurações"` and accessible name "Configurações";
  - on route `/projects/<id>/settings` it has `aria-current="page"`.

  Update any existing assertion that counts the sidebar items (4 → 5).

### Implementation for User Story 2

- [X] T016 [US2] In `frontend/src/components/layout/Sidebar.tsx`, import `Settings` from `lucide-react` and append `{ section: 'settings', icon: Settings }` as the last entry of `ITEMS` (research R8). Pipelines keeps `Settings2`. Run `npx vitest run src/components/layout/Sidebar.test.tsx`.

**Checkpoint**: US1 + US2 cover the whole primary flow (reach the page from the sidebar and edit).

---

## Phase 5: User Story 3 - Consultar e abrir o repositório vinculado (Priority: P2)

**Goal**: A página mostra a URL do repositório num campo somente leitura, com um botão de link que abre o repositório numa nova aba. URLs SSH abrem a URL web equivalente.

**Independent Test**: Na página, o campo Repositório não aceita edição mas permite copiar. O botão abre o GitHub numa nova aba, e num projeto SSH abre `https://github.com/<dono>/<repo>` ([quickstart.md](quickstart.md#validação-manual), passo 8).

### Tests for User Story 3 ⚠️

- [X] T017 [P] [US3] Create `frontend/src/services/repoUrl.test.ts` with one case per row of the `repoWebUrl` table in [contracts/ui-settings-page.md](contracts/ui-settings-page.md#repoweburlrepourl-string-string): HTTPS, `.git`, trailing slash, SSH with and without `.git`, and an unknown string returned unchanged.
- [X] T018 [P] [US3] Add case 8 to `frontend/src/components/projects/ProjectSettingsForm.test.tsx`, for a project with `repo_url: 'git@github.com:acme/demo.git'`:
  - the textbox "Repositório" has the `readonly` attribute and shows the SSH URL;
  - the link "Abrir repositório em nova aba" has `href="https://github.com/acme/demo"`, `target="_blank"`, and a `rel` containing `noopener`;
  - typing into the field does not change its value.

### Implementation for User Story 3

- [X] T019 [P] [US3] Create `frontend/src/services/repoUrl.ts` exporting `repoWebUrl(repoUrl: string): string` (research R5). It:
  - converts `git@github.com:<owner>/<repo>(.git)` to `https://github.com/<owner>/<repo>`;
  - strips a trailing `.git` and/or `/` from `https://github.com/...`;
  - returns any other input unchanged.

  Run `npx vitest run src/services/repoUrl.test.ts`.
- [X] T020 [US3] In `frontend/src/components/projects/ProjectSettingsForm.tsx`, add below Descrição (research R6):
  - a labelled `<Input readOnly value={project.repo_url}>` "Repositório";
  - next to it, in a `Row`, a styled anchor that looks like a ghost `Button`: lucide `ExternalLink` icon, `href={repoWebUrl(project.repo_url)}`, `target="_blank"`, `rel="noopener noreferrer"`, `aria-label` and `title` "Abrir repositório em nova aba".

  The repository is not part of the form state or the PATCH payload (depends on T019).
- [X] T021 [US3] In `frontend/src/components/layout/ProjectLayout.tsx`, change the header link `href` to `repoWebUrl(loaded.repo_url)` (the text keeps the stored URL), and `rel` to `noopener noreferrer`. Run `npx vitest run src/components` (depends on T019).

**Checkpoint**: All three stories work independently and together.

---

## Phase 6: Polish & Cross-Cutting Concerns

- [X] T022 [P] Add a row `| \`/projects/<id>/settings\` | Configurações: nome e descrição editáveis; repositório somente leitura |` to the URL table in the "Navegação e URLs" section of `README.md`.
- [X] T023 Run the full suites: `cd backend && pytest && mypy app`, and `cd frontend && npx vitest run && npx tsc --noEmit`. Fix any regression.
- [X] T024 Walk through the manual validation in [quickstart.md](quickstart.md#validação-manual), steps 1–9, using the dev servers in the browser preview. Check the 375 px width, where the Repositório row must not cause horizontal scroll.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: no dependencies.
- **Foundational (Phase 2)**: depends on Setup; blocks every story.
- **US1 (Phase 3)** and **US2 (Phase 4)**: both depend only on Phase 2, and can run in parallel.
- **US3 (Phase 5)**: depends on Phase 2. T020 edits `ProjectSettingsForm.tsx`, so it comes after T011–T012. T017 and T019 can start right after Phase 2.
- **Polish (Phase 6)**: after all desired stories.

### User Story Dependencies

- **US1 (P1)**: independent after Phase 2. The backend part (T008, T010) is independent of all frontend work.
- **US2 (P1)**: independent after Phase 2; touches only `Sidebar.tsx` and its test.
- **US3 (P2)**: `repoUrl.ts` is independent, but its form fields extend the US1 component.

### Within Each User Story

- Tests first; confirm they fail.
- In US1, backend schema (T010) ∥ frontend form (T011 → T012 → T013).
- Each story ends at its checkpoint before moving on.

### Parallel Opportunities

- Phase 2: T002, T003 and T004 touch different files.
- US1: T008 ∥ T009, then T010 ∥ T011.
- US2 (T015–T016) can run entirely in parallel with US1.
- US3: T017 ∥ T018 ∥ T019. T019 can start as soon as Phase 2 ends.
- Polish: T022 ∥ T023.

---

## Parallel Example: User Story 1

```bash
# Tests together:
Task: "T008 backend validation tests in backend/tests/test_projects.py"
Task: "T009 form tests in frontend/src/components/projects/ProjectSettingsForm.test.tsx"

# Then backend and frontend implementation together:
Task: "T010 schema validators in backend/app/schemas/project.py"
Task: "T011 ProjectSettingsForm in frontend/src/components/projects/ProjectSettingsForm.tsx"
```

## Parallel Example: User Story 2 alongside User Story 1

```bash
Task: "T015 Sidebar tests in frontend/src/components/layout/Sidebar.test.tsx"
Task: "T016 Settings item in frontend/src/components/layout/Sidebar.tsx"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1 → Phase 2 (page reachable by URL).
2. Phase 3 (US1): edit and save name/description, with backend validation.
3. **Stop and validate** with quickstart steps 3–7. This is already usable by typing the URL.

### Incremental Delivery

1. Phase 2 → the page exists.
2. + US1 → editing works (MVP).
3. + US2 → reachable from the sidebar (the full primary flow the user asked for).
4. + US3 → repository shown read-only, with the link.
5. Polish → README, full suites, manual check.

### Single-Developer Order

T001 → T002–T007 → T008–T014 → T015–T016 → T017–T021 → T022–T024.

---

## Notes

- [P] = different files, no dependencies on incomplete tasks.
- The form never sends `repo_url` or `default_branch` (FR-009, SC-005).
- Do not add an unsaved-changes guard (out of scope per spec Assumptions).
- No database migration and no new dependency in this feature.
- Commit after each phase checkpoint.
