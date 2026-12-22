# ADR: Sensor de toque com pressão longa ao lado do sensor de ponteiro no Kanban

## Contexto
O Kanban (`frontend/src/components/kanban/Board.tsx`) usa o dnd-kit v6 com `PointerSensor` (`distance: 5`) e `KeyboardSensor`. Os cards não definem `touch-action`. Em celulares e tablets, o navegador assume o gesto como rolagem do quadro (horizontal) ou da coluna (vertical) e dispara `pointercancel`, então o arrasto não funciona de forma confiável.

O PRD pede:
- arrasto por toque com pressão longa (cerca de 500 ms);
- rolagem e toque rápido intactos;
- controles internos do card fora do gesto;
- mouse e teclado exatamente como hoje, com o tipo de entrada do momento definindo o gesto em aparelhos híbridos.

## Decisão
- Manter o `PointerSensor` para mouse e caneta, por uma subclasse cujo ativador recusa `pointerType === 'touch'`.
- Adicionar um `TouchSensor` (subclasse) com `delay` e `tolerance` em constantes nomeadas (500 ms e 8 px iniciais, calibrados em aparelho). Seu ativador recusa multitoque e alvos dentro de controles interativos (`button, a, input, select, textarea, label, [data-no-drag]`).
- Manter o `KeyboardSensor` sem mudança.

Os sensores ficam num módulo próprio (`dragSensors.ts`), com funções puras testáveis.

## Consequências
- **Mouse e teclado:** o caminho atual continua igual, com o mesmo sensor, a mesma distância e os mesmos `stopPropagation`.
- **Toque:** durante a espera, o navegador continua rolando. Depois da ativação, o `TouchSensor` impede a rolagem, o menu de contexto e o clique ao soltar, e cancela o arrasto em `touchcancel`, `resize` e `visibilitychange`.
- Pressionar, segurar e soltar sem arrastar não abre o card.
- Convivem dois sensores de ponteiro no mesmo card.
- A caneta no iPad segue o caminho do mouse e deve ser observada na validação em aparelhos.
- O arrasto real não roda no jsdom. Os testes cobrem as funções puras de ativação, e o comportamento é validado em aparelhos.

## Alternativas
- **`MouseSensor` + `TouchSensor`:** muda o evento do mouse para `mousedown` e invalida os `stopPropagation` em `pointerdown` dos controles internos. É mais risco para RF-09.
- **`PointerSensor` único com restrição por `pointerType`:** sujeito a `pointercancel` com `touch-action: auto`. Com `touch-action: none`, acaba com a rolagem sobre os cards.
- **Trocar de biblioteca de arrasto:** custo e risco desproporcionais ao problema.