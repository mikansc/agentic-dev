---

description: "Task list for feature 031-copy-epic-prd-markdown"
---

# Tasks: Botão para copiar o markdown do PRD do épico

**Input**: Design documents from `/specs/031-copy-epic-prd-markdown/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/copy-markdown-button.md](contracts/copy-markdown-button.md), [quickstart.md](quickstart.md)

**Tests**: Incluídos. O plano (Constitution Principle V, Test-First) e o [research.md R6](research.md#r6-testes) pedem testes Vitest para o componente e para as duas telas. Escreva cada teste antes da implementação correspondente e confirme que ele falha.

**Organization**: As tarefas estão agrupadas por user story, para que cada uma seja implementada e testada de forma independente.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: pode rodar em paralelo (arquivos diferentes, sem dependência de tarefa incompleta)
- **[Story]**: user story da tarefa (US1, US2)
- Todos os caminhos são relativos à raiz do repositório. Só `frontend/` muda.

## Convenções que valem para todas as tarefas

- Só styled-components e os primitivos de `frontend/src/styles/ui.ts` (`Button`, `ErrorText`, `Row`, `Muted`). Sem Tailwind, sem dependência nova.
- Ícones `Copy` e `Check` de `lucide-react` (o mesmo par usado em `frontend/src/components/tokens/TokenRevealDialog.tsx`).
- Textos de UI em português, exatamente como no contrato: rótulo visível "Copiar markdown", sucesso "Copiado!", erro "Não foi possível copiar. Copie o texto manualmente.", `aria-label` padrão "Copiar markdown do PRD".
- Mock da área de transferência nos testes: `Object.defineProperty(navigator, 'clipboard', { value: { writeText: vi.fn() }, configurable: true })`, restaurado no `afterEach`. Para o caso "sem clipboard", defina `value: undefined`.
- Helpers de teste em `frontend/src/test/utils.tsx`: `renderWithProviders`, `makeEpic`, `makeEpicSummary`.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Nenhuma. O projeto frontend, o Vitest, o Testing Library e o `lucide-react` já estão configurados, e não há dependência nova.

- [X] T001 Confirmar a linha de base rodando `cd frontend && npm run typecheck && npx vitest run src/components/epic/EpicReport.test.tsx` e anotar que tudo passa antes das mudanças (arquivos `frontend/package.json`, `frontend/src/components/epic/EpicReport.test.tsx`)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: O componente compartilhado `CopyMarkdownButton`, usado pelas duas telas (FR-003, FR-004, FR-005, FR-008, FR-009). As duas user stories dependem dele.

**⚠️ CRITICAL**: Nenhuma user story pode começar antes desta fase terminar.

### Tests (escrever primeiro e ver falhar)

- [X] T002 Criar `frontend/src/components/common/CopyMarkdownButton.test.tsx` com Vitest + Testing Library + user-event, cobrindo o contrato em `specs/031-copy-epic-prd-markdown/contracts/copy-markdown-button.md`:
  - (a) renderiza um botão com nome acessível "Copiar markdown do PRD" (padrão) e um `label` customizado quando passado;
  - (b) ao clicar, chama `navigator.clipboard.writeText` uma única vez com a string exata, usando um texto com `#`, `-`, `**`, espaços duplos, `\n\n` e linha final em branco para provar que não há transformação (SC-002);
  - (c) depois de resolver, mostra "Copiado!" num elemento `role="status"`;
  - (d) com `vi.useFakeTimers({ shouldAdvanceTime: true })`, depois de `COPY_FEEDBACK_MS` volta a mostrar "Copiar markdown" e "Copiado!" some;
  - (e) quando `writeText` rejeita, mostra "Não foi possível copiar. Copie o texto manualmente.";
  - (f) quando `navigator.clipboard` é `undefined`, mostra a mesma mensagem de erro sem lançar exceção;
  - (g) o erro some depois de `COPY_FEEDBACK_MS`;
  - (h) dois cliques seguidos mostram um único aviso, e o prazo recomeça a partir do segundo clique (avançar `COPY_FEEDBACK_MS - 500` ms após o 2º clique e o "Copiado!" ainda está lá);
  - (i) com o foco no botão (`user.tab()`), `user.keyboard('{Enter}')` também copia (FR-008);
  - (j) desmontar com timer pendente não gera warning de `act`/`setState` (avançar os timers após `unmount()` sem erro).

### Implementation

- [X] T003 Criar `frontend/src/components/common/CopyMarkdownButton.tsx` conforme o contrato:
  - exportar `COPY_FEEDBACK_MS = 2000` e `function CopyMarkdownButton({ text, label = 'Copiar markdown do PRD' }: CopyMarkdownButtonProps)`, com a interface `CopyMarkdownButtonProps { text: string; label?: string }` e JSDoc curto no estilo de `ProductTab.tsx`;
  - estado `useState<'idle' | 'copied' | 'error'>('idle')` e `timer = useRef<ReturnType<typeof setTimeout> | null>(null)`;
  - handler `async`: limpa o timer atual; se `navigator.clipboard?.writeText` não existir, vai para `error`; senão faz `await navigator.clipboard.writeText(text)` dentro de `try/catch` (`copied` no sucesso, `error` na falha); em seguida agenda `setTimeout(() => setState('idle'), COPY_FEEDBACK_MS)`;
  - `useEffect(() => () => { if (timer.current) clearTimeout(timer.current); }, [])` para limpar no unmount;
  - render: `<Row>` com `<Button type="button" aria-label={label} onClick={...}>` contendo `<Check size={14} /> Copiado!` quando `copied` ou `<Copy size={14} /> Copiar markdown` nos outros casos; um `<span role="status">` (visualmente oculto ou com o texto do feedback) que anuncia "Copiado!" no estado `copied`; e `<ErrorText role="status">Não foi possível copiar. Copie o texto manualmente.</ErrorText>` no estado `error`;
  - fazer T002 passar com `npx vitest run src/components/common/CopyMarkdownButton.test.tsx`.

**Checkpoint**: Componente pronto e testado. As duas user stories podem começar em paralelo.

---

## Phase 3: User Story 1 - Copiar o PRD de um épico em andamento (Priority: P1) 🎯 MVP

**Goal**: Na aba Produto de um épico não arquivado, em qualquer status, o botão "Copiar markdown" aparece ao lado de "Editar PRD" quando há PRD e ele não está em edição, e copia `epic.prd` (FR-001, FR-006, FR-007).

**Independent Test**: Abrir um épico ativo com PRD, clicar em "Copiar markdown" e colar num editor: o conteúdo é idêntico ao markdown salvo. Automatizado em `frontend/src/components/epic/ProductTab.test.tsx`.

### Tests for User Story 1 (escrever primeiro e ver falhar)

- [X] T004 [P] [US1] Criar `frontend/src/components/epic/ProductTab.test.tsx` (novo) usando `renderWithProviders(<ProductTab epic={makeEpic({...})} />)` e o mock de clipboard:
  - (a) para cada status `'planning'`, `'technical'` e `'approved'` (`it.each`), com `prd: '# Login\n\n- RF-01'` e `archived_at: null`, o botão "Copiar markdown do PRD" aparece;
  - (b) clicar copia exatamente `epic.prd` e mostra "Copiado!";
  - (c) com `prd: ''`, o botão não aparece e "Este épico ainda não tem PRD." continua visível;
  - (d) em `planning`, depois de clicar em "Editar PRD", o botão de copiar some (o `TextArea` "PRD" está visível); depois de "Cancelar", ele volta;
  - (e) em `technical`/`approved`, "Editar PRD" não aparece, mas o botão de copiar sim.

### Implementation for User Story 1

- [X] T005 [US1] Alterar `frontend/src/components/epic/ProductTab.tsx`:
  - importar `CopyMarkdownButton` de `../common/CopyMarkdownButton`;
  - no cabeçalho `<Row $justify="space-between">`, trocar o bloco do "Editar PRD" por um `<Row>` agrupando `{draft === null && epic.prd && <CopyMarkdownButton text={epic.prd} />}` e o botão "Editar PRD" já existente (`editable && draft === null`), para os dois ficarem lado a lado à direita;
  - não mudar a lógica de edição nem a de salvar;
  - fazer T004 passar com `npx vitest run src/components/epic/ProductTab.test.tsx`.

**Checkpoint**: US1 funcional e testada sozinha. Este é o MVP.

---

## Phase 4: User Story 2 - Copiar o PRD de um épico arquivado (Priority: P2)

**Goal**: Na seção PRD do relatório do épico arquivado (`ReportView`), o botão "Copiar markdown" aparece junto ao título quando há PRD, copia `report.prd` e fica fora da impressão (FR-002, FR-006).

**Independent Test**: Abrir um épico arquivado com PRD, clicar no botão da seção PRD e colar num editor: o conteúdo é idêntico ao markdown. Automatizado em `frontend/src/components/epic/EpicReport.test.tsx`.

### Tests for User Story 2 (escrever primeiro e ver falhar)

- [X] T006 [P] [US2] Estender `frontend/src/components/epic/EpicReport.test.tsx` (bloco `describe('ReportView')`) com o mock de clipboard:
  - (a) com `makeReport()` (PRD `'# Login\n\n- RF-01 Entrar com GitHub'`), dentro de `screen.getByRole('region', { name: 'PRD' })` (ou o `Section` com `aria-labelledby="report-prd"`) existe o botão "Copiar markdown do PRD";
  - (b) clicar copia exatamente `report.prd` e mostra "Copiado!";
  - (c) o botão (ou um ancestral próximo) tem o atributo `data-no-print`;
  - (d) com `makeReport({ prd: '' })`, o botão não aparece e "Sem PRD." continua;
  - conferir que o teste existente "has no editing controls" continua passando (o botão de copiar não casa com `/aprovar/`, `/avançar/`, `/executar/`, `/^arquivar$/`).

### Implementation for User Story 2

- [X] T007 [US2] Alterar `ReportView` em `frontend/src/components/epic/EpicReport.tsx`:
  - importar `CopyMarkdownButton` de `../common/CopyMarkdownButton`;
  - na `<Section aria-labelledby="report-prd">`, trocar o `<h3 id="report-prd">PRD</h3>` por `<Row $justify="space-between"><h3 id="report-prd">PRD</h3>{report.prd && <div data-no-print><CopyMarkdownButton text={report.prd} /></div>}</Row>`, mantendo o `id` do `<h3>` para o `aria-labelledby`;
  - manter `{report.prd ? <Markdown>…</Markdown> : <Muted>Sem PRD.</Muted>}` como está;
  - fazer T006 passar com `npx vitest run src/components/epic/EpicReport.test.tsx`.

**Checkpoint**: US1 e US2 funcionam, cada uma de forma independente.

---

## Phase 5: Polish & Cross-Cutting Concerns

- [X] T008 Rodar `cd frontend && npm run typecheck` (não há script de lint em `frontend/package.json`) e corrigir qualquer erro em `frontend/src/components/common/CopyMarkdownButton.tsx`, `frontend/src/components/epic/ProductTab.tsx` e `frontend/src/components/epic/EpicReport.tsx`
- [X] T009 Rodar a suíte inteira (`cd frontend && npm test`) e garantir que tudo está verde, inclusive os testes já existentes de `frontend/src/components/epic/` e `frontend/src/pages/`
- [ ] T010 Fazer a validação manual de 10 passos de `specs/031-copy-epic-prd-markdown/quickstart.md` (incluindo pré-visualização de impressão, teclado e permissão de clipboard negada) e registrar no PR qualquer passo que não deu para executar

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: sem dependências.
- **Foundational (Phase 2)**: depende do Setup. **Bloqueia** US1 e US2, porque as duas usam `CopyMarkdownButton`.
- **US1 (Phase 3)** e **US2 (Phase 4)**: dependem só da Phase 2 e são independentes entre si (arquivos diferentes).
- **Polish (Phase 5)**: depende de US1 e US2.

### Within Each Phase

- T002 (teste) → T003 (componente)
- T004 (teste) → T005 (ProductTab)
- T006 (teste) → T007 (EpicReport)

### Story Completion Order

```text
T001 → T002 → T003 ─┬─> T004 → T005  (US1, MVP)
                    └─> T006 → T007  (US2)
                                 └──> T008 → T009 → T010
```

### Parallel Opportunities

- Depois de T003, T004 e T006 podem ser escritos em paralelo (arquivos de teste diferentes).
- T005 e T007 também podem rodar em paralelo (`ProductTab.tsx` e `EpicReport.tsx`).

---

## Parallel Example: depois da Phase 2

```bash
# Testes das duas stories ao mesmo tempo:
Task: "T004 [US1] Criar frontend/src/components/epic/ProductTab.test.tsx"
Task: "T006 [US2] Estender frontend/src/components/epic/EpicReport.test.tsx"

# Implementações das duas stories ao mesmo tempo:
Task: "T005 [US1] Alterar frontend/src/components/epic/ProductTab.tsx"
Task: "T007 [US2] Alterar ReportView em frontend/src/components/epic/EpicReport.tsx"
```

---

## Implementation Strategy

### MVP First (User Story 1)

1. Phase 1 (T001) e Phase 2 (T002–T003): componente pronto e testado.
2. Phase 3 (T004–T005): botão na aba Produto.
3. **Parar e validar**: passos 1–4 e 8–10 do quickstart. Já dá para entregar.

### Incremental Delivery

1. Componente → US1 → validar → entregar (MVP).
2. US2 → validar os passos 5–7 do quickstart → entregar.
3. Polish (T008–T010).

---

## Notes

- Nenhuma mudança em backend, API, schema, runner ou `frontend/src/types/api.ts`, então não há pytest nem ADR.
- Não usar fallback com `document.execCommand('copy')` ([research.md R3](research.md#r3-mecanismo-de-cópia-e-tratamento-de-falha)).
- Não refatorar `TokenRevealDialog` nem `RunnerSetup` para usar o componente novo (fora do escopo, R2).
- Faça um commit depois de cada checkpoint.
