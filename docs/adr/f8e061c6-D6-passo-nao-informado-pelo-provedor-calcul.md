# ADR: Marca de tokens não informados por passo

## Contexto
Cerca de 750 execuções via OpenRouter chegam com tokens zerados por passo, e o detalhe da chamada mostra “0” como se fosse dado real. O PRD pede “não informado pelo provedor” também para as chamadas antigas, sem reclassificar registros nem alterar totais e custos, e com uma regra que não depende do nome do provedor.

## Decisão
Um passo com os quatro contadores em zero é exposto como `tokens_reported = false`, calculado na leitura em `get_call`. O painel mostra “não informado pelo provedor”. Totais, custos e sinais não mudam.

## Consequências
- Vale de imediato para todo o histórico, sem migração.
- Os sinais continuam olhando os totais da chamada.
- A análise de remedição aplica a mesma regra para ignorar esses passos.

## Alternativas
- Marca gravada na inserção, com preenchimento retroativo: reclassifica o histórico.
- Tokens nulos no contrato do Runner: não resolve o histórico.