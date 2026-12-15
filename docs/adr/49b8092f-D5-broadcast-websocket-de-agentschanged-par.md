# ADR: Broadcast WebSocket de AgentsChanged para todos os projetos conectados

## Contexto
`ConnectionManager` mantém conexões de navegador indexadas por projeto em `self._clients[project_id]`. Quando um agente muda, `backend/app/api/v1/agents.py` envia `AgentsChanged(project_id=project_id)` apenas para o projeto da requisição. Com agentes globais, criar, editar, promover ou excluir um agente global a partir do Projeto A precisa atualizar catálogos e seletores abertos no Projeto B sem recarregamento manual (`RNF-01`).

## Decisão
Adicionar em `ConnectionManager` o método `async def broadcast_all_projects(self, message_factory: Callable[[uuid.UUID], BaseModel | dict[str, Any]]) -> None`, que itera sobre `list(self._clients.keys())` e chama `await self.broadcast(pid, message_factory(pid))` para cada projeto com sockets conectados.

Em `backend/app/api/v1/agents.py`, `_notify(project_id, *, is_global: bool)` chama `manager.broadcast_all_projects(lambda pid: AgentsChanged(project_id=pid))` quando `is_global=True` (incluindo promoção `local → global` e exclusão de agente global, capturando `was_global = agent.is_global` antes de `delete_agent`) e `manager.broadcast(project_id, AgentsChanged(project_id=project_id))` caso contrário.

## Consequências
- O frontend (`frontend/src/hooks/useWebSocket.ts`) não precisa de nenhuma alteração no protocolo ou handler de `AGENTS_CHANGED`: cada aba conectada invalida `agents(projectId)`, `pipeline(projectId)`, `['boardPipeline']` e `['cardChain']`.
- Alterações em agentes locais continuam isoladas ao seu projeto, sem tráfego desnecessário.
- O mesmo mecanismo serve ao catálogo de modelos (`backend/app/api/v1/models.py`) quando um modelo vinculado a agentes globais é editado ou excluído (D6).

## Alternativas
- **Evento novo `GLOBAL_AGENTS_CHANGED` ou `AgentsChanged.project_id = None`**: descartada por ampliar o protocolo Cloud → Browser e exigir mudanças no frontend sem benefício adicional.