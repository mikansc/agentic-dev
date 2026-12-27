# ADR: Link direto de card pela chave, sem compatibilidade com UUID

## Contexto
`boardCardPath` e o link “Abrir card no destino” do `MoveCardDialog` geram `?card=<uuid>`. A D10 resolve o parâmetro pela chave legível, e o D-15 descarta o suporte legado.

## Decisão
- `boardCardPath(projectId, cardKey, prefix)` recebe a chave.
- O `MoveCardDialog` usa `moved.key`.
- `?card=<uuid>` segue o mesmo caminho de uma chave inválida: 404 do `by-key`, aviso e parâmetro limpo.

## Consequências
- Um formato de link só, legível e estável enquanto o card não muda de quadro.
- Links com UUID já copiados deixam de abrir o card.
- Mover de quadro invalida a chave antiga, sem redirecionamento (fora de escopo).

## Alternativas
Aceitar UUID e chave por um tempo: preserva links antigos, ao custo de dois caminhos de resolução, contra o D-15.