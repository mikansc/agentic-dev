---

description: "Task list for 017-navbar-center-alignment"
---

# Tasks: Ajustes nos elementos da Navbar

**Input**: Design documents from `specs/017-navbar-center-alignment/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/ui-navbar.md, quickstart.md

**Tests**: o plano (research R7, Princípio V) pede testes estruturais Vitest + Testing Library. Centralização e larguras em pixels não são testáveis no jsdom e ficam na validação manual do `quickstart.md`.

**Organization**: tarefas agrupadas por user story.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: pode rodar em paralelo (arquivos diferentes, sem dependências pendentes)
- **[Story]**: user story da tarefa (US1, US2)
- Todos os caminhos são relativos à raiz do repositório

> **Decisão em aberto (R4)**: em ≤ 520px, o seletor pode encolher abaixo de 180px e o grupo é centralizado no espaço livre, não no centro exato da barra. Isso deixa o SC-001 e o SC-003 inatingíveis em 320px. Se a spec for ajustada via `/speckit-clarify`, nada muda nestas tarefas. Se a decisão for outra, revise T006 e T012.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: nenhuma dependência nova nem configuração. Só confirmar a linha de base.

- [X] T001 Rodar `npm run typecheck` e `npm test -- src/components/layout/Navbar.test.tsx src/components/projects/ProjectSwitcher.test.tsx src/components/projects/RunnerStatusButton.test.tsx` em `frontend/` e anotar o estado atual (tudo verde antes de mudar)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: constantes de layout compartilhadas pelos componentes da navbar (data-model.md)

- [X] T002 Criar `frontend/src/components/layout/navbarLayout.ts` exportando `PROJECT_SWITCHER_WIDTH = 180`, `NAVBAR_COMPACT_MAX = 900` e `NAVBAR_NARROW_MAX = 520` (números em px, com um comentário curto citando research R3/R4 e que os valores vêm de larguras estimadas, a confirmar no quickstart cenários 7 e 8)

**Checkpoint**: constantes disponíveis; US1 e US2 podem começar

---

## Phase 3: User Story 1 - Controles de projeto centralizados na navbar (Priority: P1) 🎯 MVP

**Goal**: marca à esquerda, `Pill` + `UserMenu` à direita e o grupo seletor + "Novo projeto" + status do runner no centro exato da barra (acima de 520px), sem sobreposição em nenhuma largura.

**Independent Test**: quickstart cenários 1, 4, 5, 6, 7 e 8. O `offset` do snippet de console fica entre −2 e 2 em 1920, 1280, 768 e 600px e não muda ao alternar "Tempo real"/"Reconectando…".

### Tests for User Story 1

- [X] T003 [US1] Em `frontend/src/components/layout/Navbar.test.tsx`, adicionar testes estruturais (contrato `contracts/ui-navbar.md`): (a) `getByTestId('navbar-center')` contém, nesta ordem, o botão do seletor (`aria-haspopup="menu"`), o botão `Novo projeto` e `data-testid="runner-status"` quando há `status`; (b) sem `status`, o centro contém só seletor + botão e não há `runner-status`; (c) `getByTestId('navbar-end')` contém o `Pill` de conexão (com `status`) e o `UserMenu`, e nenhum dos dois está no centro. Confirmar que falham antes da implementação

### Implementation for User Story 1

- [X] T004 [US1] Em `frontend/src/components/layout/Navbar.tsx`, trocar `Bar` de `display: flex` para `display: grid` com `grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr)` (mantendo `align-items: center`, gap `theme.space(3)`, padding, `min-height`, cores e `z-index`); criar o wrapper `Center` (`display: flex; align-items: center; gap: theme.space(3); min-width: 0`, `data-testid="navbar-center"`) com `ProjectSwitcher`, botão "Novo projeto" e `RunnerStatusButton` na ordem atual; criar o wrapper `End` (`display: flex; align-items: center; gap: theme.space(3); justify-self: end; min-width: 0`, `data-testid="navbar-end"`) com `Pill` e `UserMenu`; remover o `Spacer` (research R1)
- [X] T005 [US1] Em `frontend/src/components/layout/Navbar.tsx`, truncar o nome da instância (research R2): `Brand` ganha `justify-self: start; min-width: 0; max-width: 100%`; o `span` do nome ganha `min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap`, e o ícone `Bot` não encolhe (`flex-shrink: 0`)
- [X] T006 [US1] Em `frontend/src/components/layout/Navbar.tsx`, adicionar o layout de recurso em `@media (max-width: ${NAVBAR_NARROW_MAX}px)` (research R4): `grid-template-columns: auto minmax(0, 1fr) auto`, `Center` com `justify-self: center` e gap `theme.space(2)`, `Bar` com gap e padding horizontal `theme.space(2)`
- [X] T007 [US1] Em `frontend/src/components/layout/Navbar.tsx`, substituir as três ocorrências de `@media (max-width: 760px)` (`Brand span`, `NewLabel`, `Pill .label`) por `@media (max-width: ${NAVBAR_COMPACT_MAX}px)` importado de `./navbarLayout` (research R3)
- [X] T008 [P] [US1] Em `frontend/src/components/projects/RunnerStatusButton.tsx`, trocar `@media (max-width: 760px)` do `.label` por `@media (max-width: ${NAVBAR_COMPACT_MAX}px)` importado de `../layout/navbarLayout` (research R3)
- [X] T009 [US1] Rodar `npm run typecheck` e `npm test -- src/components/layout/Navbar.test.tsx src/components/projects/RunnerStatusButton.test.tsx` em `frontend/` e corrigir até ficar verde (T003 passa)

**Checkpoint**: grupo central centralizado; US1 validável sozinha pelo quickstart (o seletor ainda usa o `max-width` antigo)

---

## Phase 4: User Story 2 - Seletor de projeto com largura fixa e nome truncado (Priority: P2)

**Goal**: o seletor mede 180px com qualquer nome (e enquanto carrega); nomes longos aparecem em uma linha com "…" e o nome completo no `title`.

**Independent Test**: quickstart cenários 2, 3 e 9. `selector` = 180 com `API` e com um nome de 100+ caracteres; o `offset` não muda ao trocar entre eles.

### Tests for User Story 2

- [X] T010 [P] [US2] Em `frontend/src/components/projects/ProjectSwitcher.test.tsx`, adicionar um teste com um projeto selecionado de 100+ caracteres: o botão do seletor (`aria-haspopup="menu"`) tem `title` igual ao nome completo e o texto renderizado é o nome inteiro (o corte é só visual, via CSS)

### Implementation for User Story 2

- [X] T011 [US2] Em `frontend/src/components/projects/ProjectSwitcher.tsx`, no `Trigger`: remover `max-width: 280px` e a regra `@media (max-width: 760px) { max-width: 160px; }`; adicionar `width: ${PROJECT_SWITCHER_WIDTH}px` importado de `../layout/navbarLayout`. No `Name`: adicionar `flex: 1; min-width: 0; text-align: left`; os ícones do `Trigger` (`FolderGit2`, `ChevronDown`) não devem encolher (`flex-shrink: 0`) (research R5)
- [X] T012 [US2] Em `frontend/src/components/projects/ProjectSwitcher.tsx`, adicionar `@media (max-width: ${NAVBAR_NARROW_MAX}px)` no `Trigger` com `width: auto; flex: 0 1 ${PROJECT_SWITCHER_WIDTH}px; min-width: 0` e no `Wrapper` com `flex: 0 1 ${PROJECT_SWITCHER_WIDTH}px; min-width: 0`, para o seletor só encolher quando faltar espaço (research R4). Não alterar o `Menu` (research R6)
- [X] T013 [US2] Rodar `npm run typecheck` e `npm test -- src/components/projects/ProjectSwitcher.test.tsx` em `frontend/` e corrigir até ficar verde

**Checkpoint**: US1 e US2 completas

---

## Phase 5: Polish & Cross-Cutting Concerns

- [X] T014 Rodar a suíte completa do frontend (`npm run typecheck` e `npm test` em `frontend/`) e corrigir regressões
- [ ] T015 Executar a validação manual de `specs/017-navbar-center-alignment/quickstart.md` (cenários 1–9, DevTools em modo responsivo). Se os cenários 7 ou 8 mostrarem sobreposição ou folga diferente da estimada, ajustar só `NAVBAR_COMPACT_MAX` / `NAVBAR_NARROW_MAX` em `frontend/src/components/layout/navbarLayout.ts` e repetir
- [X] T016 Conferir que `AllProjectsModal` e `useSidebarCollapsed` continuam usando 760px (fora do escopo, plan.md) com `grep -rn "760" frontend/src`

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: sem dependências
- **Foundational (Phase 2)**: depende do Setup; bloqueia US1 e US2 (constantes)
- **US1 (Phase 3)** e **US2 (Phase 4)**: dependem só do T002; arquivos diferentes (`Navbar.tsx` vs. `ProjectSwitcher.tsx`), então podem andar em paralelo
- **Polish (Phase 5)**: depende de US1 e US2

### Within Each User Story

- US1: T003 → T004 → T005 → T006 → T007 (mesmo arquivo, em sequência); T008 em paralelo com T004–T007; T009 por último
- US2: T010 → T011 → T012 → T013

### Parallel Opportunities

- T008 (`RunnerStatusButton.tsx`) em paralelo com qualquer tarefa de `Navbar.tsx`
- T010 (teste do seletor) em paralelo com toda a US1
- A US2 inteira em paralelo com a US1 depois do T002

---

## Parallel Example: depois do T002

```bash
Task: "T003 [US1] Testes estruturais em frontend/src/components/layout/Navbar.test.tsx"
Task: "T008 [US1] Ponto de quebra 900px em frontend/src/components/projects/RunnerStatusButton.tsx"
Task: "T010 [US2] Teste de title com nome longo em frontend/src/components/projects/ProjectSwitcher.test.tsx"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. T001 → T002
2. US1 (T003–T009)
3. **Validar**: quickstart cenários 1, 4–8. O grupo fica no centro mesmo com o seletor ainda de largura variável

### Incremental Delivery

1. Setup + Foundational
2. US1 → validar centralização
3. US2 → validar largura fixa e truncamento (cenários 2, 3, 9)
4. Polish → suíte completa + quickstart inteiro

---

## Notes

- Sem mudanças de backend, API, schema ou dependências
- Sem Tailwind; só styled-components (Princípio IV)
- Commit após cada user story
