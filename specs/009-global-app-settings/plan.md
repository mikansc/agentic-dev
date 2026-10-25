# Implementation Plan: Configuração Global do Aplicativo

**Branch**: `009-global-app-settings` | **Date**: 2026-10-25 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/009-global-app-settings/spec.md`

## Summary

Criar a página **Configurações globais**, em `/settings`, acessível por um botão de engrenagem na navbar em todas as páginas. A primeira versão tem duas seções:

- **Instância → Nome da instância**: exibido na marca da navbar e como sufixo do título das abas;
- **Novos projetos → Avanço automático padrão**: um interruptor por coluna com coluna seguinte (Backlog, To Do, Doing, Review, Staging), copiado para cada projeto criado depois.

Todos os usuários veem a página; só quem tem `settings.manage` (administradores) altera, salva, descarta e restaura padrões.

**Abordagem técnica** (ver [research.md](research.md)):

- Backend: tabela `app_settings` de linha única (migração `0005`, [ADR-0006](adr-0006-global-app-settings.md)), com `instance_name` nulo significando "seguir `AGENTIC_APP_NAME`" (R1, R2). Endpoints `GET/PUT /api/v1/settings` e `POST /api/v1/settings/reset` (R5), permissão nova `settings.manage` (R6). `create_project` passa a ler o avanço automático padrão (R4).
- Frontend: rota `/settings` dentro de `AppShell` e fora do layout de projeto, o que já remove a sidebar (R7). O hook `useAppSettings` (React Query) alimenta a marca da navbar, o `useDocumentTitle` e o formulário. Salvar atualiza o cache, e o nome novo aparece na hora (R8). O formulário segue o padrão de `ProjectSettingsForm` (R9).

## Technical Context

**Language/Version**: TypeScript 5.9 (strict) com React 19 no frontend; Python 3.12 no backend.

**Primary Dependencies**: já existentes: react-router, styled-components 6, @tanstack/react-query 5, lucide-react, axios; FastAPI, Pydantic v2, SQLAlchemy 2.0 async, Alembic. Nenhuma dependência nova.

**Storage**: PostgreSQL. Nova tabela `app_settings` (linha única), migração `0005`. Tabelas existentes não mudam.

**Testing**: pytest + `TestClient` (backend: `tests/test_app_settings.py` novo, `test_migrations.py`, `test_permissions.py`, `test_projects.py`); Vitest + Testing Library + jsdom (frontend).

**Target Platform**: navegadores desktop modernos, utilizável a partir de 375 px; servidor no container Docker existente.

**Project Type**: aplicação web (SPA React + API FastAPI).

**Performance Goals**: novo valor em vigor em ≤ 2 s após salvar (SC-003); na prática, imediato no retorno do `PUT` (atualização do cache). O `GET /settings` é uma leitura por chave primária, feita uma vez por carregamento da SPA.

**Constraints**:
- O valor salvo na tela prevalece sobre o ambiente; o ambiente só define o valor inicial (FR-012).
- Padrões de novos projetos nunca alteram projetos existentes (SC-005).
- Servidor recusa (403) gravações sem `settings.manage` (FR-009).
- Sem aviso de alterações não salvas ao sair; sem histórico nem autor das alterações.
- Sem Tailwind (constituição IV).

**Scale/Scope**: 1 tabela + 1 migração, 1 modelo, 2 schemas, 1 serviço, 1 router com 3 endpoints, 1 permissão nova, ajuste em `create_project`; no frontend, 1 rota, 1 página, 1 formulário, 1 hook, ajustes em `Navbar`, `useDocumentTitle`, `paths.ts`, `AppRoutes.tsx`, `api.ts`, `types/api.ts`.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Avaliação | Status |
|---|---|---|
| **I. Cloud Control Plane & Local Runner Security** | Nada muda no runner, no protocolo nem nos tokens. | ✅ |
| **II. Event-Driven Reactive Kanban** | O toggle `auto_advance` por coluna e por projeto continua igual; a feature só define o valor inicial das colunas de projetos novos. `production` continua sem avanço. | ✅ |
| **III. Delivery Phasing & Spec-Driven Workflow** | Fases e pipelines intactos (fases padrão de novos projetos estão fora do escopo). | ✅ |
| **IV. Strict Technology Stack** | React 19 + TypeScript + styled-components; FastAPI + Pydantic v2 estrito + SQLAlchemy async + Alembic. Nenhuma dependência nova. A mudança de schema é registrada no [ADR-0006](adr-0006-global-app-settings.md), conforme a governança. | ✅ |
| **V. Test-First & Real-Time Observability** | Os 3 endpoints novos e o efeito em `POST /projects` têm casos pytest definidos em [contracts/settings-api.md](contracts/settings-api.md); a migração tem teste. TypeScript strict e mypy mantidos. Não há stream novo de agentes. | ✅ |

**Pós-design (Phase 1)**: reavaliado após data-model e contratos. Sem violações. A única mudança estrutural (tabela `app_settings`) tem ADR; o protocolo do runner não muda.

## Project Structure

### Documentation (this feature)

```text
specs/009-global-app-settings/
├── spec.md
├── plan.md                          # este arquivo
├── research.md                      # R1–R10
├── data-model.md                    # AppSettings, efeito em Project, Permission, estado do formulário
├── quickstart.md
├── adr-0006-global-app-settings.md
├── contracts/
│   ├── settings-api.md              # GET/PUT /settings, POST /settings/reset, testes pytest
│   └── ui-global-settings.md        # rota, navbar, título, página, estados, testes Vitest
├── checklists/requirements.md
└── tasks.md                         # /speckit-tasks (ainda não criado)
```

### Source Code (repository root)

```text
backend/
├── alembic/versions/0005_app_settings.py   # novo: tabela + linha id=1 + CHECK
├── app/models/app_settings.py              # novo: AppSettings
├── app/models/__init__.py                  # + AppSettings
├── app/schemas/app_settings.py             # novo: AppSettingsRead, AppSettingsUpdate (estrito)
├── app/services/app_settings.py            # novo: get_effective, update, reset, advanceable_columns()
├── app/api/v1/settings.py                  # novo: GET/PUT /settings, POST /settings/reset
├── app/main.py                             # + settings.router
├── app/core/permissions.py                 # + Permission.SETTINGS_MANAGE
├── app/services/projects.py                # create_project usa o auto_advance padrão
└── tests/
    ├── test_app_settings.py                # novo: casos 1–11 do contrato
    ├── test_migrations.py                  # + caso 12 (0005)
    └── test_projects.py                    # (opcional) regressão do create_project

frontend/src/
├── routes/
│   ├── paths.ts                            # + GLOBAL_SETTINGS_PATH = '/settings', GLOBAL_SETTINGS_LABEL
│   ├── AppRoutes.tsx                       # + <Route path="settings" element={<GlobalSettingsPage />} />
│   └── AppRoutes.test.tsx                  # + /settings sem sidebar; rota do projeto intacta
├── pages/
│   └── GlobalSettingsPage.tsx              # novo: título da aba + estados de carregamento + formulário
├── components/settings/
│   ├── GlobalSettingsForm.tsx              # novo: seções Instância e Novos projetos, salvar/descartar/restaurar
│   └── GlobalSettingsForm.test.tsx         # novo
├── components/layout/
│   └── Navbar.tsx                          # marca com instance_name; botão "Configurações globais"
├── hooks/
│   ├── useAppSettings.ts                   # novo: query appSettings (staleTime Infinity)
│   ├── useDocumentTitle.ts                 # sufixo = instance_name
│   └── useWebSocket.ts                     # + queryKeys.appSettings
├── services/api.ts                         # + getSettings, updateSettings, resetSettings
└── types/api.ts                            # + AppSettings, AdvanceableColumn; Permission + 'settings.manage'
```

**Structure Decision**: segue as divisões das features 005 e 006.

- **Backend**: model, schema, serviço e router próprios para `app_settings`, como os outros domínios. A regra "valor em vigor" fica no serviço, não no router.
- **Frontend**: `pages/` tem o adaptador fino rota → componente. O formulário fica em `components/settings/`, ao lado de `PipelineSettings`; não vai para `components/projects/` porque não pertence a projeto. A rota global fica em `AppRoutes` como irmã de `projects/:projectId`, então `parseProjectPath` não a reconhece e o `AppShell` não mostra a sidebar.

## Implementation Notes

1. **Ordem sugerida**:
   1. backend: migração + modelo + serviço + endpoints + permissão + testes (independente do frontend);
   2. `create_project` lendo o padrão + teste (US2-8);
   3. frontend: tipos, api, `useAppSettings`, rota `/settings` com placeholder, botão na navbar (entrega a US1);
   4. marca e título com `instance_name` (US1-6, FR-004);
   5. `GlobalSettingsForm` com edição, validação, salvar, descartar e somente leitura (US2);
   6. Restaurar padrões com `Modal` (US3).
2. **Migração `0005`**: não importa `KanbanColumn` (congelar valores na migração, como em `0004`); insere `{"id": 1, "instance_name": None, "new_project_auto_advance": {}}`. Downgrade: `drop_table`.
3. **Serviço**: `get_or_create(session)` faz `session.get(AppSettings, 1)` e cria a linha se faltar (bancos de teste com `create_all`). `effective(row)` resolve o nome com `get_settings().app_name` e monta o mapa só com `advanceable_columns() = [c for c in KanbanColumn if c.next()]`.
4. **Schema estrito**: `AppSettingsUpdate` com `model_config = ConfigDict(strict=True, extra="forbid")`; validador de `instance_name` faz `strip()` e confere 1–60; validador do mapa confere `set(keys) == set(advanceable_columns())`. Os erros saem no formato 422 padrão do FastAPI, com `loc` usado pelo frontend.
5. **create_project**: `auto = (await app_settings.effective_for(session)).new_project_auto_advance`, depois `ColumnConfig(column=col, auto_advance=auto.get(col, False))`. `production` nunca está no mapa, logo fica `false`.
6. **Navbar**: `const { data } = useAppSettings()`; marca mostra `data?.instance_name` (enquanto carrega, só o ícone, sem texto provisório); o botão `Link` usa `Button` com `$variant="ghost"`, `aria-label`/`title` "Configurações globais" e `aria-current` via `useMatch(GLOBAL_SETTINGS_PATH)`.
7. **useDocumentTitle**: lê `useAppSettings().data?.instance_name` e junta só se definido. `AppRoutes.test.tsx`, que hoje espera o sufixo fixo "Agentic Dev", passa a usar um mock de `getSettings`.
8. **Após salvar/restaurar**: `queryClient.setQueryData(queryKeys.appSettings, resposta)`, reinicializar o formulário com a resposta e mostrar "Alterações salvas"/"Padrões restaurados" em `role="status"`.
9. **Somente leitura**: decidido por `usePermissions().can('settings.manage')`. Enquanto `/me` carrega, `can` devolve `false`, então a página começa somente leitura e libera a edição quando a permissão chega (nunca o contrário).

## Complexity Tracking

Sem violações da constituição.
