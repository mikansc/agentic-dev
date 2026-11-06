# ADR: Entrega do token ao runner fora do snapshot do agente

## Contexto
O snapshot do agente é gravado em `agent_runs` e nos turnos do Discover e relido ao reenviar. O token precisa chegar ao runner sem ficar gravado em texto puro.

## Decisão
Resolver o perfil e descriptografar o token apenas ao montar a mensagem ao runner. Incluir `agent_env` no payload de envio e excluí-lo de qualquer persistência.

## Consequências
- O banco guarda só o token cifrado em `provider_profiles`.
- Reenvios usam o perfil vigente.
- O código de envio dos dois caminhos (jobs e Discover) precisa aplicar a mesma regra.

## Alternativas
- `agent_env` no snapshot: grava o segredo em claro.
- O runner busca o token por demanda: cria um canal novo, contra RNF-03.