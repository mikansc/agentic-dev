# ADR: Edição da lista de esforços sem diálogo e sem versão

## Contexto
Editar a lista de esforços se parece com editar preços: não muda o identificador nem o perfil, mas pode invalidar o esforço escolhido por agentes.

## Decisão
No `update_model`, calcular os níveis removidos, limpar `Agent.effort` dos agentes afetados na mesma transação, devolver `adjusted_agents` na resposta e não subir `Agent.version` por esse motivo. O formulário informa a contagem antes de fechar.

## Consequências
A operação é atômica e não abre impacto. O valor de versão deixa de refletir essa mudança específica, em linha com RF-17. Os agentes ajustados passam a usar o padrão da CLI no próximo despacho.

## Alternativas
Subir versão e abrir impacto, rejeitados por RF-17/D-06; rejeitar a remoção enquanto houver agentes usando o nível, rejeitada por RF-18/D-07.