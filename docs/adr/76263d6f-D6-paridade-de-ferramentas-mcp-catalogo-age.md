# ADR: Ferramentas MCP do contexto pré-refinamento técnico e confirmação obrigatória no início

## Contexto
Operadores via assistentes e integrações externas (MCP) precisam preparar notas, arquivos Markdown e links de épicos em lote com os mesmos limites, validações e permissões do app web. Hoje, `start_technical_refinement(project_id, epic_id)` dispara imediatamente o agente técnico sem exigir revisão do resumo atual nem confirmação explícita do usuário, o que contraria `RF-09` e `RF-15`.

## Decisão
1. Adicionar `get_epic_technical_file` (`READ_ONLY`, grupo `consulta` com `reads: ['epic']` em `contracts/agent-actions.json`) e cinco tools de contexto em `tools/epics.py` (grupo `epicos`): `update_epic_technical_context_notes` (`WRITE`), `add_epic_technical_files` (`WRITE`), `delete_epic_technical_file` (`DESTRUCTIVE`), `add_epic_technical_link` (`WRITE`) e `delete_epic_technical_link` (`DESTRUCTIVE`).
2. Atualizar `start_technical_refinement` para exigir `expected_context_revision: int` e `confirm: bool = False`, falhando com `ToolError('validacao', ...)` quando `confirm` não for `True` e repassando `expected_context_revision` ao endpoint `POST /projects/{project_id}/epics/{epic_id}/technical/start`.
3. Tratar a migração de fluxos automatizados existentes por contrato estrito + mensagens de erro autoguiadas em `pt-BR` + atualização das `INSTRUCTIONS` do servidor MCP e notas na documentação viva, sem modo legado silencioso.

## Consequências
- Simetria total de garantias entre web e MCP (`start_idea_refinement` e `start_technical_refinement` seguem o mesmo protocolo mental e técnico).
- Assistentes desatualizados falham de forma segura antes de disparar o agente ou gastar tokens (`RNF-05`) e recebem na própria mensagem de validação a instrução exata de como proceder.
- Os gates `test_agent_actions_catalog.py`, `test_agent_actions_contract.py` e `test_tools.py` permanecem íntegros.

## Alternativas
- **Período de transição com `confirm` opcional:** descartada por permitir início acidental sem revisão do resumo atual.
- **Marcar as novas tools de contexto como `blocked: true` em `agent-actions.json`:** descartada para manter simetria com `add_idea_files`/`update_idea_text` (selecionáveis por grupo, enquanto o congelamento pós-início já impede mutação durante o refinamento).