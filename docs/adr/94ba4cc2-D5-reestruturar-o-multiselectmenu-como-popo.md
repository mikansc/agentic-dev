# ADR: `MultiSelectMenu` com linhas de caixa de seleção e ação secundária

## Contexto
O PRD mantém o menu suspenso compacto de "Ações do agente", mas exige, por grupo, o estado `X/Y`, um indicador de conflito ativo e um botão "Editar ações" (RF-02). Exige também interceptar o clique em grupo parcial (RF-03) e manter a navegação por teclado e o foco corretos (RNF-03). O `MultiSelectMenu` atual é um `role=listbox` com `<button role=option>`, onde não cabe um controle interativo por linha, e calcula sozinho o próximo conjunto de valores.

## Decisão
O popover vira um grupo de linhas. Cada linha tem um botão `role=checkbox` (`aria-checked` true, false ou mixed), conteúdo à direita não interativo e uma ação secundária opcional. A navegação é ↑/↓ entre linhas, ←/→ ou Tab dentro da linha, e Esc fecha devolvendo o foco. A decisão de cada clique sai do componente para o pai, via `onToggle(value)`. O resumo do gatilho aceita um rótulo próprio por opção.

## Consequências
- O "Editar ações" por grupo fica com ARIA válido e acessível por teclado.
- O `AgentActionsField` passa a controlar a regra de clique em grupo parcial.
- A API e os testes do `MultiSelectMenu` mudam. Hoje há um único consumidor, então o impacto é contido.
- O texto longo com os nomes das ações sai do menu.

## Alternativas
- **Rodapé com "Editar ações" e seletor de grupo:** ARIA preservado, mas com um passo a mais.
- **Botão aninhado em `role=option`:** inválido.
- **Componente novo paralelo:** duplicação proibida pelo design system.