---

description: "Task list for feature 018-agent-search-field"
---

# Tasks: Campo de busca de agentes

**Input**: Design documents from `/specs/018-agent-search-field/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/ui-agent-search.md, quickstart.md

**Tests**: INCLUÍDOS. O spec exige cobertura automatizada de 100% dos cenários de aceitação (SC-004) e a
constitution (Princípio V) pede Test-First. Escreva cada teste antes da implementação e confirme que ele falha.

**Organization**: Tarefas agrupadas por user story. Só o frontend muda (`frontend/src/`); nenhuma mudança
de backend, API, schema ou tipos compartilhados.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: pode rodar em paralelo (arquivos diferentes, sem dependência de tarefa incompleta)
- **[Story]**: user story atendida (US1, US2, US3)

## Path Conventions

- Web app: `frontend/src/` (alterado), `backend/` (intocado)
- Comandos de teste rodam a partir de `frontend/` (`npx vitest run <caminho>`, `npm run typecheck`, `npm test`)

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Nenhuma dependência nova nem configuração. Só confirmar o ponto de partida.

- [X] T001 Rodar `npx vitest run src/components/agents src/components/projects` e `npm run typecheck` em `frontend/` para registrar a linha de base verde antes das mudanças

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Extrair o helper `normalize` para um módulo compartilhado (research R2). A busca de agentes
depende dele.

**⚠️ CRITICAL**: Nenhuma user story começa antes desta fase.

- [X] T002 [P] Escrever testes de `normalize` em `frontend/src/utils/text.test.ts`: `normalize('REVISOR') === 'revisor'`, `normalize('Revisão') === 'revisao'`, `normalize('Ação Çedilha') === 'acao cedilha'`, `normalize('') === ''` (devem falhar porque o módulo ainda não existe)
- [X] T003 Criar `frontend/src/utils/text.ts` exportando `export const normalize = (s: string) => s.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase();` (mesma implementação da linha 13 de `AllProjectsModal.tsx`), fazendo T002 passar
- [X] T004 Em `frontend/src/components/projects/AllProjectsModal.tsx`, remover a declaração local `export const normalize` (linha 13) e importar `normalize` de `../../utils/text`; conferir com `grep -rn "normalize.*AllProjectsModal\|AllProjectsModal.*normalize" frontend/src` que nada mais importa `normalize` do modal (os `normalize` locais de `PipelineSettings.tsx`/`ProjectSettingsForm.tsx` são outros helpers e não mudam) e rodar `npx vitest run src/components/projects` para confirmar que a busca de projetos não regrediu

**Checkpoint**: `normalize` compartilhado e busca de projetos verde.

---

## Phase 3: User Story 1 - Filtrar agentes do projeto pelo texto digitado (Priority: P1) 🎯 MVP

**Goal**: Campo "Buscar agentes" na tela de Agentes que filtra, a cada tecla e em memória, pelo nome do
agente, ignorando maiúsculas, acentos e espaços nas pontas; Esc ou apagar o texto restaura a lista.

**Independent Test**: Com "Revisor", "Implementador" e "Testador" carregados, digitar "rev" deixa só
"Revisor" visível e `api.listAgents` é chamado uma única vez.

### Tests for User Story 1 ⚠️

> Escreva primeiro e confirme que falham.

- [X] T005 [P] [US1] Criar `frontend/src/components/agents/agentSearch.test.ts` com testes de `filterAgents` (use `makeAgent` de `../../test/utils`, o mesmo helper do `AgentCatalog.test.tsx`) para nome: "rev" encontra "Revisor" e não "Implementador"/"Testador"; "REVISOR" e "revisor" dão o mesmo resultado; "revisao" encontra "Revisão"; `'   '` e `''` devolvem o **mesmo array por referência** (`toBe`); `'  rev  '` equivale a `'rev'`; a ordem original é preservada; e o caso de junção entre campos (nome "Abc" + descrição "def" com termo "cde" NÃO corresponde, research R3)
- [X] T006 [P] [US1] Adicionar a `frontend/src/components/agents/AgentCatalog.test.tsx` um `describe('busca')` com testes de componente, usando `getByRole('searchbox', { name: 'Buscar agentes' })`, os testids `agent-<name>` e `userEvent`: (a) US1-1 "rev" deixa só `agent-Revisor`; (b) US1-2 "REVISOR" mostra `agent-Revisor`; (c) US1-3 "revisao" mostra `agent-Revisão`; (d) US1-4 apagar com `user.clear` restaura todos e pressionar `{Escape}` limpa o campo (valor `''`) e restaura todos; (e) US1-5 após digitar, `api.listAgents` foi chamado exatamente 1 vez; (f) termo só com espaços mostra todos; (g) o placeholder é `Buscar por nome, descrição, modelo ou skill…`

### Implementation for User Story 1

- [X] T007 [US1] Criar `frontend/src/components/agents/agentSearch.ts` com `export function filterAgents(agents: Agent[], query: string): Agent[]` (importa `normalize` de `../../utils/text` e `type Agent` de `../../types/api`): `const needle = normalize(query.trim()); if (needle === '') return agents;` e depois `agents.filter((a) => searchableFields(a).some((f) => normalize(f).includes(needle)))`. Nesta story, `searchableFields` devolve só `[agent.name]`, comparando campo a campo e nunca concatenando os campos. Faz T005 passar
- [X] T008 [US1] Em `frontend/src/components/agents/AgentCatalog.tsx`: importar `useMemo`, `Input` de `../../styles/ui` e `filterAgents`; adicionar `const [query, setQuery] = useState('')` e `const filtered = useMemo(() => filterAgents(agents.data ?? [], query), [agents.data, query])`, **antes** dos `return` antecipados de loading/erro (regra dos hooks); renderizar, entre o `Row` do cabeçalho e a lista e só quando `list.length > 0`, `<Input type="search" aria-label="Buscar agentes" placeholder="Buscar por nome, descrição, modelo ou skill…" value={query} onChange={(e) => setQuery(e.target.value)} onKeyDown={(e) => { if (e.key === 'Escape') setQuery(''); }} />`; trocar `list.map` por `filtered.map`, mantendo `list.length === 0` → "Nenhum agente cadastrado ainda." e as props `onEdit`/`onDelete`/`deleting`/`blockedBy` inalteradas. Faz T006 passar
- [X] T009 [US1] Adicionar a `frontend/src/components/agents/AgentCatalog.test.tsx` os testes de edge cases do filtro ativo (FR-009, research R1/R6/R7): (a) com termo "rev" ativo, excluir "Revisor" com bloqueio (mock de `api.deleteAgent` rejeitando com `usages`, como no teste existente "explains where an agent is used when deletion is blocked") mostra o `role="alert"` no item visível; (b) com termo ativo, após o mock de `api.listAgents` devolver uma lista nova e a query ser invalidada (ex.: salvar uma edição pelo `AgentForm` que renomeia "Revisor" para "Auditor"), o agente que deixou de corresponder some e o termo continua no campo; (c) desmontar e montar o `AgentCatalog` com outro `projectId` (ou com `key` diferente, simulando o `ProjectLayout key={projectId}` de `frontend/src/routes/AppRoutes.tsx`) deixa o campo vazio; (d) o botão "Novo agente" continua abrindo o formulário com termo ativo. Ajustar `AgentCatalog.tsx` só se algum desses testes falhar

**Checkpoint**: US1 funcional e testável sozinha (MVP). `npx vitest run src/components/agents` verde.

---

## Phase 4: User Story 2 - Buscar por descrição, skills e modelo (Priority: P2)

**Goal**: Ampliar a correspondência para descrição, cada skill e o modelo como exibido (`model ?? 'modelo padrão'`).

**Independent Test**: Digitar "plan" mostra só o agente com a skill `speckit-plan`.

### Tests for User Story 2 ⚠️

- [X] T010 [P] [US2] Adicionar a `frontend/src/components/agents/agentSearch.test.ts` testes de `filterAgents`: skill "speckit-plan" encontrada por "plan"; descrição "revisa pull requests" encontrada por "pull"; `model: 'sonnet'` encontrado por "sonnet"; `model: null` encontrado por "padrão" e por "padrao"; termo presente só em `prompt` ou `command` NÃO corresponde; termo que só existiria na junção de duas skills (ex.: skills `['ab', 'cd']`, termo "bc") NÃO corresponde
- [X] T011 [P] [US2] Adicionar a `frontend/src/components/agents/AgentCatalog.test.tsx` testes de componente US2-1/2/3: digitar "plan", "pull" e "sonnet" deixa visível só o testid do agente correspondente

### Implementation for User Story 2

- [X] T012 [US2] Em `frontend/src/components/agents/agentSearch.ts`, estender `searchableFields(agent)` para `[agent.name, agent.description, agent.model ?? 'modelo padrão', ...agent.skills]`; não incluir `prompt` nem `command`. Faz T010 e T011 passarem

**Checkpoint**: US1 e US2 funcionando; busca cobre todos os campos do FR-003.

---

## Phase 5: User Story 3 - Feedback quando nada corresponde (Priority: P3)

**Goal**: Mensagem `Nenhum agente encontrado para "<termo>"`, distinta de "Nenhum agente cadastrado ainda.".

**Independent Test**: Digitar "xyz123" mostra o status `Nenhum agente encontrado para "xyz123"`.

### Tests for User Story 3 ⚠️

- [X] T013 [US3] Adicionar a `frontend/src/components/agents/AgentCatalog.test.tsx`: (a) US3-1 digitar `'  xyz123  '` mostra `getByRole('status')` com o texto exato `Nenhum agente encontrado para "xyz123"` (termo aparado) e nenhum testid `agent-*`; (b) US3-2 com `api.listAgents` resolvendo `[]`, aparece "Nenhum agente cadastrado ainda." e `queryByRole('searchbox')` é `null`; (c) limpar o termo depois do caso (a) faz a mensagem sumir e a lista voltar

### Implementation for User Story 3

- [X] T014 [US3] Em `frontend/src/components/agents/AgentCatalog.tsx`, trocar o ramo da lista para três estados (data-model "Estados de exibição derivados"): `list.length === 0` → `<Muted>Nenhum agente cadastrado ainda.</Muted>`; `filtered.length === 0` → `<Muted role="status">Nenhum agente encontrado para "{query.trim()}"</Muted>`; caso contrário → `<List>` com `filtered`. Faz T013 passar

**Checkpoint**: Todas as user stories funcionando e independentes.

---

## Phase 6: Polish & Cross-Cutting Concerns

- [X] T015 Rodar `npm run typecheck`, `npx vitest run src/components/agents src/components/projects src/utils` e `npm test` em `frontend/`; corrigir qualquer falha ou erro de TS strict
- [X] T016 [P] Conferir no diff que a tabela do quickstart (US1-1 a US3-2 e edge cases) tem um teste correspondente para cada linha (SC-004) e que não há mudanças fora de `frontend/src/utils/`, `frontend/src/components/agents/` e `frontend/src/components/projects/AllProjectsModal.tsx`
- [ ] T017 Executar a validação manual de `specs/018-agent-search-field/quickstart.md` (passos 1–9), incluindo conferir na aba Network que digitar não gera requisições a `/agents`

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: sem dependências
- **Foundational (Phase 2)**: depende do Setup; BLOQUEIA todas as stories (`filterAgents` usa `utils/text.ts`)
- **US1 (Phase 3)**: depende da Phase 2
- **US2 (Phase 4)**: depende de T007 (estende `searchableFields` em `agentSearch.ts`) e de T008 (os testes de componente usam o campo)
- **US3 (Phase 5)**: depende de T008 (estado `query`/`filtered` e campo no `AgentCatalog`)
- **Polish (Phase 6)**: depende de todas as stories

### User Story Dependencies

- **US1 (P1)**: independente; é o MVP
- **US2 (P2)**: só altera `agentSearch.ts`; independente de US3
- **US3 (P3)**: só altera o ramo de renderização do `AgentCatalog.tsx`; independente de US2
- Depois da US1, US2 e US3 podem seguir em paralelo (arquivos de implementação diferentes). Os testes das duas tocam `AgentCatalog.test.tsx`, então coordene as edições desse arquivo

### Within Each User Story

- Testes primeiro, falhando → implementação → testes verdes
- `agentSearch.ts` (função pura) antes da integração no `AgentCatalog.tsx`

### Parallel Opportunities

- T002 pode começar junto com T001
- T005 (`agentSearch.test.ts`) e T006 (`AgentCatalog.test.tsx`) em paralelo
- T010 e T011 em paralelo
- Fase US2 (T010–T012) em paralelo com a fase US3 (T013–T014), respeitando o arquivo de teste compartilhado
- T016 em paralelo com T017

---

## Parallel Example: User Story 1

```bash
# Testes da US1 juntos (arquivos diferentes):
Task: "T005 testes de filterAgents por nome em frontend/src/components/agents/agentSearch.test.ts"
Task: "T006 testes de componente da busca em frontend/src/components/agents/AgentCatalog.test.tsx"
```

## Parallel Example: US2 + US3

```bash
Task: "T012 estender searchableFields em frontend/src/components/agents/agentSearch.ts"
Task: "T014 mensagem de nenhum resultado em frontend/src/components/agents/AgentCatalog.tsx"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1 (linha de base) → Phase 2 (`utils/text.ts` + ajuste do `AllProjectsModal`)
2. Phase 3 (US1): busca por nome, Esc/limpar, sem requisições extras
3. **PARAR e VALIDAR**: `npx vitest run src/components/agents` e passos 1–3 e 6 do quickstart

### Incremental Delivery

1. Setup + Foundational → base pronta
2. US1 → MVP (filtro por nome)
3. US2 → busca por descrição/skills/modelo
4. US3 → mensagem de nenhum resultado
5. Polish → suíte completa + validação manual

---

## Notes

- Nenhuma tarefa toca o backend; se surgir necessidade de API, pare e revise o plano (contraria FR-002)
- Sem Tailwind e sem dependências novas (Princípio IV): use `Input`/`Muted` de `styles/ui`
- Os nomes acessíveis existentes (`Editar <nome>`, `Excluir <nome>`, "Novo agente") e os testids `agent-<name>` não podem mudar
- Faça commit a cada tarefa ou grupo lógico
