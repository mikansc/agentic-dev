---

description: "Task list for feature 015-board-intro-text"
---

# Tasks: Texto de contexto na página do Board

**Input**: Design documents from `/specs/015-board-intro-text/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/board-page-ui.md, quickstart.md

**Tests**: Incluídos. A Constituição V (Test-First) e o plan/research (R6) pedem que `frontend/src/pages/BoardPage.test.tsx` seja estendido. Layout em px (SC-001, SC-002, SC-004) não é verificável em jsdom e fica na validação manual do quickstart.

**Organization**: Tarefas agrupadas por user story. Toda a mudança está em dois arquivos (`BoardPage.tsx` e `BoardPage.test.tsx`), então há pouco paralelismo.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Pode rodar em paralelo (arquivos diferentes, sem dependências)
- **[Story]**: User story da tarefa (US1, US2)

## Path Conventions

- **Web app**: `frontend/src/` (só o frontend muda)

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Nenhuma infraestrutura nova. Não há dependências, configurações nem estrutura a criar.

- [ ] T001 Confirmar a linha de base rodando `npx vitest run src/pages/BoardPage.test.tsx` em `frontend/` (o caso existente "offers a new card button even on an empty board" deve passar antes de qualquer mudança)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Nenhum pré-requisito bloqueante. A `Row` de `frontend/src/styles/ui.ts` já oferece `$justify`, `align-items: center` e `flex-wrap: wrap`; o tema já tem `colors.textMuted`. Fase vazia.

**Checkpoint**: Pode começar a User Story 1.

---

## Phase 3: User Story 1 - Entender a página do Board ao abri-la (Priority: P1) 🎯 MVP

**Goal**: Exibir um texto fixo em pt-BR à esquerda do botão "+ Novo card", na mesma linha e centralizado verticalmente com ele, no tom `textMuted` da descrição do projeto no header.

**Independent Test**: Abrir `/projects/<id>/board` e ver o texto à esquerda e o botão à direita na mesma linha; clicar no botão abre o diálogo "Novo card" como antes.

### Tests for User Story 1 ⚠️

> **NOTE: Escrever o teste ANTES da implementação e confirmar que ele FALHA**

- [ ] T002 [US1] Adicionar em `frontend/src/pages/BoardPage.test.tsx` o caso `it('shows the board intro text before the new card button', ...)`, com os mesmos mocks do caso existente (`api.getBoard` → `[]`, `api.getPipeline` → `emptyPipeline()`, `api.listDeliveries` → `[]`) e `renderWithProviders(withProject(<BoardPage />), { route: '/projects/p1/board' })`. Verificar: (a) `await screen.findByText('Acompanhe a execução dos cards do projeto. Cada coluna é uma etapa: ao mover um card, os agentes daquela coluna entram em ação.')` existe e é um elemento `P` (`tagName === 'P'`), não um heading (contrato C1); (b) o texto vem antes do botão `getByRole('button', { name: /novo card/i })` no DOM, usando `intro.compareDocumentPosition(button) & Node.DOCUMENT_POSITION_FOLLOWING` (contrato C2). Rodar `npx vitest run src/pages/BoardPage.test.tsx` e confirmar que o novo caso falha

### Implementation for User Story 1

- [ ] T003 [US1] Em `frontend/src/pages/BoardPage.tsx`, importar `styled` de `styled-components` e criar o componente local `const BoardIntro = styled.p` com `margin: 0;`, `color: ${({ theme }) => theme.colors.textMuted};`, `flex: 1 1 320px;` e `min-width: 0;` (research R3, contrato C5). Não definir `font-size` (igual a `ProjectDescription` em `frontend/src/components/layout/ProjectLayout.tsx`) nem padding horizontal (contrato C4)
- [ ] T004 [US1] Em `frontend/src/pages/BoardPage.tsx`, criar a constante de módulo `const BOARD_INTRO = 'Acompanhe a execução dos cards do projeto. Cada coluna é uma etapa: ao mover um card, os agentes daquela coluna entram em ação.';` (research R5, FR-002, FR-008)
- [ ] T005 [US1] Em `frontend/src/pages/BoardPage.tsx`, trocar `<Row $justify="flex-end" style={{ marginBottom: 12 }}>` por `<Row $justify="space-between" style={{ marginBottom: 12 }}>` e inserir `<BoardIntro>{BOARD_INTRO}</BoardIntro>` como primeiro filho, antes do `<Button $variant="primary">` (research R2, contratos C2/C3). Manter o botão, o ícone `<Plus size={14} />`, o rótulo "Novo card" e o `onClick` sem mudanças (contrato C7, FR-007)
- [ ] T006 [US1] Rodar `npx vitest run src/pages/BoardPage.test.tsx` em `frontend/` e confirmar que os dois casos passam (o novo de T002 e o existente do botão, SC-005)

**Checkpoint**: User Story 1 funcional e testável sozinha.

---

## Phase 4: User Story 2 - Layout legível em telas estreitas (Priority: P2)

**Goal**: Garantir que, em larguras estreitas, o texto quebra linha e o botão desce para baixo dele, sem sobreposição nem corte.

**Independent Test**: Com o Board aberto, reduzir a janela de 1920px até 360px e confirmar que texto e botão ficam sempre totalmente visíveis e clicáveis.

### Implementation for User Story 2

> Não há código novo: o `flex-wrap: wrap` da `Row` e o `flex: 1 1 320px` + `min-width: 0` do `BoardIntro` (T003) cobrem FR-006. Esta fase só verifica.

- [ ] T007 [US2] Validar manualmente em `frontend/` (`npm run dev`, rota `/projects/<id>/board`) as larguras 1920px, 1024px, 768px e 360px no DevTools: em ≥ 1024px texto e botão ficam na mesma linha (SC-001); abaixo disso o botão desce para baixo do texto, sem sobreposição, corte nem barra de rolagem horizontal (contrato C6, SC-004). Se houver estouro, ajustar só o `BoardIntro` em `frontend/src/pages/BoardPage.tsx`

**Checkpoint**: User Stories 1 e 2 funcionando.

---

## Phase 5: Polish & Cross-Cutting Concerns

**Purpose**: Build, validações manuais restantes do quickstart.

- [ ] T008 Rodar `npm run build` em `frontend/` (tsc strict + vite build) e confirmar que não há erros de tipo
- [ ] T009 Executar a validação manual de `specs/015-board-intro-text/quickstart.md`: alinhamento da borda esquerda do `<p>` com a primeira coluna e com o `<h1>` do header, diferença de 0px (C4, SC-002); cor igual à descrição do projeto no header (C5); texto presente com board vazio e com projeto sem descrição (edge cases); clique em "+ Novo card" abre o diálogo (C7)

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: sem dependências
- **Foundational (Phase 2)**: vazia
- **User Story 1 (Phase 3)**: depende de T001
- **User Story 2 (Phase 4)**: depende de T003 e T005 (verifica o layout criado em US1)
- **Polish (Phase 5)**: depende de US1 e US2

### User Story Dependencies

- **US1 (P1)**: independente
- **US2 (P2)**: só verifica o resultado de US1; não tem código próprio

### Within User Story 1

- T002 (teste falhando) → T003, T004 → T005 → T006
- T003, T004 e T005 mexem no mesmo arquivo, então rodam em sequência

### Parallel Opportunities

- Pouco paralelismo, porque só há dois arquivos. T002 (`BoardPage.test.tsx`) pode ser escrito em paralelo com T003/T004 (`BoardPage.tsx`) se a pessoa abrir mão do test-first estrito.
- T008 (build) e T009 (validação manual) podem rodar em paralelo.

---

## Parallel Example: User Story 1

```bash
# Arquivos diferentes, se o test-first estrito não for exigido:
Task: "T002 Adicionar caso do texto de contexto em frontend/src/pages/BoardPage.test.tsx"
Task: "T003 Criar BoardIntro em frontend/src/pages/BoardPage.tsx"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. T001: linha de base
2. T002–T006: texto + layout `space-between`, teste passando
3. **STOP and VALIDATE**: abrir `/board` e conferir texto à esquerda e botão à direita

### Incremental Delivery

1. US1 → resolve o problema do botão solto (MVP)
2. US2 → confirma que telas estreitas não quebram
3. Polish → build e roteiro manual completo

---

## Notes

- Total: 9 tarefas, com 2 arquivos de código alterados (`frontend/src/pages/BoardPage.tsx`, `frontend/src/pages/BoardPage.test.tsx`)
- Nenhuma mudança no header (`ProjectLayout.tsx`), em `Board.tsx`, em `ui.ts`, no backend ou em outras páginas
- Sem Tailwind; estilo só via Styled Components e tokens do tema (Constituição IV)
