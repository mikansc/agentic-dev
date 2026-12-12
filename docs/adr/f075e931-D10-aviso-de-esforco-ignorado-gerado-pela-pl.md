# ADR: Aviso de esforço ignorado gerado pela plataforma

## Contexto
O runner anterior a 12 não tem como saber que recebeu um esforço nem como avisar sobre ele. A plataforma já conhece a versão do protocolo da conexão.

## Decisão
No despacho, para cada etapa com esforço em conexão `< 12`, adicionar `RunWarning` `effort_ignored` ao run pendente e uma linha de log de sistema; no fim, mesclar os warnings do runner com os já gravados. Log de card é persistido em `AgentRunLog`; épico e Discover usam os eventos ao vivo existentes.

## Consequências
O aviso aparece no `AgentRunList` e no `EpicReport` desde o início e sobrevive ao `AGENT_RUN_FINISHED`. O log de card é recuperável após recarregar; Discover não tem `RunWarning`, então recebe apenas a linha de log.

## Alternativas
Decidir apenas no `handle_agent_run_finished`, mais simples porém sem aviso durante a etapa; enviar o aviso pelo runner, impossível em runner antigo.