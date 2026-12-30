# ADR: `actions` comparadas como conjunto para versionamento

## Contexto
`Agent.version` sobe quando algum campo de `EXECUTION_FIELDS` muda, e a comparação é `getattr(agent, k) != v`. Para `actions`, que é uma lista JSON, isso é sensível à ordem. Com a edição individual por grupo, a ordem muda sem mudar o conjunto, o que contraria o RNF-04 ("salvar o agente sem alteração efetiva nas ações não deve incrementar a versão por engano"). O snapshot de "sujo" do formulário tem o mesmo problema.

## Decisão
Na decisão de versão, o backend compara `actions` como conjunto e continua gravando a lista recebida. O frontend ordena as listas no snapshot e emite seleções em ordem canônica (catálogo primeiro, depois as desconhecidas).

## Consequências
- Reordenar nunca cria versão. Trocar qualquer ação continua criando.
- A ordem armazenada não tem significado. Isso já era verdade para a execução (`denied_actions` ordena).
- Os agentes legados não são regravados.

## Alternativas
- **Canonizar só no frontend:** não protege outros clientes.
- **Reescrever a ordem no backend ao gravar:** altera dados legados e acopla normalização à versão.
- **Manter a comparação por lista:** viola o RNF-04.