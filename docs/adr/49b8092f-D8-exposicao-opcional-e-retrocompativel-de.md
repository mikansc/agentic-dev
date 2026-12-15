# ADR: Exposição opcional de is_global nas tools MCP

## Contexto
A segunda questão em aberto do PRD pergunta se as tools MCP (`list_agents`, `create_agent`, `update_agent`) devem expor `is_global`. Em `mcp-server/agentic_mcp/tools/read.py`, `list_agents` e `get_agent` já devolvem o JSON bruto da API REST (logo recebem `is_global` e `project_id` automaticamente). Já `create_agent` e `update_agent` em `tools/config.py` constroem o corpo JSON campo a campo, ignorando qualquer campo não declarado como parâmetro.

## Decisão
- Adicionar `is_global: Annotated[bool, Field(...)] = False` em `create_agent`, incluindo `"is_global": is_global` no `POST /projects/{project_id}/agents`.
- Adicionar `is_global: Annotated[bool | None, Field(...)] = None` em `update_agent`, incluindo `"is_global": is_global` no `PATCH /projects/{project_id}/agents/{agent_id}` apenas quando não nulo (o cliente HTTP já omite chaves `None` fora de `keep_null`).
- Atualizar as docstrings/descrições de `list_agents`, `get_agent`, `create_agent`, `update_agent` e `delete_agent` para refletir o escopo global, a promoção unilateral e o bloqueio de exclusão com usos entre projetos.

## Consequências
- Clientes MCP existentes continuam funcionando sem mudanças (`is_global` é opcional com default `False`/`None`).
- Assistentes externos têm paridade completa com a API REST e a interface web.

## Alternativas
- **Não expor `is_global` em escrita no MCP**: descartada por criar lacuna funcional desnecessária com custo de implementação mínimo.
- **Novas tools globais sem `project_id`**: descartada por exigir rotas REST extras e duplicar a superfície MCP.