# Implementation Plan: Texto de contexto na página do Board

**Branch**: `feature/71d91131-alinhar-o-bot-o-novo-card-com-descri-o` | **Date**: 2026-10-27 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/015-board-intro-text/spec.md`

## Summary

Adicionar um texto fixo em pt-BR à esquerda do botão "+ Novo card", na linha acima das colunas do Kanban, para que o botão deixe de parecer solto e a página ganhe uma explicação curta. A mudança é só de apresentação em `BoardPage.tsx`: a `Row` existente passa de `flex-end` para `space-between`, e um novo `styled.p` com a cor `textMuted` (a mesma da descrição do projeto no header) ocupa o lado esquerdo. O `flex-wrap` que a `Row` já tem resolve as telas estreitas. Detalhes em [research.md](research.md).

## Technical Context

**Language/Version**: TypeScript (strict), React 19

**Primary Dependencies**: styled-components 6, lucide-react (ícone já usado)

**Storage**: N/A

**Testing**: Vitest 5 + Testing Library (`frontend/src/pages/BoardPage.test.tsx`)

**Target Platform**: Navegadores desktop e janelas estreitas (360px–1920px)

**Project Type**: Web application (frontend + backend). Só o frontend muda.

**Performance Goals**: N/A (texto estático)

**Constraints**: Sem Tailwind (Constituição IV); sem mudança no header nem em outras páginas; borda esquerda do texto alinhada às colunas com 0px de diferença

**Scale/Scope**: 1 componente de página, 1 arquivo de teste

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Avaliação | Status |
|-----------|-----------|--------|
| I. Cloud Control Plane & Local Runner Security | Nenhuma mudança no Runner ou na conexão | PASS |
| II. Event-Driven Reactive Kanban | O texto descreve o comportamento existente; nenhuma regra de coluna muda | PASS |
| III. Delivery Phasing & Spec-Driven Workflow | Feature seguiu spec → plan; sem impacto nas fases | PASS |
| IV. Strict Technology Stack | Estilo via Styled Components e tokens do tema (`textMuted`); sem Tailwind | PASS |
| V. Test-First & Observability | Sem endpoints ou contratos WS novos; teste de UI estendido em Vitest; TS strict mantido | PASS |
| Governance (ADR) | Sem mudança de protocolo, schema ou stack, então não precisa de ADR | PASS |

**Re-check pós-design**: PASS. O design (ver [contracts/board-page-ui.md](contracts/board-page-ui.md)) não adiciona dependências, dados nem estilos fora do tema.

## Project Structure

### Documentation (this feature)

```text
specs/015-board-intro-text/
├── plan.md              # This file
├── research.md          # Phase 0 output
├── data-model.md        # Phase 1 output (sem entidades novas)
├── quickstart.md        # Phase 1 output
├── contracts/
│   └── board-page-ui.md # Phase 1 output (contrato de UI)
├── checklists/
│   └── requirements.md
└── tasks.md             # Phase 2 output (/speckit-tasks)
```

### Source Code (repository root)

```text
frontend/src/
├── pages/
│   ├── BoardPage.tsx        # MODIFICAR: BoardIntro + Row space-between
│   └── BoardPage.test.tsx   # MODIFICAR: caso do texto de contexto
├── styles/ui.ts             # só leitura: Row, Button
└── components/
    ├── layout/ProjectLayout.tsx  # só leitura: referência de estilo (ProjectDescription)
    └── kanban/Board.tsx          # só leitura: Columns sem padding horizontal
```

**Structure Decision**: Aplicação web com `backend/` e `frontend/`. Só `frontend/src/pages/BoardPage.tsx` e o teste dele mudam. O estilo do texto fica local à página, porque nenhuma outra página usa esse padrão ainda (fora do escopo, segundo a spec).

## Complexity Tracking

Nenhuma violação da constituição. Seção não se aplica.
