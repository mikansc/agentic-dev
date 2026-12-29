# ADR: Evento WebSocket AGENT_TAGS_CHANGED e matriz de invalidação de cache

## Contexto
Alterações no catálogo global de tags ou nos vínculos de tags de agentes (inclusive feitas por outro usuário ou via MCP) precisam refletir automaticamente em quem está com **Propriedades → Agentes** aberto (`RF-06`, `RNF-04`). No frontend, `useWebSocket.contract.test.ts` exige que toda factory de `queryKeys` declare suas entidades-fonte e eventos exatos em `queryKeyInvalidationMatrix`. O evento existente `AGENTS_CHANGED` também invalida `pipeline`, `boardPipeline` e `cardChain`, que não consomem tags.

## Decisão
- Criar a mensagem `AgentTagsChanged` (`type = 'AGENT_TAGS_CHANGED'`, `project_id`) transmitida via `manager.broadcast_all_projects` em mutações do catálogo de tags e quando vínculos de tags de um agente mudam.
- Registrar `queryKeys.agentTags` (`['agentTags']`) em `useWebSocket.ts` com `events: { AGENT_TAGS_CHANGED: 'invalidate', AGENTS_CHANGED: 'invalidate' }` e incluir `AGENT_TAGS_CHANGED: 'invalidate'` em `agents` e `agent`, mantendo `pipeline`, `boardPipeline` e `cardChain` restritos a `AGENTS_CHANGED`.
- Invalidar `agentTags` e `agents(projectId)` na reconexão (`onOpen`) do socket do projeto.

## Consequências
- Sincronização imediata de nomes, cores, exclusões e contadores de uso em todas as abas e projetos conectados.
- Nenhuma recarga desnecessária de pipelines ou execuções de cards quando apenas metadados organizacionais mudam.

## Alternativas
- **Emitir `AGENTS_CHANGED` globalmente para tudo:** rejeitado por invalidar pipelines e cadeias de cards de todos os projetos sem necessidade.
- **Polling periódico de `/agent-tags`:** rejeitado por adicionar tráfego constante e atraso perceptível.