# Implementation Plan: Layout em duas colunas na tela de discover

**Branch**: `feature/96f72912-ajuste-de-ui-na-tela-de-discover` | **Date**: 2026-10-29 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/021-discover-two-column-layout/spec.md`

## Summary

A tela de uma ideia (`IdeaChatPage`) deixa de ser uma coluna única de 900 px e passa a um grid de duas
colunas: o chat na coluna principal (`minmax(0, 1fr)`) e um card lateral fixo na rolagem
(`position: sticky`) com status, datas de criação/atualização e as ações hoje no `IdeaHeader`
(Fechar ideia, Descartar, Revisar PRD, Ver Entrega). O cabeçalho do topo fica só com o link "Ideias" e o
título. Abaixo de 900 px (mesmo ponto de quebra do `DeliveriesView`), o grid vira uma coluna com o card
acima do chat. Mudança apenas de frontend: status e datas já vêm em `Idea` e já são atualizados pela
invalidação do `DISCOVER_UPDATED`.

## Technical Context

**Language/Version**: TypeScript (strict), React 19

**Primary Dependencies**: Styled Components (tema em `frontend/src/styles/theme.ts`), React Router, TanStack Query, lucide-react

**Storage**: N/A (sem mudança de dados; `created_at`/`updated_at` já existem em `IdeaSummary`)

**Testing**: Vitest + Testing Library (`frontend/src/pages/IdeaChatPage.test.tsx`, helpers em `frontend/src/test/utils.tsx`)

**Target Platform**: navegadores desktop/mobile modernos (sticky e CSS grid com suporte universal)

**Project Type**: web application (frontend + backend); esta feature toca só o frontend

**Performance Goals**: sem custo extra de rede ou render; layout puramente CSS

**Constraints**: sem rolagem horizontal de 360 px a 1920 px (SC-004); sem Tailwind (Princípio IV); a troca de uma para duas colunas não pode remontar o chat (FR-011)

**Scale/Scope**: 1 página, 2 componentes (1 novo, 1 reduzido), ajustes de testes

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Avaliação |
|-----------|-----------|
| I. Cloud Control Plane & Local Runner | Não tocado. Regras de "runner offline" só são reaproveitadas na UI. ✅ |
| II. Event-Driven Reactive Kanban | Não tocado. ✅ |
| III. Delivery Phasing | Não tocado (o fluxo ideia → PRD → Entrega continua igual). ✅ |
| IV. Stack | React 19 + TypeScript + Styled Components com tokens do tema; nenhuma lib nova; sem Tailwind. ✅ |
| V. Test-First & Observability | Sem novos endpoints/contratos WS (nada a cobrir em pytest). Testes de UI em Vitest para o card e a ausência de ações no cabeçalho; TS strict mantido. ✅ |
| Governance (ADR) | Sem mudança de protocolo, schema ou stack: ADR não exigido. ✅ |

**Resultado**: aprovado, sem violações. **Re-check pós-design**: aprovado (o design não adicionou dependências, endpoints nem dados).

## Project Structure

### Documentation (this feature)

```text
specs/021-discover-two-column-layout/
├── plan.md              # Este arquivo
├── research.md          # Fase 0
├── data-model.md        # Fase 1 (campos já existentes usados pelo card)
├── quickstart.md        # Fase 1 (roteiro de validação)
├── contracts/
│   └── ui-idea-page.md  # Fase 1 (contrato de UI: regiões, conteúdo do card, papéis/labels)
└── tasks.md             # Fase 2 (/speckit-tasks — não criado aqui)
```

### Source Code (repository root)

```text
frontend/src/
├── pages/
│   ├── IdeaChatPage.tsx          # grid de duas colunas; IdeaHeader no topo, IdeaSideCard na lateral
│   └── IdeaChatPage.test.tsx     # testes ajustados + novos (card, datas, ações fora do cabeçalho)
└── components/
    ├── discover/
    │   ├── IdeaHeader.tsx        # reduzido a link "Ideias" + título
    │   ├── IdeaSideCard.tsx      # NOVO: status, datas, ações e ConfirmDialog de descarte
    │   └── IdeaStatusBadge.tsx   # reaproveitado sem mudança
    └── tokens/TokenList.tsx      # formatDate reaproveitado (já importado por UsersTable/AuditLog)
```

**Structure Decision**: web application existente (`frontend/` + `backend/`). Só `frontend/src` muda.
As ações e o diálogo de descarte saem de `IdeaHeader` e vão para o novo `IdeaSideCard`, mantendo as
mesmas props (`runnerOnline`, `onClose`, `closing`, `onDiscard`, `discarding`, `discardError`), de modo
que `IdeaChatPage` só troca onde cada componente é renderizado.

## Complexity Tracking

Sem violações a justificar.
