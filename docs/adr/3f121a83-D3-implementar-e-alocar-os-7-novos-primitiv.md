# ADR: Organização e API dos 7 Novos Primitivos em `components/ui/`

## Contexto
A auditoria de `frontend/src/components/` identificou 7 padrões estruturais e interativos recorrentes que ainda não possuíam primitivo dedicado no Design System: seções com divisor superior, links com ícone, alças de drag-and-drop, botões sem chrome nativo, listas com marcadores indentados, disclosures `<details>/<summary>` e campos de rádio.

## Decisão
Alocar cada novo primitivo no módulo semântico existente de `frontend/src/components/ui/` em vez de abrir novos arquivos:
- `ui/layout.tsx`: `DividedSection`
- `ui/button.tsx`: `IconLink`, `DragHandle`, `ResetButton`
- `ui/list.tsx`: `BulletList`
- `ui/data-display.tsx`: `Disclosure`
- `ui/form.tsx`: `RadioField`

Todos os primitivos usam exclusivamente tokens de `theme`, props transient `$*` para estilo, polimorfismo padrão de `styled-components` e foco visível acessível (`Blueprint Cobalt`). `Disclosure` mantém o elemento nativo `<details>` para preservar o disparo de `onToggle` em conteúdos carregados sob demanda.

## Consequências
- Positivas: `ui/index.ts` mantém os mesmos 15 módulos lógicos; reutilização direta de helpers internos (`ChoiceFieldLabel`, `FieldHint`, `SmartLink`, `cssLength`) sem exportar detalhes privados.
- Negativas: `ui/button.tsx` passa a agrupar botões, links e controles interativos leves (como `DragHandle` e `ResetButton`), o que exige JSDoc claro para orientar o uso correto.

## Alternativas
1. Criar um módulo separado por primitivo: rejeitada pelo custo de manutenção e inflação artificial de arquivos pequenos e do mapa `MODULES` em `ui/index.test.ts`.
2. Reutilizar `PlainList $bullets` no lugar de `BulletList`: rejeitada porque `PlainList` aplica `padding: 0`, enquanto listas com marcadores precisam de indentação (`padding-left`) e tipografia própria.