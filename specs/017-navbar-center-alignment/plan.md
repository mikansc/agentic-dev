# Implementation Plan: Ajustes nos elementos da Navbar

**Branch**: `feature/1cb5008e-ajustes-nos-elementos-da-navbar` | **Date**: 2026-10-27 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/017-navbar-center-alignment/spec.md`

## Summary

Centralizar na navbar o grupo seletor de projeto + "Novo projeto" + status do runner. A marca fica à
esquerda; o `Pill` de conexão e o menu do usuário ficam à direita. O seletor de projeto passa a ter
largura fixa de 180px, com o nome truncado por reticências e o nome completo no `title`.

Abordagem técnica (ver [research.md](./research.md)):

- `Bar` vira um grid de três colunas, `minmax(0,1fr) auto minmax(0,1fr)`, com wrappers `Center` e
  `End`. As colunas laterais iguais garantem centralização exata (R1).
- O nome da instância é truncado com reticências (R2).
- O ponto de quebra dos rótulos da navbar sobe de 760px para 900px, para a centralização caber em 768px (R3).
- Em ≤ 520px entra um layout de recurso: o seletor pode encolher e o grupo é centralizado no espaço
  livre, porque 180px fixos não cabem fisicamente em 320px (R4).

## Technical Context

**Language/Version**: TypeScript 5.9 (strict), React 19

**Primary Dependencies**: styled-components 6, lucide-react, react-router, TanStack Query (sem dependências novas)

**Storage**: N/A

**Testing**: Vitest 5 + Testing Library (jsdom); validação visual manual via `quickstart.md`

**Target Platform**: navegadores desktop e mobile (larguras de 320px a 1920px)

**Project Type**: web application (frontend + backend). Esta feature altera só o frontend.

**Performance Goals**: N/A (só CSS; nenhum re-render adicional)

**Constraints**: sem Tailwind (Princípio IV); nenhuma sobreposição em nenhuma largura; nenhuma mudança de API ou dados

**Scale/Scope**: 3 componentes (`Navbar`, `ProjectSwitcher`, `RunnerStatusButton`) + 1 módulo de constantes

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Avaliação | Status |
|---|---|---|
| I. Cloud Control Plane & Local Runner | Não toca no runner nem em conexões | ✅ N/A |
| II. Event-Driven Reactive Kanban | Não altera colunas, cards nem gatilhos | ✅ N/A |
| III. Delivery Phasing | Não altera fases | ✅ N/A |
| IV. Stack | React 19 + TS + Styled Components; sem Tailwind; sem dependências novas | ✅ Pass |
| V. Test-First & Observability | Sem protocolos WS nem endpoints REST novos. Testes Vitest estruturais para a navbar; TS strict mantido | ✅ Pass |
| Governance (ADR) | Sem mudança no protocolo do runner, no schema ou na stack: não exige ADR | ✅ Pass |

**Re-check pós-design**: ✅ nenhuma violação. O design só usa CSS grid e flex via styled-components.

## Project Structure

### Documentation (this feature)

```text
specs/017-navbar-center-alignment/
├── plan.md              # Este arquivo
├── research.md          # Phase 0: decisões R1–R7
├── data-model.md        # Phase 1: sem entidades; constantes de layout
├── quickstart.md        # Phase 1: validação automatizada e manual
├── contracts/
│   └── ui-navbar.md     # Phase 1: estrutura e comportamento por largura
└── tasks.md             # Phase 2 (/speckit-tasks)
```

### Source Code (repository root)

```text
frontend/src/components/
├── layout/
│   ├── navbarLayout.ts        # NOVO: PROJECT_SWITCHER_WIDTH, NAVBAR_COMPACT_MAX, NAVBAR_NARROW_MAX
│   ├── Navbar.tsx             # grid de 3 colunas; wrappers Center/End; Brand truncada; quebra 900px
│   └── Navbar.test.tsx        # testes estruturais (grupos centro/direita, ordem dos controles)
└── projects/
    ├── ProjectSwitcher.tsx    # Trigger width 180px (encolhe só em ≤520px); Name flex:1 + ellipsis
    ├── ProjectSwitcher.test.tsx  # title com nome longo (100+ caracteres)
    └── RunnerStatusButton.tsx # rótulo oculto em ≤ NAVBAR_COMPACT_MAX (antes 760px)
```

**Structure Decision**: aplicação web existente; só o diretório `frontend/` muda. `AllProjectsModal`
e `useSidebarCollapsed` também usam 760px, mas não fazem parte da navbar e continuam como estão.

## Riscos e pontos em aberto

- **Conflito na spec (R4)**: em 320px e 375px, não dá para ter ao mesmo tempo o seletor fixo em
  180px, a centralização exata e nenhuma sobreposição. O conteúdo mínimo precisa de ~450px. A
  navbar atual já transborda em 320px. O plano prioriza "sem sobreposição" e deixa o seletor
  encolher só em ≤ 520px. Recomendação: rodar `/speckit-clarify` para medir o SC-001 e o SC-003 a
  partir de 520px.
- **Larguras estimadas**: os limites de 900px e 520px vêm de larguras calculadas a partir dos
  estilos (research, tabela). O cenário 7 e o cenário 8 do quickstart confirmam esses valores. Se as
  medidas reais forem diferentes, ajuste só as constantes em `navbarLayout.ts`.

## Complexity Tracking

Nenhuma violação da constituição a justificar.
