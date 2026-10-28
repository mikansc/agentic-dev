# Implementation Plan: Campo de busca de agentes

**Branch**: `feature/e3a8e087-campo-de-busca-de-agentes` | **Date**: 2026-10-27 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/018-agent-search-field/spec.md`

## Summary

Adicionar à tela de Agentes do projeto um campo "Buscar agentes" que filtra a lista já carregada, a cada
tecla e sem nova requisição. A busca procura no nome, na descrição, no modelo (como exibido) e nas skills.
Ela não diferencia maiúsculas de minúsculas, ignora acentos e descarta espaços nas pontas do termo.

Abordagem técnica (ver [research.md](./research.md)):

- O filtro é derivado com `useMemo` sobre `agents.data` dentro do `AgentCatalog`. A query e as
  invalidações existentes não mudam, então criar, editar ou excluir reaplica o filtro sozinho (R1).
- O helper `normalize` (NFD + remoção de diacríticos + minúsculas) sai do `AllProjectsModal` e vai para
  `frontend/src/utils/text.ts`, onde passa a ser compartilhado (R2).
- A função pura `filterAgents(agents, query)` fica em `components/agents/agentSearch.ts` e compara campo
  a campo (R3).
- O campo usa `Input type="search"` com `aria-label="Buscar agentes"`. Ele é limpo pelo botão nativo ou
  por `Esc` e só aparece quando o projeto tem agentes (R4).
- Sem resultados, aparece `Nenhum agente encontrado para "<termo>"` com `role="status"` (R5).
- O termo é limpo ao trocar de projeto sem código extra, porque `ProjectLayout` já é remontado com
  `key={projectId}` (R6).

## Technical Context

**Language/Version**: TypeScript 5.9 (strict), React 19

**Primary Dependencies**: styled-components 6, TanStack Query 5, lucide-react (sem dependências novas)

**Storage**: N/A (estado local de UI; nada persistido)

**Testing**: Vitest 5 + Testing Library + user-event (jsdom)

**Target Platform**: navegadores desktop e mobile modernos (`String.prototype.normalize` e regex `\p{…}` com flag `u`)

**Project Type**: web application (frontend + backend). Esta feature altera só o frontend.

**Performance Goals**: atualização da lista em menos de 100 ms por tecla para até 500 agentes (SC-001)

**Constraints**: zero requisições adicionais ao filtrar (SC-002); sem Tailwind (Princípio IV); nenhuma mudança de API, de schema ou de tipos compartilhados

**Scale/Scope**: 1 componente alterado (`AgentCatalog`), 2 módulos novos (`agentSearch.ts`, `utils/text.ts`), 1 import ajustado (`AllProjectsModal`), testes

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Avaliação | Status |
|---|---|---|
| I. Cloud Control Plane & Local Runner | Não toca no runner nem em conexões | ✅ N/A |
| II. Event-Driven Reactive Kanban | Não altera colunas, cards nem gatilhos | ✅ N/A |
| III. Delivery Phasing | Não altera fases nem a configuração de pipelines (os seletores de agentes nos pipelines ficam fora do escopo) | ✅ N/A |
| IV. Stack | React 19 + TS + Styled Components (reusa `Input`/`Muted` de `styles/ui`); sem Tailwind; sem dependências novas | ✅ Pass |
| V. Test-First & Observability | Sem protocolos WS nem endpoints REST novos. Testes Vitest unitários (`filterAgents`) e de componente (`AgentCatalog`) cobrem 100% dos cenários (SC-004); TS strict mantido | ✅ Pass |
| Governance (ADR) | Sem mudança no protocolo do runner, no schema ou na stack: não exige ADR | ✅ Pass |

**Re-check pós-design**: ✅ nenhuma violação. O design é só de frontend, usa estado local e componentes de UI que já existem.

## Project Structure

### Documentation (this feature)

```text
specs/018-agent-search-field/
├── plan.md              # Este arquivo
├── research.md          # Phase 0
├── data-model.md        # Phase 1
├── quickstart.md        # Phase 1
├── contracts/
│   └── ui-agent-search.md
├── checklists/
│   └── requirements.md
└── tasks.md             # Phase 2 (/speckit-tasks)
```

### Source Code (repository root)

```text
frontend/src/
├── utils/
│   ├── text.ts                     # NOVO: normalize() compartilhado (movido do AllProjectsModal)
│   └── text.test.ts                # NOVO: maiúsculas/acentos
├── components/
│   ├── agents/
│   │   ├── agentSearch.ts          # NOVO: filterAgents(agents, query)
│   │   ├── agentSearch.test.ts     # NOVO: correspondência por nome/descrição/modelo/skills, trim, vazio
│   │   ├── AgentCatalog.tsx        # ALTERADO: estado do termo, campo de busca, lista filtrada, mensagem sem resultado
│   │   └── AgentCatalog.test.tsx   # ALTERADO: cenários US1–US3 + edge cases
│   └── projects/
│       └── AllProjectsModal.tsx    # ALTERADO: importa normalize de utils/text
```

**Structure Decision**: Web application com `frontend/` e `backend/`. Só o `frontend/src` muda. O
diretório `utils/` é criado agora para o helper de texto neutro, que é usado pela busca de projetos e
pela busca de agentes.

## Complexity Tracking

Nenhuma violação a justificar.
