# ADR: Restrição de ações aplicada pelo harness

## Contexto
O servidor MCP `agentic-dev` é registrado por cada usuário no próprio Claude Code, com o PAT dele. Hoje o runner libera o servidor inteiro e nega só três ferramentas (`claude.py`, `agy.py`). Pela documentação do Claude Code, `--disallowedTools` com nome exato tira a ferramenta do contexto, e uma negação não pode ser revertida por uma liberação.

## Decisão
Em jobs de card, o backend envia `restricted` e `denied_actions` (o catálogo menos as ações do agente) em cada `StepSpec`, no protocolo v19. No Claude, o runner nega cada ação por nome exato e aplica sempre os bloqueios fixos como `mcp__*__<op>`. No agy, aplica só os bloqueios fixos. O fallback herda o passo. Comando personalizado não recebe flags, e um `AGENTIC_AGENT_COMMAND` sem `{tool_flags}` gera o aviso `tool_flags_missing`.

## Consequências
- As ferramentas não selecionadas somem do primeiro turno no Claude.
- Os bloqueios fixos valem em qualquer harness, mesmo que o backend não mande a lista.
- A garantia é do cliente: num agente com escrita, é defesa em profundidade.
- A seleção depende do nome `agentic-dev` do servidor, que o README já exige.

## Alternativas
- Token de execução com escopo, com o servidor MCP filtrando as ferramentas: mais forte, mas exige outra autenticação e outro contrato.
- Catálogo próprio no runner: duas fontes para o mesmo dado.
- Liberar só as selecionadas: inviável com a precedência das negações.