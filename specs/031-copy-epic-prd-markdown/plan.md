# Implementation Plan: Botão para copiar o markdown do PRD do épico

**Branch**: `feature/d75d22f0-bot-o-para-copiar-markdown-dos-picos` (feature `031-copy-epic-prd-markdown`) | **Date**: 2026-11-03 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/031-copy-epic-prd-markdown/spec.md`

## Summary

Um componente novo e compartilhado, `CopyMarkdownButton` (`frontend/src/components/common/`), copia o markdown bruto do PRD com `navigator.clipboard.writeText`. Depois do clique, mostra "Copiado!" ou uma mensagem de erro por 2 s. Ele entra em dois lugares:

- **Aba Produto** (`ProductTab.tsx`, épico em andamento): no cabeçalho, em qualquer status. Aparece quando há PRD e o PRD não está em edição.
- **Seção PRD do relatório** (`ReportView` em `EpicReport.tsx`, épico arquivado): aparece quando há PRD e fica oculto na impressão.

A mudança é só de frontend. Não mexe em API, schema nem protocolo. Veja [research.md](research.md).

## Technical Context

**Language/Version**: TypeScript 5.9 (strict), React 19.

**Primary Dependencies**: styled-components 6, lucide-react (ícones `Copy` e `Check`, já usados em `TokenRevealDialog`), @tanstack/react-query (dados já carregados). Nenhuma dependência nova.

**Storage**: N/A. O conteúdo copiado é `Epic.prd` ou `EpicReport.prd`, que já estão em memória.

**Testing**: Vitest 5 + Testing Library + user-event, em jsdom, com `navigator.clipboard` mockado.

**Target Platform**: navegadores modernos em contexto seguro (HTTPS ou localhost), com a Clipboard API.

**Project Type**: aplicação web (só o `frontend/` muda).

**Performance Goals**: feedback em menos de 1 s após o clique (SC-003). `writeText` é local e praticamente instantâneo.

**Constraints**:
- cópia caractere por caractere (SC-002);
- nenhuma falha silenciosa (FR-005);
- só styled-components, sem Tailwind.

**Scale/Scope**: 1 componente novo, 2 componentes alterados e 3 arquivos de teste (1 novo para o componente, 1 novo para `ProductTab` e 1 estendido).

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Avaliação | Status |
|-----------|-----------|--------|
| I. Cloud Control Plane & Local Runner Security | Não toca no runner nem na conexão. | ✅ |
| II. Event-Driven Reactive Kanban | Não toca no Kanban. | ✅ |
| III. Epic Lifecycle & Spec-Driven Workflow | A ação só lê o PRD, sem editar nada. A regra de que o PRD só se edita em `planning` continua: o botão não edita, e some durante a edição. O relatório do épico arquivado continua só leitura. | ✅ |
| IV. Strict Technology Stack | React 19 + TypeScript + styled-components (`Button`, `ErrorText`, `Row` de `styles/ui`). Sem Tailwind e sem libs novas. | ✅ |
| V. Test-First & Observability | Testes Vitest para o componente e as duas telas, com TypeScript strict. Não há endpoint nem contrato WS novo, então não há pytest. | ✅ |
| Governance (ADR) | Não muda o protocolo do runner, o schema nem a stack, então não precisa de ADR. | ✅ |

**Post-design re-check**: o design em [contracts/copy-markdown-button.md](contracts/copy-markdown-button.md) e [data-model.md](data-model.md) não muda nenhuma das avaliações acima. ✅

## Project Structure

### Documentation (this feature)

```text
specs/031-copy-epic-prd-markdown/
├── plan.md              # This file
├── research.md          # Phase 0
├── data-model.md        # Phase 1
├── quickstart.md        # Phase 1
├── contracts/
│   └── copy-markdown-button.md   # Phase 1: contrato de UI do componente
├── checklists/
│   └── requirements.md
└── tasks.md             # Phase 2 (/speckit-tasks)
```

### Source Code (repository root)

```text
frontend/src/
├── components/
│   ├── common/
│   │   ├── CopyMarkdownButton.tsx        # NOVO: botão + feedback (idle/copied/error)
│   │   └── CopyMarkdownButton.test.tsx   # NOVO
│   └── epic/
│       ├── ProductTab.tsx                # ALTERADO: botão no cabeçalho quando draft === null && prd
│       ├── ProductTab.test.tsx           # NOVO: status, sem PRD, em edição
│       ├── EpicReport.tsx                # ALTERADO: botão no título da seção PRD (data-no-print)
│       └── EpicReport.test.tsx           # ALTERADO: botão com/sem PRD
└── styles/ui.ts                          # sem mudança (reusa Button, ErrorText, Row)
```

**Structure Decision**: aplicação web, com mudança só em `frontend/src/components`. O botão vai para `components/common/`, ao lado de `Markdown.tsx`, porque as duas telas o usam (FR-009).

## Complexity Tracking

Nenhuma violação a justificar.
