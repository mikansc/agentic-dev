# Implementation Plan: Descrição do Projeto no Header

**Branch**: `008-header-project-description` (trabalho em `main`, sem branch criada) | **Date**: 2026-10-25 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/008-header-project-description/spec.md`

## Summary

O header compartilhado pelas páginas de projeto (`ProjectLayout`) troca o link do repositório pela
descrição do projeto. A mudança é só no frontend: o campo `Project.description` (`string | null`) já
vem de `GET /projects/{id}`, e a edição em Configurações já grava o projeto atualizado no cache do
React Query (`queryClient.setQueryData(queryKeys.project(id), updated)`). Por isso o header, que lê a
mesma query, atualiza sem recarregar. A descrição é renderizada como nó de texto do React (sem
`dangerouslySetInnerHTML`), num styled component com `white-space: pre-line` e `overflow-wrap: anywhere`.
Ela só aparece quando tem conteúdo depois de `trim()`.

## Technical Context

**Language/Version**: TypeScript (strict), React 19

**Primary Dependencies**: Styled Components, @tanstack/react-query v5, react-router

**Storage**: N/A (sem mudança de schema; `projects.description` já existe)

**Testing**: Vitest + Testing Library (`renderWithProviders` em `frontend/src/test/utils.tsx`)

**Target Platform**: navegador (SPA servida pelo Vite)

**Project Type**: web application (frontend + backend). Só o frontend muda.

**Performance Goals**: header reflete a nova descrição em até 2 s depois de salvar (SC-003). A atualização do cache é síncrona no `onSuccess`.

**Constraints**: sem Tailwind; estilos via Styled Components e tema; texto simples, sem marcação

**Scale/Scope**: 1 componente alterado (`ProjectLayout.tsx`) e 1 arquivo de teste novo

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Avaliação |
|-----------|-----------|
| I. Cloud Control Plane & Local Runner Security | ✅ Não toca no runner nem no protocolo. |
| II. Event-Driven Reactive Kanban | ✅ Sem impacto. |
| III. Delivery Phasing | ✅ Sem impacto. |
| IV. Stack (React 19 + TS + Styled Components, sem Tailwind) | ✅ Estilo novo é um styled component que usa `theme.colors.textMuted`. |
| V. Test-First & Observability | ✅ Nenhum endpoint ou contrato WS muda, então não há pytest novo. Teste Vitest cobre o header. TS strict mantido. |
| Governança (ADR para schema/protocolo/stack) | ✅ Nenhuma mudança estrutural, então não precisa de ADR. |

**Resultado**: passa. Re-check pós-design: passa (o design não introduziu dependências nem contratos novos).

## Project Structure

### Documentation (this feature)

```text
specs/008-header-project-description/
├── plan.md              # Este arquivo
├── research.md          # Phase 0
├── data-model.md        # Phase 1
├── quickstart.md        # Phase 1
├── contracts/
│   └── project-header.md  # Contrato de UI do header
├── checklists/
│   └── requirements.md
└── tasks.md             # Phase 2 (/speckit-tasks — não criado aqui)
```

### Source Code (repository root)

```text
frontend/src/
├── components/layout/
│   ├── ProjectLayout.tsx        # ALTERAR: remove <a> do repo, adiciona descrição
│   └── ProjectLayout.test.tsx   # NOVO: cobre US1/US2 e atualização via cache
├── components/projects/
│   └── ProjectSettingsForm.tsx  # SEM MUDANÇA: já mostra o repo e atualiza o cache
└── services/
    └── repoUrl.ts               # SEM MUDANÇA: continua usado por ProjectSettingsForm
```

**Structure Decision**: web application existente (`backend/` + `frontend/`). A entrega fica restrita a
`frontend/src/components/layout/`. O import de `repoWebUrl` sai de `ProjectLayout.tsx`, mas o módulo
continua em uso em `ProjectSettingsForm.tsx` (FR-007).

## Complexity Tracking

Sem violações; nada a justificar.
