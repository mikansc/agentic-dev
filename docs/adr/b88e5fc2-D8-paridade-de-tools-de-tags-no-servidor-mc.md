# ADR: Tools MCP do catálogo de tags e classificação de segurança em agent-actions.json

## Contexto
Assistentes externos conectados via MCP precisam de paridade integral com a interface web para listar, criar, renomear, recolorir e excluir tags (com confirmação explícita quando em uso), além de atribuir/remover tags e filtrar agentes por tags (`US-06`, `RF-18`, `RNF-01`). No repositório, toda tool registrada no `MCPServer` é validada por `mcp-server/tests/contract/test_tools.py` e deve constar obrigatoriamente em `contracts/agent-actions.json` (`backend/tests/test_agent_actions_catalog.py`).

## Decisão
- Adicionar `list_agent_tags` (`READ_ONLY`) em `agentic_mcp/tools/read.py` e `create_agent_tag` (`WRITE`), `update_agent_tag` (`WRITE`) e `delete_agent_tag` (`DESTRUCTIVE`, repassando `confirm` à API REST) em `agentic_mcp/tools/config.py`, todas descritas em `pt-BR`.
- Estender `list_agents` (`scope`, `q`, `tag_ids`, `tag_mode`, `untagged`), `create_agent` (`tag_ids`) e `update_agent` (`tag_ids`, onde `[]` limpa a lista e `None` mantém).
- Classificar em `contracts/agent-actions.json`: `list_agent_tags` no grupo `consulta`; `create_agent_tag` e `update_agent_tag` como `blocked` (`reason: 'configuracao'`); `delete_agent_tag` como `blocked` (`reason: 'irreversivel'`).

## Consequências
- Usuários operando via Claude Code, Cursor ou outros clientes MCP externos com token `write` dispõem das mesmas operações, validações e contagens de confirmação da interface web (e tokens `read` consultam tags e filtram agentes).
- Jobs automatizados de cards no runner continuam impedidos de alterar ou apagar a configuração global do catálogo de tags, mantendo a coerência com `create_agent`, `update_agent` e `delete_agent`.

## Alternativas
- **Gerenciar tags apenas dentro de `create_agent`/`update_agent` por nome:** rejeitado por não permitir renomear, recolorir ou excluir tags do catálogo compartilhado (`RF-18`).
- **Bloquear `delete_agent_tag` sem `confirm=True` antes de consultar a API:** rejeitado porque delegar ao `DELETE /api/v1/agent-tags/{id}?confirm=false` permite excluir direto tags sem uso (`RF-08`) e devolver na mensagem de `conflito` a contagem exata de agentes e projetos afetados quando em uso (`RF-07`).