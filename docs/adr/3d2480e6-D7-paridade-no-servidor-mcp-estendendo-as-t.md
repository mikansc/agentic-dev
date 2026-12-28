# ADR: Paridade de `write_adrs` no Servidor MCP nas operações existentes de projeto

## Contexto
Assistentes externos via Servidor MCP (`agentic-mcp`) precisam ler a escolha «Gravar ADRs nos repositórios», alterá-la e criar projetos (manualmente ou a partir de template com destino projeto novo) informando-a, assumindo ligada por padrão quando omitida e respeitando a regra de não aceitá-la ao vincular repositório a projeto existente (`RF-07`, `RF-28`, `RNF-07`). O catálogo de operações MCP é governado por `contracts/agent-actions.json` e espelhado em `BLOCKED_ACTIONS` no Runner.

## Decisão
- Incluir `"write_adrs"` em `PROJECT_FIELDS` de `list_projects` (`read.py`); `get_project` e `get_epic` passam a expor os novos campos diretamente do backend.
- Adicionar `write_adrs: bool = True` em `create_project` e `write_adrs: bool | None = None` em `update_project` (`config.py`).
- Adicionar `write_adrs: bool | None = None` em `create_project_from_template` (`templates.py`), repassando-o em projeto novo e recusando com `ToolError("validacao", ...)` quando combinado com `project_id`.
- Não adicionar novas tools ao catálogo MCP.

## Consequências
- Paridade completa entre interface web, API REST e MCP com defaults idênticos (`true`).
- O catálogo de 81 operações e a lista `BLOCKED_ACTIONS` permanecem estáveis (`create_project`, `update_project` e `create_project_from_template` continuam bloqueadas para agentes de cards).

## Alternativas
- Criar tool separada `set_project_adr_mode`: aumentaria a superfície do catálogo MCP e exigiria sincronizar `contracts/agent-actions.json` e `blocked_actions.py` sem ganho funcional.
- Ignorar silenciosamente `write_adrs` quando `project_id` for passado em `create_project_from_template`: esconderia erro do chamador e divergiria do tratamento já aplicado a `project_name`.