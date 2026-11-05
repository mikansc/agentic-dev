# ADR: Passagem do modelo ao Claude pelo runner

## Contexto

Os comandos padrão não usam `--model`, então o modelo configurado não tem efeito. Templates personalizados e comandos próprios precisam continuar iguais.

## Decisão

Os comandos padrão ganham o placeholder `{model_flags}`, vazio quando não há modelo e montado com `shlex.join` quando há. O runner recusa identificadores iniciados por `-`.

## Consequências

Agentes com modelo passam a usá-lo de fato, o que pode mudar custo e qualidade. Templates personalizados só usam o modelo se adotarem o placeholder.

## Alternativas

- Usar `{model}` nos templates: geraria argumento vazio.
- Variável de ambiente: não atende a decisão do PRD.