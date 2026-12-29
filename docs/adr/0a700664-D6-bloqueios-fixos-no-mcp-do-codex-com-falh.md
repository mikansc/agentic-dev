# ADR: Bloqueios fixos de ações da plataforma no Codex

## Contexto
Agentes executam ações da plataforma pelo servidor MCP `agentic-dev` configurado na máquina. Os bloqueios fixos (`BLOCKED_ACTIONS`) têm precedência, e o PRD determina que, sem garantia deles no Codex, agentes Codex ficam sem ações. O Codex permite filtrar ferramentas por servidor MCP com `disabled_tools`.

## Decisão
Por execução, aplicar `mcp_servers.agentic-dev.disabled_tools` com a lista de bloqueios do tipo de trabalho. O servidor só é carregado se a versão do Codex suportar o filtro e a entrada pessoal for lida com sucesso. Caso contrário, o agente roda sem ações da plataforma.

## Consequências
- Paridade com o Antigravity (sem seleção por agente, com bloqueios fixos), vindos da mesma fonte de verdade.
- Falha fechada explícita, com aviso no log.
- Dependência de um recurso do Codex, controlada por versão mínima.

## Alternativas
- **Lista de permissões por agente:** fora de escopo.
- **Proxy MCP no Runner:** garantia mais forte, mas é um componente novo. Fica reavaliável se `disabled_tools` se mostrar insuficiente.
- **Checagem no servidor MCP:** exigiria identificar a ferramenta chamadora, o que não existe hoje.