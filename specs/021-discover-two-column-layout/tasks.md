---

description: "Task list for the two-column layout on the discover idea page"
---

# Tasks: Layout em duas colunas na tela de discover

**Input**: Design documents from `/specs/021-discover-two-column-layout/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/ui-idea-page.md, quickstart.md

**Tests**: Incluídos. O plano (Princípio V) e o `quickstart.md` pedem testes Vitest para o card, as datas e a
ausência de ações no cabeçalho. Escreva cada teste antes da implementação correspondente e confirme que falha.

**Organization**: Tasks are grouped by user story to enable independent implementation and testing of each story.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (US1, US2, US3)
- Caminhos relativos à raiz do repositório; só `frontend/src` muda (sem backend, banco ou API).

## Referências rápidas

- Contrato de UI: `specs/021-discover-two-column-layout/contracts/ui-idea-page.md`
- Matriz de ações por status: `specs/021-discover-two-column-layout/data-model.md`
- Decisões R1–R8: `specs/021-discover-two-column-layout/research.md`
- Ponto de quebra de referência: `frontend/src/components/delivery/DeliveriesView.tsx` (`@media (max-width: 900px)`)
- Formato de data: `formatDate` exportado por `frontend/src/components/tokens/TokenList.tsx` (já usado por `UsersTable` e `AuditLog`)
- Rolagem: `Main` em `frontend/src/components/layout/AppShell.tsx` é o scrollport (`overflow: auto`); `Navbar` tem `min-height: 52px`

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Projeto, dependências e tema já existem; só registrar a linha de base dos testes.

- [X] T001 Confirmar a linha de base rodando `npm test -- src/pages/IdeaChatPage.test.tsx` e `npm run typecheck` em `frontend/` (todos verdes antes de qualquer mudança)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Extrair as ações do `IdeaHeader` para o novo `IdeaSideCard`. Todas as histórias dependem deste componente existir.

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

- [X] T002 Criar `frontend/src/components/discover/IdeaSideCard.tsx` movendo de `frontend/src/components/discover/IdeaHeader.tsx`, sem mudar a lógica: a interface `Props` (`idea`, `runnerOnline`, `onClose`, `closing?`, `onDiscard`, `discarding?`, `discardError?`), o estado `confirming`, os cálculos `refining`/`idle`/`canClose`, o styled `LinkButton`, os botões "Revisar PRD", "Ver Entrega", "Fechar ideia" (com o mesmo `title` "Runner offline" / "Aguarde o agente terminar") e "Descartar", o `ConfirmDialog` "Descartar ideia?" e o `ErrorText role="alert"` do erro de descarte. Raiz do componente: um styled `<aside aria-label="Detalhes da ideia">` com fundo/borda/raio do tema (mesmo visual de `Panel` em `frontend/src/styles/ui`), coluna flex com `gap: theme.space(3)`; as ações ficam numa coluna/linha que quebra (`flex-wrap: wrap`) para caber em 280 px. Sem estilos de sticky ainda (vêm em T006)
- [X] T003 Reduzir `frontend/src/components/discover/IdeaHeader.tsx` a `Props { idea: Idea }`, renderizando só o `<header>` com o link `Back` "Ideias" (para `projectPath(idea.project_id, 'discover')`) e o `<h2>` do título com `overflow-wrap: anywhere`. Remover `IdeaStatusBadge`, botões, `ConfirmDialog`, `useState`, `LinkButton` e imports que deixarem de ser usados (FR-009, FR-010)

**Checkpoint**: `IdeaSideCard` existe e `IdeaHeader` não tem ações; `IdeaChatPage` ainda precisa ser ligada (US1)

---

## Phase 3: User Story 1 - Ações da ideia sempre ao alcance durante a conversa (Priority: P1) 🎯 MVP

**Goal**: Grid de duas colunas com o chat na coluna principal e o card de ações fixo na rolagem na coluna lateral.

**Independent Test**: Abrir uma ideia em refinamento com conversa longa, rolar até a última mensagem e acionar "Fechar ideia" e "Descartar" sem rolar para cima (quickstart, cenários 1–4).

### Tests for User Story 1 ⚠️

- [X] T004 [US1] Em `frontend/src/pages/IdeaChatPage.test.tsx`, adicionar testes: (a) numa ideia `refining`, "Fechar ideia" e "Descartar" estão dentro de `screen.getByRole('complementary', { name: 'Detalhes da ideia' })` e `within(screen.getByRole('banner'))` não tem nenhum botão (o `<header>` fora de landmark de seção é `banner`; se o jsdom não o expuser assim, usar `container.querySelector('header')`); (b) numa ideia `refining` com `draft`, o link "Revisar PRD" está no card. Ajustar os testes existentes que buscam "Fechar ideia"/"Descartar" (linhas ~54, ~99, ~205, ~246, ~258) para buscar dentro do card. Confirmar que os novos testes falham

### Implementation for User Story 1

- [X] T005 [US1] Em `frontend/src/pages/IdeaChatPage.tsx`: subir `max-width` de `Page` de 900px para 1200px; renderizar `<IdeaHeader idea={current} />` no topo; criar styled `Layout` (`display: grid; grid-template-columns: minmax(0, 1fr) 280px; grid-template-areas: "chat side"; gap: theme.space(4); align-items: start`) e styled `ChatColumn` (`grid-area: chat; min-width: 0`, coluna flex com `gap: theme.space(4)`). Dentro de `Layout`, renderizar primeiro `<IdeaSideCard … />` com as mesmas props que `IdeaHeader` recebia (`runnerOnline={online}`, `onClose`, `closing`, `onDiscard`, `discarding`, `discardError={discard.error ? actionError(discard.error) : null}`) e depois `ChatColumn` com, nesta ordem, o `Banner` "PRD gerado", `ChatThread` (+ `ThinkingIndicator`), o `ErrorText` de ações e `ChatInput`/aviso de somente leitura. O card vem antes do chat no DOM (R4). Estados de carregamento, 404 e erro ficam iguais
- [X] T006 [US1] Em `frontend/src/components/discover/IdeaSideCard.tsx`, adicionar ao `<aside>`: `grid-area: side; position: sticky; top: 0; align-self: start; max-height: calc(100dvh - 52px - ${theme.space(10)}); overflow-y: auto` (R1, R5), para o card ficar visível na rolagem e seu conteúdo continuar alcançável em janelas baixas
- [X] T007 [US1] Rodar `npm test -- src/pages/IdeaChatPage.test.tsx` e `npm run typecheck` em `frontend/`; corrigir até todos passarem (inclui regressão de fechar, PRD gerado, descartar com confirmação, cancelar descarte)

**Checkpoint**: Duas colunas em desktop, card sticky com as ações; comportamento das ações idêntico ao anterior

---

## Phase 4: User Story 2 - Contexto da ideia no card lateral (Priority: P2)

**Goal**: O card mostra status, data de criação e data de última atualização, atualizados ao vivo.

**Independent Test**: Abrir ideias em cada status e verificar status e datas no card; enviar mensagem e ver "Atualizada em" mudar (quickstart, cenários 5–7).

### Tests for User Story 2 ⚠️

- [X] T008 [US2] Em `frontend/src/pages/IdeaChatPage.test.tsx`, adicionar testes dentro do card (`complementary` "Detalhes da ideia"): (a) mostra o rótulo de status de `IdeaStatusBadge` e os termos "Criada em" / "Atualizada em" com os valores `formatDate(created_at)` / `formatDate(updated_at)` (importar `formatDate` de `../components/tokens/TokenList` para montar o esperado); (b) ideia `closed` com `delivery_id`: status "fechada", link "Ver Entrega" no card e nenhum botão "Fechar ideia"/"Descartar" (o aviso de somente leitura também tem "Ver Entrega": sempre usar `within`); (c) ideia `discarded`: status "descartada", datas e nenhuma ação; (d) após uma mutação que devolve um `Idea` com `updated_at` maior (ex.: enviar mensagem), o card mostra a nova data sem remontar. Confirmar que falham

### Implementation for User Story 2

- [X] T009 [US2] Em `frontend/src/components/discover/IdeaSideCard.tsx`, renderizar no início do card `<IdeaStatusBadge status={idea.status} />` e um styled `<dl>` (termos em `theme.colors.textMuted`, 12–13 px) com "Criada em" → `<dd><time dateTime={idea.created_at}>{formatDate(idea.created_at)}</time></dd>` e "Atualizada em" → idem com `updated_at`, exibidas mesmo quando iguais; `formatDate` importado de `../tokens/TokenList` (R6). Ordem final do card: badge, datas, ações, erro de descarte (contrato)
- [X] T010 [US2] Rodar `npm test -- src/pages/IdeaChatPage.test.tsx` e `npm run typecheck` em `frontend/`; corrigir até todos passarem. Nenhuma mudança de dados é necessária: o card lê `idea.data` da mesma query invalidada por `DISCOVER_UPDATED` (R7)

**Checkpoint**: US1 e US2 funcionando; card completo conforme contrato

---

## Phase 5: User Story 3 - Uso em telas estreitas (Priority: P3)

**Goal**: Abaixo de 900 px, uma coluna com o card acima do chat, sem rolagem horizontal e sem perder estado.

**Independent Test**: Reduzir a janela para ≤ 900 px e verificar card acima do chat, sem rolagem horizontal; digitar no chat e redimensionar sem perder o texto (quickstart, cenários 10–11).

### Implementation for User Story 3

- [X] T011 [P] [US3] Em `frontend/src/pages/IdeaChatPage.tsx`, adicionar ao `Layout` `@media (max-width: 900px) { grid-template-columns: minmax(0, 1fr); grid-template-areas: "side" "chat"; }`. Não usar `matchMedia` nem renderização condicional: a troca é só CSS para não remontar o `ChatInput` (FR-011, R4)
- [X] T012 [P] [US3] Em `frontend/src/components/discover/IdeaSideCard.tsx`, adicionar ao `<aside>` `@media (max-width: 900px) { position: static; max-height: none; overflow-y: visible; }` (R5)

**Checkpoint**: Todas as histórias funcionando; layout responsivo

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: Validação final e limpeza

- [X] T013 Revisar `frontend/src/components/discover/IdeaHeader.tsx`, `frontend/src/components/discover/IdeaSideCard.tsx` e `frontend/src/pages/IdeaChatPage.tsx`: imports sem uso, comentários de doc atualizados (o docstring de `IdeaHeader` não deve mais citar ações; `IdeaSideCard` ganha um docstring curto), só tokens do tema (sem cores/medidas soltas além de 280px, 52px e 900px)
- [X] T014 Rodar em `frontend/` `npm test` (suíte inteira), `npm run typecheck` e `npm run lint` (se existir no `package.json`); corrigir falhas
- [ ] T015 Executar os 13 cenários de validação manual de `specs/021-discover-two-column-layout/quickstart.md` no navegador (sticky, proporção, habilitação, descarte, datas ao vivo, fechada, descartada, conversa curta, título longo, 360/768/900/901 px, resize preserva texto, janela baixa, sidebar recolhida). Se o card encostar demais no topo do scrollport, trocar `top: 0` por `top: ${theme.space(4)}` e ajustar o `max-height` na mesma medida (R1)

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: sem dependências
- **Foundational (Phase 2)**: depende de T001. T002 antes de T003 (T003 remove o código que T002 copia)
- **US1 (Phase 3)**: depende da Phase 2. T004 → T005 → T006 → T007
- **US2 (Phase 4)**: depende da Phase 2 e, na prática, de T005 (o card só aparece na página depois dela). T008 → T009 → T010
- **US3 (Phase 5)**: depende de T005 (`Layout` existe) e T006 (estilos sticky a desfazer)
- **Polish (Phase 6)**: depende de todas as histórias

### User Story Dependencies

- **US1 (P1)**: independente após a Phase 2
- **US2 (P2)**: acrescenta conteúdo ao card criado na Phase 2 e montado em US1; testável sozinha abrindo ideias em cada status
- **US3 (P3)**: acrescenta media queries ao grid e ao card de US1

### Within Each User Story

- Testes escritos e falhando antes da implementação
- Mudanças em `IdeaChatPage.test.tsx`, `IdeaChatPage.tsx` e `IdeaSideCard.tsx` dentro de uma mesma história são sequenciais quando tocam o mesmo arquivo

### Parallel Opportunities

- T011 e T012 (arquivos diferentes, sem dependência mútua)
- T008 (testes de US2) pode ser escrito em paralelo a T005/T006 se feito por outra pessoa, mas toca o mesmo arquivo de testes que T004: fazer depois de T004 para evitar conflito

---

## Parallel Example: User Story 3

```bash
Task: "Media query de uma coluna no Layout em frontend/src/pages/IdeaChatPage.tsx"
Task: "Desligar sticky/max-height no estreito em frontend/src/components/discover/IdeaSideCard.tsx"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1 (linha de base) + Phase 2 (extrair `IdeaSideCard`, reduzir `IdeaHeader`)
2. Phase 3: grid + card sticky com ações
3. **STOP and VALIDATE**: quickstart, cenários 1–4; testes verdes

### Incremental Delivery

1. Setup + Foundational → componentes prontos
2. US1 → ações sempre visíveis (MVP)
3. US2 → status e datas no card
4. US3 → layout responsivo
5. Polish → suíte completa + validação manual

---

## Notes

- jsdom não calcula layout: sticky, colunas e media queries só são verificados manualmente (T015)
- Sem mudanças de backend, banco, API ou WebSocket; sem ADR
- Commit após cada fase ou grupo lógico
