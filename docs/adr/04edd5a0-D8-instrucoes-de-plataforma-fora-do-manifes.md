# ADR: Aviso de conflito de merge como instrução de plataforma

## Contexto
Hoje o conflito de merge é gravado como handoff na coluna final e só chega a quem consome handoff com pendências. Com o manifesto por agente, um agente que não lê pendências deixaria o conflito sem resolver. O RF-10 exige que o aviso chegue sempre.

## Decisão
O conflito vira uma pendência de plataforma no card, enviada como `platform_notices` (`kind: merge_conflict`) no dispatch e no `STEP_CONTEXT` aos passos com escrita da coluna que recebe o card de volta, ou ao primeiro passo se nenhum tiver escrita. O bloco do épico se divide em parte de plataforma (sempre) e parte opcional (título e decisões).

## Consequências
- O aviso independe do manifesto.
- O contrato do Runner ganha `platform_notices`.
- A aba Handoff deixa de ter versões sintéticas de conflito.
- O texto variável registrado não inclui notices.

## Alternativas
- **Manter o handoff sintético:** incompatível com o consumo por agente.
- **Aviso para todos os passos:** ruído em agentes sem escrita.