# ADR: Seleção de ações exposta na API e no MCP

## Contexto
O PRD exige que assistentes externos leiam e definam a seleção e as skills com as mesmas regras da interface, incluindo os bloqueios.

## Decisão
A API ganha a leitura do catálogo de ações e o campo `actions` nos agentes, validado contra o catálogo, com 422 para nome desconhecido ou bloqueado. A leitura do agente traz `rollout_summary` (somente leitura) e, no detalhe, `skills_not_found`. O MCP ganha `list_agent_actions` e o parâmetro `actions` em `create_agent` e `update_agent`.

## Consequências
- A mesma regra vale na interface, na API e no MCP.
- O MCP passa a ter 80 operações, e documentação e gates acompanham.

## Alternativas
- Nomes de grupo na API: ambíguo diante de ações novas.
- Catálogo só no frontend: sem paridade para os assistentes.