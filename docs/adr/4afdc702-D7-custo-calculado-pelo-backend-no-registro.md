# ADR: Cálculo e gravação do custo de modelos externos

## Contexto
O `modelUsage` da CLI estima o custo a preços da Anthropic, o que é errado para outros modelos. O registro de uso já guarda `cost_usd` por execução e por modelo.

## Decisão
Ao registrar o uso, calcular o custo a partir dos preços por milhão de entrada e saída do modelo do catálogo, quando ambos existem, e gravá-lo em `usage_record_models.cost_usd` com `cost_source='calculated'`. Sem preço, manter o custo da CLI com `cost_source='cli'`. O custo gravado é definitivo.

## Consequências
- Alterar um preço não muda o histórico.
- Tokens de cache ficam fora do cálculo.
- O dashboard passa a somar custos de duas origens.

## Alternativas
- Calcular na leitura: o histórico mudaria com o preço.
- Recalcular retroativamente: fora de escopo.