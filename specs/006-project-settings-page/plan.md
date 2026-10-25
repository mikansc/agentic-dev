# Implementation Plan: Página de Configurações do Projeto

**Branch**: `006-project-settings-page` | **Date**: 2026-10-25 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/006-project-settings-page/spec.md`

## Summary

Adicionar a página **Configurações** do projeto, em `/projects/:projectId/settings`, acessível por um novo item no fim da sidebar. A página tem:

- um formulário com **Nome** e **Descrição** editáveis, com Salvar e "Descartar alterações";
- o **Repositório** num campo somente leitura, com um botão de link que abre o repositório numa nova aba (convertendo URLs SSH para a URL web do GitHub).

**Abordagem técnica** (ver [research.md](research.md)):

- Frontend: nova seção `settings` em `routes/paths.ts`, então a troca de projeto mantém a página (R1). A página é fina (`SettingsPage`) sobre um componente `ProjectSettingsForm` com estado local inicializado do projeto já carregado pelo `ProjectLayout` (R2).
- Salvar usa o `PATCH /api/v1/projects/{id}` já existente, enviando só `name` e `description`. No sucesso, o cache do React Query de `project(id)` e `projects` é atualizado, o que propaga o novo nome para navbar, seletor, recentes, tabela, cabeçalho e título da aba sem recarregar (R3).
- Backend: só endurecimento de validação no `ProjectUpdate`/`ProjectCreate` (nome com espaços removidos e não nulo, descrição em branco vira `null`), com testes pytest (R4). Nenhuma migração, nenhum endpoint novo.
- Utilitário `repoWebUrl()` compartilhado entre a página e o link do cabeçalho do projeto (R5).

## Technical Context

**Language/Version**: TypeScript 5.9 (strict) com React 19.3 no frontend; Python 3.12 no backend.

**Primary Dependencies**: já existentes: react-router 8, styled-components 6, @tanstack/react-query 5, lucide-react, axios; FastAPI + Pydantic v2 no backend. Nenhuma dependência nova.

**Storage**: PostgreSQL, tabela `projects` existente (colunas `name`, `description`). Sem migração.

**Testing**: Vitest 5 + Testing Library + jsdom (frontend); pytest + `TestClient` (backend, `tests/test_projects.py`).

**Target Platform**: navegadores desktop modernos, utilizável a partir de 375 px; servidor no container Docker existente.

**Project Type**: aplicação web (SPA React + API FastAPI).

**Performance Goals**: novo nome visível na navbar/cabeçalho em ≤ 2 s após salvar (SC-003); na prática, é imediato no retorno do PATCH.

**Constraints**:
- Salvar não altera `repo_url`, `default_branch` nem tokens (FR-009, SC-005): o cliente envia só `name` e `description`.
- Sem aviso de alterações não salvas ao sair (padrão de Pipelines).
- Sem Tailwind (constituição IV).

**Scale/Scope**: 1 rota nova, 1 página e 1 componente de formulário novos, 1 utilitário, ajustes em `paths.ts`, `Sidebar.tsx`, `ProjectLayout.tsx`, `api.ts`; 2 schemas do backend com validadores novos.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Avaliação | Status |
|---|---|---|
| **I. Cloud Control Plane & Local Runner Security** | Nada muda no runner, no protocolo nem nos tokens. A página não exibe nem altera o token. | ✅ |
| **II. Event-Driven Reactive Kanban** | Kanban, colunas e `auto_advance` intactos. | ✅ |
| **III. Delivery Phasing & Spec-Driven Workflow** | Fases e pipelines intactos. | ✅ |
| **IV. Strict Technology Stack** | React 19 + TypeScript + styled-components; FastAPI + Pydantic v2. Nenhuma dependência nova. Sem mudança de schema de banco (nenhum ADR exigido). | ✅ |
| **V. Test-First & Real-Time Observability** | O comportamento do endpoint REST alterado (validação do PATCH/POST) ganha casos pytest definidos em [contracts/project-update-api.md](contracts/project-update-api.md). TypeScript strict e mypy mantidos. | ✅ |

**Pós-design (Phase 1)**: reavaliado após data-model e contratos. Não há violações: nenhum schema, migração ou protocolo novo; a mudança de validação do backend é coberta por testes.

## Project Structure

### Documentation (this feature)

```text
specs/006-project-settings-page/
├── spec.md
├── plan.md                         # este arquivo
├── research.md                     # R1–R8
├── data-model.md                   # Project (campos editáveis), SettingsFormState
├── quickstart.md
├── contracts/
│   ├── project-update-api.md       # PATCH /projects/{id}: campos, normalização, erros, testes
│   └── ui-settings-page.md         # rota, item da sidebar, formulário, link do repositório
├── checklists/requirements.md
└── tasks.md                        # /speckit-tasks (ainda não criado)
```

### Source Code (repository root)

```text
frontend/src/
├── routes/
│   ├── paths.ts                        # + 'settings' em Section e SECTION_LABELS ("Configurações")
│   ├── paths.test.ts                   # + caso de switchProjectPath para settings
│   └── AppRoutes.tsx                   # + <Route path="settings" element={<SettingsPage />} />
├── pages/
│   └── SettingsPage.tsx                # novo: título da aba + <ProjectSettingsForm project=…>
├── components/projects/
│   ├── ProjectSettingsForm.tsx         # novo: Nome, Descrição, Repositório (readOnly) + link, Salvar/Descartar
│   └── ProjectSettingsForm.test.tsx    # novo
├── components/layout/
│   ├── Sidebar.tsx / .test.tsx         # + item settings (ícone Settings, distinto do Settings2 de Pipelines)
│   └── ProjectLayout.tsx               # link do cabeçalho passa a usar repoWebUrl()
├── services/
│   ├── api.ts                          # + updateProject(id, { name, description })
│   ├── repoUrl.ts                      # novo: repoWebUrl()
│   └── repoUrl.test.ts                 # novo
└── types/api.ts                        # + ProjectUpdate

backend/
├── app/schemas/project.py              # validadores: name strip/não nulo; description em branco → None
└── tests/test_projects.py              # casos do contrato project-update-api
```

**Structure Decision**: segue a divisão criada na feature 005. `pages/` tem o adaptador fino rota → componente, e o formulário fica em `components/projects/`, ao lado de `ProjectForm` e `RunnerSetup`. A conversão de URL do repositório vai para `services/`, porque é lógica pura reutilizada pelo cabeçalho e pela página. No backend, só os schemas mudam; o serviço `update_project` continua aplicando `exclude_unset`.

## Implementation Notes

1. **Ordem sugerida**:
   1. backend: validadores + testes (independente do frontend);
   2. `paths.ts`, rota e `SettingsPage` com um placeholder, item na sidebar (entrega a US2);
   3. `ProjectSettingsForm` com edição e salvamento + atualização do cache (entrega a US1);
   4. `repoWebUrl()` + campo de repositório e link; reaproveitar no cabeçalho (entrega a US3).
2. **Estado do formulário**: `useState` inicializado de `project` (que já está carregado quando a página monta, porque o `ProjectLayout` só renderiza o `Outlet` depois do carregamento). Como `ProjectLayout` usa `key={projectId}`, trocar de projeto remonta o formulário com os dados novos; não é preciso efeito de sincronização.
3. **Dirty check**: compara `name.trim()` com `project.name` e `normalizeDescription(description)` com `project.description ?? null`. Salvar e Descartar ficam desabilitados quando não há diferença; Salvar também durante `isPending`.
4. **Após salvar**: `queryClient.setQueryData(queryKeys.project(id), updated)` e `setQueryData(queryKeys.projects, list => list.map(...))`, seguido de `invalidateQueries({ queryKey: queryKeys.projects })`. Depois, reinicializar o formulário a partir do `updated` e mostrar "Alterações salvas" num `role="status"`. Uma nova edição apaga a mensagem.
5. **Payload**: sempre `{ name: name.trim(), description: normalizeDescription(description) }`, nunca `repo_url` nem `default_branch`.
6. **Link do repositório**: `<a href={repoWebUrl(url)} target="_blank" rel="noopener noreferrer" aria-label="Abrir repositório em nova aba">`, com estilo de botão e ícone `ExternalLink`. O campo usa `readOnly`, não `disabled`, para continuar focável e copiável.
7. **Backend**: o validador de `name` em `ProjectUpdate` rejeita `None` explícito (hoje causaria erro 500 ao gravar `NULL`) e strings só com espaços. `description` em branco vira `None` em `ProjectCreate` e `ProjectUpdate`.

## Complexity Tracking

Sem violações da constituição.
